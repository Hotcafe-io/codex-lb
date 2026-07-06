from __future__ import annotations

from collections.abc import Collection
from datetime import datetime, timedelta

import pytest

from app.core.clients.discord import DiscordEmbed
from app.core.utils.time import utcnow
from app.db.models import Account, AccountStatus, UsageHistory
from app.modules.alerts.service import AlertConfig, AlertEvaluator, AlertKind

pytestmark = pytest.mark.unit


class FakeStore:
    def __init__(self, initial: dict[tuple[str, str], str | None] | None = None) -> None:
        self.state: dict[tuple[str, str], str | None] = dict(initial or {})

    async def load_signatures(self, account_ids: Collection[str]) -> dict[tuple[str, str], str | None]:
        ids = set(account_ids)
        return {key: value for key, value in self.state.items() if key[0] in ids}

    async def upsert(self, account_id: str, alert_kind: str, signature: str | None) -> None:
        self.state[(account_id, alert_kind)] = signature

    async def delete(self, account_id: str, alert_kind: str) -> None:
        self.state.pop((account_id, alert_kind), None)


class FakeSender:
    def __init__(self, *, succeed: bool = True) -> None:
        self.succeed = succeed
        self.sent: list[tuple[str, DiscordEmbed]] = []

    async def send_embed(self, webhook_url: str, embed: DiscordEmbed) -> bool:
        self.sent.append((webhook_url, embed))
        return self.succeed


def _config(**overrides: object) -> AlertConfig:
    base: dict[str, object] = {
        "enabled": True,
        "webhook_url": "https://discord.test/webhook",
        "usage_threshold_pct": 95.0,
        "on_usage": True,
        "on_needs_login": True,
        "on_plan_downgrade": True,
        "on_account_connected": False,
    }
    base.update(overrides)
    return AlertConfig(**base)  # type: ignore[arg-type]


def _account(
    account_id: str = "acc-1",
    *,
    plan_type: str = "plus",
    status: AccountStatus = AccountStatus.ACTIVE,
    created_at: datetime | None = None,
) -> Account:
    return Account(
        id=account_id,
        email=f"{account_id}@example.com",
        plan_type=plan_type,
        status=status,
        created_at=created_at,
        access_token_encrypted=b"",
        refresh_token_encrypted=b"",
        id_token_encrypted=b"",
    )


def _usage(account_id: str, used_percent: float, reset_at: int | None = 1000) -> UsageHistory:
    return UsageHistory(
        account_id=account_id,
        used_percent=used_percent,
        reset_at=reset_at,
        window="primary",
    )


async def _seed_plan_baseline(evaluator: AlertEvaluator, account: Account) -> None:
    # First evaluation seeds plan baseline without alerting.
    await evaluator.evaluate([account], {}, _config(on_usage=False, on_needs_login=False))


# --- inert configurations -------------------------------------------------


async def test_disabled_config_does_nothing() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    account = _account(status=AccountStatus.REAUTH_REQUIRED)
    sent = await evaluator.evaluate([account], {}, _config(enabled=False))
    assert sent == 0
    assert sender.sent == []
    assert store.state == {}


async def test_blank_webhook_is_inert() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    account = _account(status=AccountStatus.REAUTH_REQUIRED)
    sent = await evaluator.evaluate([account], {}, _config(webhook_url="   "))
    assert sent == 0
    assert sender.sent == []


# --- usage threshold ------------------------------------------------------


async def test_usage_threshold_alerts_once_then_dedupes() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    account = _account()
    config = _config(on_needs_login=False, on_plan_downgrade=False)

    sent1 = await evaluator.evaluate([account], {account.id: _usage(account.id, 96.0, 1000)}, config)
    assert sent1 == 1
    assert len(sender.sent) == 1

    # Still above threshold, same window -> no repeat.
    sent2 = await evaluator.evaluate([account], {account.id: _usage(account.id, 98.0, 1000)}, config)
    assert sent2 == 0
    assert len(sender.sent) == 1


async def test_usage_below_threshold_does_not_alert() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    account = _account()
    config = _config(on_needs_login=False, on_plan_downgrade=False)
    sent = await evaluator.evaluate([account], {account.id: _usage(account.id, 94.9, 1000)}, config)
    assert sent == 0
    assert sender.sent == []


async def test_usage_rearms_on_new_window() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    account = _account()
    config = _config(on_needs_login=False, on_plan_downgrade=False)

    await evaluator.evaluate([account], {account.id: _usage(account.id, 96.0, 1000)}, config)
    # New window (new reset_at) hitting threshold again -> re-arm and alert.
    sent = await evaluator.evaluate([account], {account.id: _usage(account.id, 97.0, 2000)}, config)
    assert sent == 1
    assert len(sender.sent) == 2


async def test_usage_failed_delivery_not_persisted_and_retried() -> None:
    store = FakeStore()
    sender = FakeSender(succeed=False)
    evaluator = AlertEvaluator(store, sender)
    account = _account()
    config = _config(on_needs_login=False, on_plan_downgrade=False)

    sent = await evaluator.evaluate([account], {account.id: _usage(account.id, 96.0, 1000)}, config)
    assert sent == 0
    assert (account.id, AlertKind.USAGE_PRIMARY.value) not in store.state

    # Recovery: sender now succeeds and the same condition retries.
    sender.succeed = True
    sent_retry = await evaluator.evaluate([account], {account.id: _usage(account.id, 96.0, 1000)}, config)
    assert sent_retry == 1


# --- needs login ----------------------------------------------------------


