import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch
from telethon import types
from telethon.extensions import markdown
from aviku_ui import Button, decorate, units
from voice_player import Player
from test_guardian import bot


class StyleTests(unittest.IsolatedAsyncioTestCase):
    def test_quote(self):
        for text in [bot.action_line("🔇", "Kai", "muted", "Sam"),
                     bot.reaction_caption("kiss", "[Kai](tg://user?id=12)", "[Sam](tg://user?id=15)"),
                     bot.invite_card("💌", "Kiss Request", "Kai", "Sam", "kiss")]:
            plain, entities = decorate(*markdown.parse(text))
            quote = next(e for e in entities if isinstance(e, types.MessageEntityBlockquote))
            self.assertEqual(quote.offset, units(plain.split("\n")[0])+2)
            self.assertEqual(quote.offset + quote.length, units(plain))
            self.assertTrue(all(bytes(e) for e in entities))

    def test_buttons(self):
        self.assertTrue(Button.inline("Close", b"ui:close").text.startswith("🖤"))
        self.assertTrue(Button.inline("Pause", b"vc:pause").text.startswith("🩷"))
        self.assertEqual(Button.inline("Accept", b"perm:yes:1:2:kiss").data, b"perm:yes:1:2:kiss")

    async def test_moderation_guard(self):
        event = NS(sender_id=1, chat_id=-5, answer=AsyncMock())
        with patch.object(bot, "is_admin", AsyncMock(return_value=False)):
            await bot.restore_voice(event)
            await bot.cb_unban(event)
            self.assertEqual(event.answer.await_count, 2)

    async def test_music_card(self):
        p = Player()
        p.chat, p.calls = "-5", AsyncMock()
        p.tracks = [("Track", Mock()), ("Two", Mock()), ("Three", Mock())]
        p.details[p.tracks[0][1]] = (264, "YouTube", "Kai")
        p.started = 100
        with patch("voice_player.time.monotonic", return_value=132):
            text, keys = p.panel(-5)
            self.assertIn("0:32", keys[0][0].text)
            self.assertIn("4:24", text)
            self.assertIn("Requested by: Kai", text)
            self.assertEqual([len(r) for r in keys], [1, 3, 3, 1, 3])
            self.assertEqual(keys[3][0].data, b"vc:autoplay")
            self.assertEqual([k.data for k in keys[1]], [b"vc:back", b"vc:pause", b"vc:forward"])
            self.assertFalse(keys[2][-1].style.bg_danger)
            self.assertFalse(keys[1][1].style.bg_primary)
            await p.control(-5, "pause", None)
        with patch("voice_player.time.monotonic", return_value=162):
            self.assertIn("0:32", p.panel(-5)[1][0][0].text)
            await p.control(-5, "resume", None)
            self.assertIn("0:32", p.panel(-5)[1][0][0].text)
        await p.control(-5, "shuffle", None)
        self.assertEqual([x[0] for x in p.tracks], ["Track","Three","Two"])
        await p.control(-5, "loop", None)
        p.play = AsyncMock()
        await p.advance(-5, natural=True)
        self.assertEqual(p.tracks[0][0], "Track")
        await p.control(-5, "skip", None)
        self.assertEqual(p.tracks[0][0], "Three")
