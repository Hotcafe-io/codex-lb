from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

import aiohttp

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True, slots=True)
class DiscordEmbedField:
    name: str
    value: str
    inline: bool = True


@dataclass(frozen=True, slots=True)
class DiscordEmbed:
    title: str
    description: str | None = None
    color: int | None = None
    fields: list[DiscordEmbedField] = field(default_factory=list)

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {"title": self.title}
        if self.description is not None:
            payload["description"] = self.description
        if self.color is not None:
            payload["color"] = self.color
        if self.fields:
            payload["fields"] = [
                {"name": item.name, "value": item.value, "inline": item.inline} for item in self.fields
            ]
        return payload


class DiscordWebhookClient:
    """Best-effort Discord webhook sender.

    Delivery never raises into the caller: transport errors, timeouts, and non-2xx
    responses are logged and reported as a falsey result so the caller can decide not
    to persist any dedup state and retry later.
    """

    def __init__(self, *, timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS) -> None:
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def send_embed(self, webhook_url: str, embed: DiscordEmbed) -> bool:
        payload: dict[str, object] = {"embeds": [embed.to_payload()]}
        return await self._post(webhook_url, payload)

    async def _post(self, webhook_url: str, payload: dict[str, object]) -> bool:
        try:
            async with aiohttp.ClientSession(timeout=self._timeout, trust_env=True) as session:
                async with session.post(webhook_url, json=payload) as response:
                    if 200 <= response.status < 300:
                        return True
                    body = await _safe_text(response)
                    logger.warning(
                        "Discord webhook delivery failed status=%s body=%s",
                        response.status,
                        body[:500],
                    )
                    return False
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            logger.warning("Discord webhook delivery error: %s", exc)
            return False


async def _safe_text(response: aiohttp.ClientResponse) -> str:
    try:
        return await response.text()
    except (aiohttp.ClientError, asyncio.TimeoutError, UnicodeDecodeError):
        return ""
