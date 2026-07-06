import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DiscordAlertsSettings } from "@/features/settings/components/discord-alerts-settings";
import { createDashboardSettings } from "@/test/mocks/factories";

describe("DiscordAlertsSettings", () => {
  it("renders event toggles reflecting the persisted configuration", () => {
    const settings = createDashboardSettings({
      discordAlertsEnabled: true,
      discordWebhookUrl: "https://discord.com/api/webhooks/1/token",
      discordAlertUsageThresholdPct: 90,
      discordAlertOnNeedsLogin: false,
    });

    render(<DiscordAlertsSettings settings={settings} busy={false} onSave={vi.fn().mockResolvedValue(undefined)} />);

    expect(screen.getByLabelText("Enable Discord alerts")).toBeChecked();
    expect(screen.getByLabelText("Needs login")).not.toBeChecked();
    expect(screen.getByDisplayValue("90")).toBeInTheDocument();
    expect(screen.getByDisplayValue("https://discord.com/api/webhooks/1/token")).toBeInTheDocument();
  });

  it("toggling an event saves the change", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    const settings = createDashboardSettings({ discordAlertOnAccountConnected: true });

    render(<DiscordAlertsSettings settings={settings} busy={false} onSave={onSave} />);

    await user.click(screen.getByLabelText("New account connected"));

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][0]).toMatchObject({ discordAlertOnAccountConnected: false });
  });

  it("saves a masked webhook URL and threshold together", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    const settings = createDashboardSettings({ discordWebhookUrl: null, discordAlertUsageThresholdPct: 95 });

    render(<DiscordAlertsSettings settings={settings} busy={false} onSave={onSave} />);

    await user.type(screen.getByLabelText("Discord webhook URL"), "https://discord.com/api/webhooks/9/tok");
    const threshold = screen.getByLabelText("Usage alert threshold percent");
    await user.clear(threshold);
    await user.type(threshold, "80");

    await user.click(screen.getByRole("button", { name: /Save webhook/i }));

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][0]).toMatchObject({
      discordWebhookUrl: "https://discord.com/api/webhooks/9/tok",
      discordAlertUsageThresholdPct: 80,
    });
  });

  it("rejects a non-http webhook URL", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    const settings = createDashboardSettings({ discordWebhookUrl: null });

    render(<DiscordAlertsSettings settings={settings} busy={false} onSave={onSave} />);

    await user.type(screen.getByLabelText("Discord webhook URL"), "ftp://bad/url");

    expect(screen.getByText(/Enter an http\(s\) URL/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save webhook/i })).toBeDisabled();
  });
});
