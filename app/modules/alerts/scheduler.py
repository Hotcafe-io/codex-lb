from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
from dataclasses import dataclass, field
from typing import Protocol, cast

from app.core.clients.discord import DiscordWebhookClient
from app.core.config.settings import get_settings
from app.db.models import DashboardSettings
from app.db.session import get_background_session
from app.modules.accounts.repository import AccountsRepository
from app.modules.alerts.repository import AccountAlertStateRepository
from app.modules.alerts.service import AlertConfig, AlertEvaluator
from app.modules.settings.repository import SettingsRepository
from app.modules.usage.repository import UsageRepository

logger = logging.getLogger(__name__)


class _LeaderElectionLike(Protocol):
    async def try_acquire(self) -> bool: ...


def _get_leader_election() -> _LeaderElectionLike:
    module = importlib.import_module("app.core.scheduling.leader_election")
    return cast(_LeaderElectionLike, module.get_leader_election())


def _config_from_settings(row: DashboardSettings) -> AlertConfig:
    return AlertConfig(
        enabled=row.discord_alerts_enabled,
        webhook_url=row.discord_webhook_url,
        usage_threshold_pct=row.discord_alert_usage_threshold_pct,
        on_usage=row.discord_alert_on_usage,
        on_needs_login=row.discord_alert_on_needs_login,
        on_plan_downgrade=row.discord_alert_on_plan_downgrade,
        on_account_connected=row.discord_alert_on_account_connected,
    )


@dataclass(slots=True)
class AlertsScheduler:
    interval_seconds: int
    enabled: bool
    _task: asyncio.Task[None] | None = None
    _stop: asyncio.Event = field(default_factory=asyncio.Event)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _sender: DiscordWebhookClient = field(default_factory=DiscordWebhookClient)

    async def start(self) -> None:
        if not self.enabled:
            return
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run_loop(self) -> None:
        while not self._stop.is_set():
            await self._evaluate_once()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                continue

    async def _evaluate_once(self) -> None:
        if not await _get_leader_election().try_acquire():
            return
        async with self._lock:
            try:
                async with get_background_session() as session:
                    settings_repo = SettingsRepository(session)
                    row = await settings_repo.get_or_create()
                    config = _config_from_settings(row)
                    if not config.active:
                        return
                    accounts_repo = AccountsRepository(session)
                    usage_repo = UsageRepository(session)
                    state_repo = AccountAlertStateRepository(session)
                    accounts = await accounts_repo.list_accounts()
                    primary_usage = await usage_repo.latest_by_account(window="primary")
                    evaluator = AlertEvaluator(state_repo, self._sender)
                    await evaluator.evaluate(accounts, primary_usage, config)
            except Exception:
                logger.exception("Discord alert evaluation loop failed")


def build_alerts_scheduler() -> AlertsScheduler:
    settings = get_settings()
    return AlertsScheduler(
        interval_seconds=settings.discord_alerts_interval_seconds,
        enabled=settings.discord_alerts_scheduler_enabled,
    )
