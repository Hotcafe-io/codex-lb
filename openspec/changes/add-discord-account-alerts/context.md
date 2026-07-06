# Context — Discord account alerts

## Purpose

Give operators a push signal for the three account degradations that reduce routing capacity
without any dashboard interaction: the 5-hour window nearing exhaustion, an account needing
re-login, and a paid plan lapsing to `free`.

## Design decisions

- **Periodic evaluator, not mutation-site hooks.** Reauth and plan changes are written from
  several code paths (usage refresh, proxy 401 handling, auth guardian). A single leader-gated
  evaluator that reads current account state each cycle covers every path, is restart-safe,
  and is independently testable. This is preferred over edge-detection scattered across every
  writer.
- **Signature-based dedup table.** `account_alert_state(account_id, alert_kind, signature,
  sent_at)` records the last-alerted occurrence per `(account, kind)`. An alert fires only
  when the current occurrence signature differs from the stored one, giving idempotent
  once-per-occurrence delivery even across restarts and concurrent instances.
  - `usage_primary`: signature = the primary window `reset_at` (the window instance). Re-arms
    automatically each new window.
  - `needs_login`: signature = `"reauth"` while in `reauth_required`; cleared on recovery so a
    later episode re-alerts.
  - `plan_free`: signature = the observed `plan_type` each cycle. Alert only when the prior
    signature was a known paid plan and the new value is `free`; first observation seeds the
    baseline without alerting.
  - `account_connected`: signature = `"seen"`. First observation alerts only when
    `created_at` is within the new-account recency window (default 1h); otherwise it is seeded
    silently. This keeps genuinely new imports loud while pre-existing accounts at rollout stay
    quiet.
- **Privacy by default.** Alert embeds never carry the raw email or workspace label — only the
  opaque account id (provider id + hashed workspace), a masked email (`ja***@a***`), and the
  plan. The channel may be visible to people who should not see full account identities.
- **Best-effort delivery.** The webhook client never raises into the evaluator. On failure the
  signature is not persisted, so the alert retries next cycle rather than being lost or
  duplicated.
- **Operator config in the DB, not env.** Chosen so the webhook URL and thresholds can change
  at runtime from the dashboard without a restart, consistent with the existing
  `dashboard_settings` pattern.

## Failure modes

- Discord 429 / 5xx / timeout: logged at warning, signature not persisted, retried next cycle.
- Webhook URL removed while enabled: evaluator is inert (no outbound calls).
- Non-leader instances: skip evaluation entirely.
- Pre-existing `free` / `reauth_required` accounts at rollout: baseline-seeded, so no alert
  storm on first evaluation (usage/login alerts for an already-hot or already-reauth account
  fire once, which is the desired "you have a problem now" signal; plan-downgrade requires an
  observed transition and stays silent for baseline-free accounts).

## Example alert payload

Usage threshold alert embed fields: account label/email, short account id, plan, primary
`used_percent`, and the window `reset_at` time. Login and plan alerts carry the account
identity plus the triggering condition. Embed color varies by severity.
