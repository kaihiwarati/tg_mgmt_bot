"""Telegram-native cards and themed keyboards. All offsets are UTF-16 units."""
from telethon import Button as TelegramButton, types


def lettering(text):
    return "".join(chr(0x1D468 + ord(c) - 65) if "A" <= c <= "Z" else
                   chr(0x1D482 + ord(c) - 97) if "a" <= c <= "z" else c for c in text)


class Button:
    @staticmethod
    def inline(text, data=None, **kwargs):
        payload = data if data is not None else text
        code = payload.decode() if isinstance(payload, bytes) else payload
        danger = code.endswith((":close", ":end", ":stop")) or ":no:" in code
        kwargs.setdefault("style", "danger" if danger else "primary")
        return TelegramButton.inline(lettering(text), payload, **kwargs)

    @staticmethod
    def url(text, url, **kwargs):
        return TelegramButton.url(lettering(text), url, style="primary", **kwargs)


def units(text):
    return len(text.encode("utf-16-le")) // 2


def decorate(text, entities):
    if not text or not isinstance(text, str) or any(
            isinstance(e, types.MessageEntityBlockquote) for e in entities):
        return text, entities
    title, _, body = text.partition("\n")
    if not body.strip() or len(title) > 85 or not title.strip():
        return text, entities
    offset = units(title) + 1 + len(body) - len(body.lstrip("\n"))
    length = units(text.rstrip()) - offset
    if length <= 0 or any(e.offset < offset < e.offset + e.length for e in entities):
        return text, entities
    styles = [types.MessageEntityBlockquote(offset, length)]
    if not any(e.offset < offset and isinstance(e, (types.MessageEntityPre, types.MessageEntityCode))
               for e in entities):
        for kind in (types.MessageEntityBold, types.MessageEntityItalic):
            if not any(isinstance(e, kind) and e.offset < offset for e in entities):
                styles.append(kind(0, units(title)))
    return text, sorted(styles + list(entities), key=lambda e: (e.offset, -e.length))


def install(client):
    # Telethon 1.44 uses this hook for replies, caption uploads and message edits.
    parse = client._parse_message_text

    async def parse_card(message, parse_mode):
        if isinstance(message, str) and "\n" not in message and len(message) < 450:
            if message.startswith(("🔎  Searching", "🎧  Checking", "Playback failed", "Voice player offline",
                                   "No matching full", "SoundCloud timed", "Only group admins can control",
                                   "The queue is", "Queue full", "A music search", "Saved for the music group")):
                message = "🎧  " + lettering("Music") + "\n\n" + message
            elif message.startswith(("✅", "⚠️", "❌", "ℹ️", "💔", "⏳", "📌", "🛡")):
                message = "✦  " + lettering("Aviku") + "\n\n" + message
        text, entities = await parse(message, parse_mode)
        return decorate(text, entities)

    client._parse_message_text = parse_card
