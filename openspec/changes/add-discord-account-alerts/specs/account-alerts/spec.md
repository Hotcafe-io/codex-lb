## ADDED Requirements

### Requirement: Discord alert configuration is operator-controlled

The service MUST expose Discord alerting configuration through dashboard settings. The
configuration MUST include an enable flag, a webhook URL, a usage threshold percent
(default `95.0`), and independent per-event toggles for the usage, login, and plan-downgrade
alerts. Alerting MUST be inert when the enable flag is off or the webhook URL is blank; in
that case no evaluation side effects and no outbound requests occur.

#### Scenario: Alerts disabled by default
- **WHEN** an operator has never configured Discord alerting
- **THEN** the persisted settings report alerting disabled with a null webhook URL and a
  usage threshold of `95.0`

#### Scenario: Blank webhook URL suppresses delivery
- **WHEN** Discord alerting is enabled but the webhook URL is blank
- **THEN** the evaluator performs no outbound requests and records no alert state

#### Scenario: Per-event toggles gate their own alert
- **WHEN** the login-alert toggle is off while the usage and plan toggles are on
- **THEN** login transitions produce no alert
- **AND** usage-threshold and plan-downgrade events still alert normally

### Requirement: Usage-threshold alerts fire once per 5-hour window

The service MUST emit exactly one usage alert for a given primary (5-hour) window instance
when that window's `used_percent` reaches the configured threshold. The service MUST re-arm
and emit again only after the window resets (a new primary-window
`reset_at`) and the threshold is reached again. A window that stays at or above the threshold
across evaluations MUST NOT produce duplicate alerts.

#### Scenario: Threshold crossing alerts once
- **WHEN** an account's primary window `used_percent` rises from below the threshold to at or
  above it
- **THEN** exactly one usage alert is delivered for that window
- **AND** subsequent evaluations of the same window at or above the threshold deliver no
  further alerts

#### Scenario: New window re-arms the alert
- **WHEN** the primary window resets to a new `reset_at` and again reaches the threshold
- **THEN** exactly one new usage alert is delivered for the new window

### Requirement: Login-required alerts fire once per reauth episode

When an account transitions into `reauth_required`, the service MUST emit exactly one
login-required alert. It MUST NOT emit again while the account remains in `reauth_required`.
It MUST re-arm when the account leaves `reauth_required`, so a later reauth episode alerts
again.

#### Scenario: Entering reauth alerts once
- **WHEN** an account transitions from any non-`reauth_required` status into `reauth_required`
- **THEN** exactly one login-required alert is delivered
- **AND** repeated evaluations while still `reauth_required` deliver no further alerts

#### Scenario: Recovery re-arms the alert
- **WHEN** an account recovers to a non-`reauth_required` status and later returns to
  `reauth_required`
- **THEN** exactly one new login-required alert is delivered

### Requirement: Plan-downgrade alerts fire once per downgrade to free

When an account's `plan_type` transitions from a paid plan to `free`, the service MUST emit
exactly one plan-downgrade alert. Accounts already observed as `free` when alert state is
first seeded MUST NOT alert, so pre-existing free accounts do not fire on first evaluation.
The alert MUST re-arm when the account returns to a paid plan.

#### Scenario: Paid-to-free transition alerts once
- **WHEN** an account previously observed on a paid plan is next observed as `free`
- **THEN** exactly one plan-downgrade alert is delivered

#### Scenario: Baseline free account does not alert
- **WHEN** an account is `free` at the first evaluation that seeds its alert state
- **THEN** no plan-downgrade alert is delivered for that baseline observation

### Requirement: New-account alerts fire once per newly connected account

The service MUST emit exactly one new-account alert when an account is observed for the first
time and was created within the new-account recency window. Accounts
observed for the first time whose creation predates the recency window (pre-existing accounts
at rollout, or a long restart gap) MUST be baseline-seeded silently without alerting. Once an
account has been observed, it MUST NOT produce further new-account alerts.

#### Scenario: Newly connected account alerts once
- **WHEN** an account created within the recency window is observed for the first time
- **THEN** exactly one new-account alert is delivered
- **AND** subsequent evaluations of the same account deliver no further new-account alerts

#### Scenario: Pre-existing account is seeded silently
- **WHEN** an account whose creation predates the recency window is observed for the first time
- **THEN** no new-account alert is delivered
- **AND** the account is recorded as observed so it never back-fills a new-account alert

### Requirement: Alerts MUST NOT expose sensitive account data

Alert messages MUST NOT include raw personally identifying or sensitive account data. The raw
account email address and workspace label MUST NOT appear in any delivered alert. Alerts MAY
include the opaque account identifier, a masked email, and the plan type.

#### Scenario: Raw email and workspace are redacted
- **WHEN** any alert is delivered for an account
- **THEN** the message contains neither the raw email address nor the workspace label
- **AND** any email shown is masked

### Requirement: Alert delivery is best-effort and leader-gated

Alert evaluation MUST run on a leader-gated background schedule so that multi-instance
deployments emit each alert at most once. Webhook delivery MUST be best-effort: a delivery
failure (network error or non-2xx response) MUST NOT raise into the evaluator and MUST NOT
persist the alert's dedup signature, so the alert is retried on the next evaluation. A
successful delivery MUST persist the signature so the alert is not repeated.

#### Scenario: Failed delivery is retried
- **WHEN** a webhook delivery attempt fails with a network error or non-2xx status
- **THEN** the alert's dedup signature is not persisted
- **AND** the same condition is re-evaluated and retried on the next cycle

#### Scenario: Only the leader evaluates
- **WHEN** an instance does not hold leadership
- **THEN** it performs no alert evaluation and no outbound delivery
