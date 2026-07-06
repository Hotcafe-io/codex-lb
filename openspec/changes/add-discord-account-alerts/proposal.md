## Why

Operators have no proactive signal when an account degrades. Today they must watch the
dashboard to notice that an account is about to exhaust its 5-hour window, has fallen into
`reauth_required` (needs a fresh login), or has lost its paid plan and reverted to `free`.
Each of these is operationally urgent — routing capacity drops or an account silently stops
serving — but is only discoverable by polling the UI.

## What Changes

- Add operator-configurable Discord webhook alerting, driven from dashboard settings.
- Alert when an account's primary (5-hour) usage window reaches a configurable threshold
  (default 95%).
- Alert when an account transitions into `reauth_required` (login required).
- Alert when an account's plan is downgraded to `free` (paid plan ended).
- Alert when a new account is connected to the pool (first observed within a recency window;
  pre-existing accounts are seeded silently so rollout does not alert-storm).
- Redact sensitive data in every alert: never include the raw account email or workspace
  label; show only the opaque account id, a masked email, and the plan type.
- Deliver each alert exactly once per occurrence: usage alerts re-arm on the next 5-hour
  window, login alerts re-arm when the account recovers, plan alerts re-arm when the account
  returns to a paid plan. Baseline state is seeded without alerting so pre-existing free /
  reauth accounts do not fire on first evaluation.
- Run a leader-gated background evaluator so multi-instance deployments emit each alert once.

## Capabilities

### New Capabilities

- `account-alerts`: operator-configurable Discord webhook notifications for account usage,
  login, and plan-downgrade events, with once-per-occurrence delivery semantics.

### Modified Capabilities

- `frontend-architecture`: dashboard settings must expose the Discord alert configuration
  (enable toggle, webhook URL, usage threshold, per-event toggles).

## Impact

- Adds `dashboard_settings` columns for the alert configuration and a new
  `account_alert_state` table for once-per-occurrence dedup (requires an Alembic migration).
- Adds `app/modules/alerts/` (evaluator, scheduler, repository) and
  `app/core/clients/discord.py` (best-effort webhook client).
- Wires a new alert scheduler into the application lifespan.
- Threads the new settings fields through the settings schema, service, repository, and API,
  and through the frontend settings schema, API mapping, and settings page.
- Requires backend regression coverage (evaluator dedup/rearm, webhook client best-effort,
  settings round-trip, migration up/down) and frontend coverage for the new settings section.
