from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol

from app.core.clients.discord import DiscordEmbed, DiscordEmbedField
from app.core.plan_types import normalize_account_plan_type
from app.core.utils.time import utcnow
from app.db.models import Account, AccountStatus, UsageHistory

logger = logging.getLogger(__name__)


class AlertKind(str, Enum):
    USAGE_PRIMARY = "usage_primary"
    NEEDS_LOGIN = "needs_login"
    PLAN_FREE = "plan_free"
    ACCOUNT_CONNECTED = "account_connected"


_USAGE_COLOR = 0xE67E22  # orange
_LOGIN_COLOR = 0xE74C3C  # red
_PLAN_COLOR = 0xF1C40F  # amber
_CONNECTED_COLOR = 0x2ECC71  # green
_NEEDS_LOGIN_SIGNATURE = "reauth"
_NO_RESET_SIGNATURE = "no-reset"
_ACCOUNT_CONNECTED_SIGNATURE = "seen"
# Only alert for genuinely new accounts. Accounts observed for the first time whose
# creation is older than this window (e.g. pre-existing accounts at feature rollout, or
# a long restart gap) are baseline-seeded silently instead of alerting.
_NEW_ACCOUNT_MAX_AGE_SECONDS = 3600.0


@dataclass(frozen=True, slots=True)
class AlertConfig:
    enabled: bool
    webhook_url: str | None
    usage_threshold_pct: float
    on_usage: bool
    on_needs_login: bool
    on_plan_downgrade: bool
    on_account_connected: bool

    @property
    def active(self) -> bool:
        return self.enabled and bool(self.webhook_url and self.webhook_url.strip())


class AlertStateStore(Protocol):
    async def load_signatures(self, account_ids: Collection[str]) -> dict[tuple[str, str], str | None]: ...

    async def upsert(self, account_id: str, alert_kind: str, signature: str | None) -> None: ...

    async def delete(self, account_id: str, alert_kind: str) -> None: ...


class WebhookSender(Protocol):
    async def send_embed(self, webhook_url: str, embed: DiscordEmbed) -> bool: ...


def _is_free(plan_type: str | None) -> bool:
    return normalize_account_plan_type(plan_type) == "free"


def _is_paid(plan_type: str | None) -> bool:
    normalized = normalize_account_plan_type(plan_type)
    return normalized is not None and normalized != "free"


def _mask_email(email: str | None) -> str:
    """Redact an email for display: keep just enough to be recognizable to its owner.

    ``jane.doe@acme.com`` -> ``ja***@a***`` — never expose the full address or domain so
    others reading the channel cannot harvest account identities.
    """
    if not email or "@" not in email:
        return "hidden"
    local, _, domain = email.partition("@")
    local_hint = local[:2] if local else ""
    domain_hint = domain[:1] if domain else ""
    return f"{local_hint}***@{domain_hint}***"


def _account_identity_fields(account: Account) -> list[DiscordEmbedField]:
    # Only non-sensitive identifiers: the opaque account id (provider id + hashed workspace)
    # and a masked email. Raw email and workspace label are intentionally omitted.
    return [
        DiscordEmbedField("Account ID", account.id[:12]),
        DiscordEmbedField("Account", _mask_email(account.email)),
        DiscordEmbedField("Plan", account.plan_type or "unknown"),
    ]


def _usage_embed(account: Account, used_percent: float, reset_at: int | None) -> DiscordEmbed:
    fields = _account_identity_fields(account)
    fields.append(DiscordEmbedField("Usage (5h window)", f"{used_percent:.1f}%"))
    if reset_at is not None:
        fields.append(DiscordEmbedField("Resets", f"<t:{reset_at}:R>", inline=True))
    return DiscordEmbed(
        title="⚠️ Account usage high",
        description=f"Primary (5h) window reached {used_percent:.1f}%.",
        color=_USAGE_COLOR,
        fields=fields,
    )


def _needs_login_embed(account: Account) -> DiscordEmbed:
    return DiscordEmbed(
        title="🔐 Account needs login",
        description="Account entered reauth_required and must be re-authenticated.",
        color=_LOGIN_COLOR,
        fields=_account_identity_fields(account),
    )


def _account_connected_embed(account: Account) -> DiscordEmbed:
    return DiscordEmbed(
        title="🆕 New account connected",
        description="A new account was connected to the pool.",
        color=_CONNECTED_COLOR,
        fields=_account_identity_fields(account),
    )


def _plan_free_embed(account: Account, previous_plan: str | None) -> DiscordEmbed:
    fields = _account_identity_fields(account)
    if previous_plan:
        fields.append(DiscordEmbedField("Previous plan", previous_plan))
    return DiscordEmbed(
        title="⬇️ Account downgraded to free",
        description="Account plan ended and reverted to free.",
        color=_PLAN_COLOR,
        fields=fields,
    )


