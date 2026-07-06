import { useState } from "react";
import { Bell } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { buildSettingsUpdateRequest } from "@/features/settings/payload";
import type { DashboardSettings, SettingsUpdateRequest } from "@/features/settings/schemas";

export type DiscordAlertsSettingsProps = {
  settings: DashboardSettings;
  busy: boolean;
  onSave: (payload: SettingsUpdateRequest) => Promise<void>;
};

const THRESHOLD_PATTERN = /^\d+(\.\d+)?$/;

type ToggleRowProps = {
  label: string;
  description: string;
  checked: boolean;
  disabled: boolean;
  onChange: (value: boolean) => void;
};

function ToggleRow({ label, description, checked, disabled, onChange }: ToggleRowProps) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border p-3">
      <div className="space-y-1">
        <p className="text-sm font-medium">{label}</p>
        <p className="text-xs text-muted-foreground">{description}</p>
      </div>
      <Switch checked={checked} disabled={disabled} onCheckedChange={onChange} aria-label={label} />
    </div>
  );
}

export function DiscordAlertsSettings({ settings, busy, onSave }: DiscordAlertsSettingsProps) {
  const alertsEnabled = settings.discordAlertsEnabled ?? false;
  const savedThreshold = settings.discordAlertUsageThresholdPct ?? 95;
  const onUsage = settings.discordAlertOnUsage ?? true;
  const onNeedsLogin = settings.discordAlertOnNeedsLogin ?? true;
  const onPlanDowngrade = settings.discordAlertOnPlanDowngrade ?? true;
  const onAccountConnected = settings.discordAlertOnAccountConnected ?? true;

  const [webhookUrl, setWebhookUrl] = useState(settings.discordWebhookUrl ?? "");
  const [threshold, setThreshold] = useState(String(savedThreshold));

  const trimmedUrl = webhookUrl.trim();
  const urlValid = trimmedUrl === "" || /^https?:\/\//.test(trimmedUrl);

  const trimmedThreshold = threshold.trim();
  const thresholdValid = THRESHOLD_PATTERN.test(trimmedThreshold);
  const parsedThreshold = thresholdValid ? Number.parseFloat(trimmedThreshold) : Number.NaN;
  const thresholdInRange =
    Number.isFinite(parsedThreshold) && parsedThreshold > 0 && parsedThreshold <= 100;

  const savedUrl = settings.discordWebhookUrl ?? "";
  const configChanged =
    (urlValid && trimmedUrl !== savedUrl) ||
    (thresholdInRange && parsedThreshold !== savedThreshold);
  const canSaveConfig = !busy && urlValid && thresholdInRange && configChanged;

  const patch = (partial: Partial<SettingsUpdateRequest>) =>
    void onSave(buildSettingsUpdateRequest(settings, partial));

  const saveConfig = () =>
    patch({
      discordWebhookUrl: trimmedUrl === "" ? null : trimmedUrl,
      discordAlertUsageThresholdPct: parsedThreshold,
    });

  return (
    <section className="rounded-xl border bg-card p-5">
      <div className="space-y-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10">
            <Bell className="h-4 w-4 text-primary" aria-hidden="true" />
          </div>
          <div>
            <h3 className="text-sm font-semibold">Discord alerts</h3>
            <p className="text-xs text-muted-foreground">
              Send Discord webhook notifications when accounts degrade. Alerts never include the
              raw email or workspace — only a masked identifier.
            </p>
          </div>
        </div>

        <ToggleRow
          label="Enable Discord alerts"
          description="Master switch for all account alert notifications."
          checked={alertsEnabled}
          disabled={busy}
          onChange={(value) => patch({ discordAlertsEnabled: value })}
        />

        <div className="flex flex-col gap-2 rounded-lg border p-3">
          <div>
            <p className="text-sm font-medium">Webhook URL</p>
            <p className="text-xs text-muted-foreground">The Discord webhook that receives alerts.</p>
          </div>
          <div className="flex items-center gap-2">
            <Input
              type="url"
              inputMode="url"
              placeholder="https://discord.com/api/webhooks/…"
              value={webhookUrl}
              disabled={busy}
              onChange={(event) => setWebhookUrl(event.target.value)}
              className="h-8 flex-1 text-xs"
              aria-label="Discord webhook URL"
            />
          </div>
          {!urlValid ? (
            <p className="text-xs font-medium text-destructive">
              Enter an http(s) URL or leave blank to disable delivery.
            </p>
          ) : null}
        </div>

        <div className="flex flex-col gap-2 rounded-lg border p-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-medium">Usage alert threshold</p>
            <p className="text-xs text-muted-foreground">
              Percent of the 5-hour window that triggers a usage alert.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Input
              type="number"
              min={1}
              max={100}
              step={1}
              inputMode="decimal"
              value={threshold}
              disabled={busy}
              onChange={(event) => setThreshold(event.target.value)}
              className="h-8 w-24 text-xs"
              aria-label="Usage alert threshold percent"
            />
            <span className="text-xs text-muted-foreground">%</span>
          </div>
        </div>

        {!thresholdInRange && trimmedThreshold !== "" ? (
          <p className="text-xs font-medium text-destructive">
            Enter a threshold between 1 and 100.
          </p>
        ) : null}

        <div className="flex justify-end">
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-8 text-xs"
            disabled={!canSaveConfig}
            onClick={saveConfig}
          >
            Save webhook &amp; threshold
          </Button>
        </div>

        <div className="space-y-2">
          <p className="text-xs font-semibold text-muted-foreground">Alert events</p>
          <ToggleRow
            label="Usage reached threshold"
            description="Account's 5-hour window crossed the usage threshold."
            checked={onUsage}
            disabled={busy}
            onChange={(value) => patch({ discordAlertOnUsage: value })}
          />
          <ToggleRow
            label="Needs login"
            description="Account entered reauth_required and must be re-authenticated."
            checked={onNeedsLogin}
            disabled={busy}
            onChange={(value) => patch({ discordAlertOnNeedsLogin: value })}
          />
          <ToggleRow
            label="Downgraded to free"
            description="Account's paid plan ended and reverted to free."
            checked={onPlanDowngrade}
            disabled={busy}
            onChange={(value) => patch({ discordAlertOnPlanDowngrade: value })}
          />
          <ToggleRow
            label="New account connected"
            description="A newly connected account joined the pool."
            checked={onAccountConnected}
            disabled={busy}
            onChange={(value) => patch({ discordAlertOnAccountConnected: value })}
          />
        </div>
      </div>
    </section>
  );
}
