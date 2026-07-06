## 1. Schema And Persistence

- [x] 1.1 Add `dashboard_settings` columns: `discord_alerts_enabled`, `discord_webhook_url`,
  `discord_alert_usage_threshold_pct`, `discord_alert_on_usage`,
  `discord_alert_on_needs_login`, `discord_alert_on_plan_downgrade`,
  `discord_alert_on_account_connected` in `app/db/models.py`.
- [x] 1.2 Add the `account_alert_state` table (`account_id`, `alert_kind`, `signature`,
  `sent_at`) with a composite primary key on `(account_id, alert_kind)` in `app/db/models.py`.
- [x] 1.3 Add an Alembic migration on the current head that creates the new settings columns
  (with server defaults) and the `account_alert_state` table, with a matching downgrade.

## 2. Backend Alerts Module

- [x] 2.1 Add `app/core/clients/discord.py`: a best-effort aiohttp webhook client that POSTs an
  embed and never raises; failures/non-2xx return a falsey result and log a warning.
- [x] 2.2 Add `app/modules/alerts/repository.py`: read/write `account_alert_state` signatures.
- [x] 2.3 Add `app/modules/alerts/service.py`: `AlertEvaluator` that evaluates usage,
  needs-login, plan-downgrade, and new-account events per account against stored signatures,
  seeds baselines, redacts sensitive data (masked email, no workspace label), and persists a
  signature only after a successful delivery.
- [x] 2.4 Add `app/modules/alerts/scheduler.py`: leader-gated periodic scheduler
  (`build_alerts_scheduler`); inert when disabled or webhook URL blank.
- [x] 2.5 Wire `build_alerts_scheduler()` start/stop into `app/main.py` lifespan.

## 3. Settings Threading

- [x] 3.1 Extend `DashboardSettingsData` / `DashboardSettingsUpdateData` and the settings
  service get/update mappings with the new fields.
- [x] 3.2 Extend `SettingsRepository.get_or_create()` defaults and `update()` signature.
- [x] 3.3 Extend `DashboardSettingsResponse` / `DashboardSettingsUpdateRequest` schemas and the
  settings API response builder, update handler, and audit changed-fields list.

## 4. Frontend

- [x] 4.1 Extend `frontend/src/features/settings/schemas.ts`
  (`DashboardSettingsSchema` + update request) with the new fields.
- [x] 4.2 Extend `buildSettingsUpdateRequest` and the mock factory for the new fields.
- [x] 4.3 Add a Discord alerts settings section component and mount it in `settings-page.tsx`.

## 5. Tests And Validation

- [x] 5.1 Backend: evaluator dedup/rearm for all events, baseline seeding (plan + new-account),
  privacy redaction, and delivery-failure does-not-persist-signature.
- [x] 5.2 Backend: Discord client builds the expected payload and is best-effort on failure.
- [x] 5.3 Backend: settings round-trip for the new fields and migration upgrade/downgrade.
- [x] 5.4 Frontend: settings schema/component coverage for the new section.
- [x] 5.5 Run `openspec validate --strict`, `uv run ruff`, `uv run ty check`, and the backend +
  frontend test suites.