async def test_needs_login_alerts_once_and_rearms_on_recovery() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_plan_downgrade=False)

    reauth = _account(status=AccountStatus.REAUTH_REQUIRED)
    assert await evaluator.evaluate([reauth], {}, config) == 1
    # Still reauth -> no repeat.
    assert await evaluator.evaluate([reauth], {}, config) == 0

    # Recovery clears the signature.
    recovered = _account(status=AccountStatus.ACTIVE)
    assert await evaluator.evaluate([recovered], {}, config) == 0
    assert (recovered.id, AlertKind.NEEDS_LOGIN.value) not in store.state

    # New reauth episode alerts again.
    assert await evaluator.evaluate([reauth], {}, config) == 1


async def test_needs_login_failed_delivery_retries() -> None:
    store = FakeStore()
    sender = FakeSender(succeed=False)
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_plan_downgrade=False)
    reauth = _account(status=AccountStatus.REAUTH_REQUIRED)
    assert await evaluator.evaluate([reauth], {}, config) == 0
    assert (reauth.id, AlertKind.NEEDS_LOGIN.value) not in store.state
    sender.succeed = True
    assert await evaluator.evaluate([reauth], {}, config) == 1


# --- plan downgrade -------------------------------------------------------


async def test_plan_downgrade_alerts_on_paid_to_free_transition() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False)

    paid = _account(plan_type="plus")
    await _seed_plan_baseline(evaluator, paid)  # seeds "plus", no alert
    assert sender.sent == []

    free = _account(plan_type="free")
    sent = await evaluator.evaluate([free], {}, config)
    assert sent == 1
    assert len(sender.sent) == 1


async def test_plan_baseline_free_account_does_not_alert() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False)

    free = _account(plan_type="free")
    # First observation seeds baseline "free" -> no alert.
    assert await evaluator.evaluate([free], {}, config) == 0
    # Still free -> no alert.
    assert await evaluator.evaluate([free], {}, config) == 0
    assert sender.sent == []


async def test_plan_unknown_to_free_does_not_alert() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False)

    unknown = _account(plan_type="unknown")
    await _seed_plan_baseline(evaluator, unknown)
    free = _account(plan_type="free")
    # unknown -> free is not a paid downgrade.
    assert await evaluator.evaluate([free], {}, config) == 0
    assert sender.sent == []


async def test_plan_downgrade_failed_delivery_retries() -> None:
    store = FakeStore()
    sender = FakeSender(succeed=False)
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False)

    paid = _account(plan_type="pro")
    await _seed_plan_baseline(evaluator, paid)
    free = _account(plan_type="free")
    assert await evaluator.evaluate([free], {}, config) == 0
    # Signature must still reflect the paid plan so the downgrade retries.
    assert store.state[(free.id, AlertKind.PLAN_FREE.value)] == "pro"
    sender.succeed = True
    assert await evaluator.evaluate([free], {}, config) == 1


async def test_account_connected_alerts_once_for_new_account() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False, on_plan_downgrade=False, on_account_connected=True)

    now = utcnow()
    fresh = _account(created_at=now - timedelta(seconds=30))
    assert await evaluator.evaluate([fresh], {}, config, now=now) == 1
    assert len(sender.sent) == 1
    # Already seen -> no repeat.
    assert await evaluator.evaluate([fresh], {}, config, now=now) == 0
    assert len(sender.sent) == 1


async def test_account_connected_skips_preexisting_account() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False, on_plan_downgrade=False, on_account_connected=True)

    now = utcnow()
    old = _account(created_at=now - timedelta(hours=5))
    # Old account is baseline-seeded silently, no alert.
    assert await evaluator.evaluate([old], {}, config, now=now) == 0
    assert sender.sent == []
    assert (old.id, AlertKind.ACCOUNT_CONNECTED.value) in store.state


async def test_account_connected_failed_delivery_retries() -> None:
    store = FakeStore()
    sender = FakeSender(succeed=False)
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=False, on_needs_login=False, on_plan_downgrade=False, on_account_connected=True)

    now = utcnow()
    fresh = _account(created_at=now - timedelta(seconds=30))
    assert await evaluator.evaluate([fresh], {}, config, now=now) == 0
    assert (fresh.id, AlertKind.ACCOUNT_CONNECTED.value) not in store.state
    sender.succeed = True
    assert await evaluator.evaluate([fresh], {}, config, now=now) == 1


async def test_alerts_never_expose_raw_email() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    config = _config(on_usage=True, on_needs_login=True, on_plan_downgrade=False, on_account_connected=False)

    account = Account(
        id="acct-opaque-123456789",
        email="jane.doe@secret-corp.com",
        plan_type="plus",
        status=AccountStatus.REAUTH_REQUIRED,
        workspace_label="Secret Corp Internal",
        access_token_encrypted=b"",
        refresh_token_encrypted=b"",
        id_token_encrypted=b"",
    )
    await evaluator.evaluate([account], {account.id: _usage(account.id, 99.0, 1000)}, config)

    assert sender.sent, "expected at least one alert"
    for _url, embed in sender.sent:
        payload = repr(embed.to_payload())
        assert "jane.doe@secret-corp.com" not in payload
        assert "secret-corp.com" not in payload
        assert "Secret Corp Internal" not in payload


async def test_per_event_toggle_gates_only_its_alert() -> None:
    store = FakeStore()
    sender = FakeSender()
    evaluator = AlertEvaluator(store, sender)
    # login off, usage + plan on
    config = _config(on_needs_login=False)

    reauth_hot = _account(status=AccountStatus.REAUTH_REQUIRED)
    sent = await evaluator.evaluate(
        [reauth_hot],
        {reauth_hot.id: _usage(reauth_hot.id, 99.0, 1000)},
        config,
    )
    # usage alert fires, login does not
    assert sent == 1
    assert (reauth_hot.id, AlertKind.USAGE_PRIMARY.value) in store.state
    assert (reauth_hot.id, AlertKind.NEEDS_LOGIN.value) not in store.state
