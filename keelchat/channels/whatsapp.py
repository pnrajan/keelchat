from __future__ import annotations

from typing import Any

from keelchat.channels.base import Channel, items_as_text, split_text
from keelchat.runtime.context import ChannelMessage, InboundMessage, OutboundMessage
from keelchat.runtime.items import Listing


class WhatsApp(Channel):
    name = "whatsapp"
    LIMIT = 4096
    LIST_MAX = 10

    def normalize(self, payload: dict[str, Any]) -> InboundMessage:
        body = payload.get("text", {})
        text = body.get("body", "") if isinstance(body, dict) else str(body)
        return InboundMessage(text=text, channel="whatsapp", user_id=str(payload["from"]), channel_message_id=payload.get("id"))

    def payload_from_text(self, text: str, user_id: str, message_id: str | None) -> dict[str, Any]:
        return {"from": user_id, "id": message_id, "text": {"body": text}}

    def render(self, message: OutboundMessage) -> list[ChannelMessage]:
        shown = items_as_text([it for it in message.items if not (isinstance(it, Listing) and it.select != "none")])
        out = [ChannelMessage(c, {"type": "text"}) for c in split_text(message.text + (f"\n{shown}" if shown else ""), self.LIMIT)]
        rows = [
            {"id": e.key or str(i), "title": e.label[:24], "description": e.detail[:72]}
            for it in message.items
            if isinstance(it, Listing) and it.select != "none"
            for i, e in enumerate(it.entries, 1)
        ][: self.LIST_MAX]
        if rows:
            out.append(ChannelMessage("Choose one", {"type": "interactive", "interactive": {"type": "list", "action": {"sections": [{"rows": rows}]}}}))
        return out
