## ADDED Requirements

### Requirement: Dashboard settings expose Discord alert configuration

The dashboard settings page MUST let operators configure Discord alerting. The settings
payload and form MUST expose an enable toggle, a webhook URL field, a usage threshold percent
input (default `95`), and independent toggles for the usage, login, and plan-downgrade
alerts. The settings update request MUST round-trip these fields to the backend, and the
webhook URL MUST be treated as a nullable string.

#### Scenario: Alert settings render and persist
- **WHEN** an operator opens dashboard settings
- **THEN** the Discord alerts section shows the enable toggle, webhook URL, usage threshold,
  and per-event toggles reflecting the persisted configuration

#### Scenario: Alert settings round-trip
- **WHEN** an operator enables alerting, sets a webhook URL and threshold, and saves
- **THEN** the update request carries the new values to the backend
- **AND** a subsequent settings fetch reflects the saved configuration