class AlertEvaluator:
    """Evaluates account degradation events and dispatches once-per-occurrence alerts."""

    def __init__(self, store: AlertStateStore, sender: WebhookSender) -> None:
        self._store = store
        self._sender = sender

    async def evaluate(
        self,
        accounts: Collection[Account],
        primary_usage: Mapping[str, UsageHistory],
        config: AlertConfig,
        *,
        now: datetime | None = None,
    ) -> int:
        if not config.active:
            return 0
        webhook_url = config.webhook_url
        assert webhook_url is not None  # guaranteed by config.active
        moment = now if now is not None else utcnow()
        account_ids = [account.id for account in accounts]
        signatures = await self._store.load_signatures(account_ids)

        sent = 0
        for account in accounts:
            # Account-connected is evaluated first so its baseline seeding does not depend on
            # other kinds, and a genuinely new account gets exactly one connect alert.
            if config.on_account_connected:
                sent += await self._evaluate_account_connected(account, signatures, webhook_url, moment)
            if config.on_usage:
                sent += await self._evaluate_usage(
                    account, primary_usage.get(account.id), signatures, config, webhook_url
                )
            if config.on_needs_login:
                sent += await self._evaluate_needs_login(account, signatures, webhook_url)
            if config.on_plan_downgrade:
                sent += await self._evaluate_plan_free(account, signatures, webhook_url)
        return sent

    async def _evaluate_account_connected(
        self,
        account: Account,
        signatures: dict[tuple[str, str], str | None],
        webhook_url: str,
        now: datetime,
    ) -> int:
        key = (account.id, AlertKind.ACCOUNT_CONNECTED.value)
        if key in signatures:
            return 0
        created_at = account.created_at
        is_new = created_at is not None and (now - created_at).total_seconds() <= _NEW_ACCOUNT_MAX_AGE_SECONDS
        if is_new:
            if not await self._sender.send_embed(webhook_url, _account_connected_embed(account)):
                # Delivery failed: do not seed, so the connect alert is retried next cycle.
                return 0
        await self._store.upsert(account.id, AlertKind.ACCOUNT_CONNECTED.value, _ACCOUNT_CONNECTED_SIGNATURE)
        signatures[key] = _ACCOUNT_CONNECTED_SIGNATURE
        return 1 if is_new else 0

    async def _evaluate_usage(
        self,
        account: Account,
        entry: UsageHistory | None,
        signatures: dict[tuple[str, str], str | None],
        config: AlertConfig,
        webhook_url: str,
    ) -> int:
        if entry is None or entry.used_percent < config.usage_threshold_pct:
            return 0
        signature = str(entry.reset_at) if entry.reset_at is not None else _NO_RESET_SIGNATURE
        key = (account.id, AlertKind.USAGE_PRIMARY.value)
        if signatures.get(key) == signature:
            return 0
        embed = _usage_embed(account, entry.used_percent, entry.reset_at)
        if not await self._sender.send_embed(webhook_url, embed):
            return 0
        await self._store.upsert(account.id, AlertKind.USAGE_PRIMARY.value, signature)
        signatures[key] = signature
        return 1

    async def _evaluate_needs_login(
        self,
        account: Account,
        signatures: dict[tuple[str, str], str | None],
        webhook_url: str,
    ) -> int:
        key = (account.id, AlertKind.NEEDS_LOGIN.value)
        stored = signatures.get(key)
        if account.status == AccountStatus.REAUTH_REQUIRED:
            if stored == _NEEDS_LOGIN_SIGNATURE:
                return 0
            if not await self._sender.send_embed(webhook_url, _needs_login_embed(account)):
                return 0
            await self._store.upsert(account.id, AlertKind.NEEDS_LOGIN.value, _NEEDS_LOGIN_SIGNATURE)
            signatures[key] = _NEEDS_LOGIN_SIGNATURE
            return 1
        if key in signatures:
            await self._store.delete(account.id, AlertKind.NEEDS_LOGIN.value)
            signatures.pop(key, None)
        return 0

    async def _evaluate_plan_free(
        self,
        account: Account,
        signatures: dict[tuple[str, str], str | None],
        webhook_url: str,
    ) -> int:
        key = (account.id, AlertKind.PLAN_FREE.value)
        current = account.plan_type or "unknown"
        if key not in signatures:
            # Baseline seeding: record the current plan without alerting so pre-existing
            # free accounts do not fire on first evaluation.
            await self._store.upsert(account.id, AlertKind.PLAN_FREE.value, current)
            signatures[key] = current
            return 0
        previous = signatures[key]
        if previous == current:
            return 0
        is_downgrade = _is_paid(previous) and _is_free(current)
        if is_downgrade:
            if not await self._sender.send_embed(webhook_url, _plan_free_embed(account, previous)):
                # Delivery failed: keep the old signature so the downgrade is retried.
                return 0
        await self._store.upsert(account.id, AlertKind.PLAN_FREE.value, current)
        signatures[key] = current
        return 1 if is_downgrade else 0
