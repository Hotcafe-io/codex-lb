from __future__ import annotations

import pytest

from app.core.clients.discord import DiscordEmbed, DiscordEmbedField, DiscordWebhookClient

pytestmark = pytest.mark.unit


def test_embed_to_payload_includes_only_present_fields() -> None:
    embed = DiscordEmbed(title="Title")
    assert embed.to_payload() == {"title": "Title"}


def test_embed_to_payload_full() -> None:
    embed = DiscordEmbed(
        title="Title",
        description="Desc",
        color=0x123456,
        fields=[DiscordEmbedField("Account", "a@example.com", inline=False)],
    )
    assert embed.to_payload() == {
        "title": "Title",
        "description": "Desc",
        "color": 0x123456,
        "fields": [{"name": "Account", "value": "a@example.com", "inline": False}],
    }


async def test_send_embed_is_best_effort_on_connection_error() -> None:
    client = DiscordWebhookClient(timeout_seconds=0.5)
    # Port 1 refuses connections; delivery must fail gracefully (never raise).
    ok = await client.send_embed("http://127.0.0.1:1/webhook", DiscordEmbed(title="x"))
    assert ok is False
