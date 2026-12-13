"""Offline checks for arcade rounds, reaction consent and command routing."""
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from test_guardian import bot


class PlayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        self.enterContext(patch.multiple(bot, conn=db, cur=db.cursor(), rounds={}, pending_perms={},
                                         ASSETS_DIR=Path(__file__).parent / "assets"))
        bot.init_db()

    def event(self, *args):
        match = Mock()
        match.group.side_effect = lambda n: args[n-1]
        return NS(chat_id=-100, message_id=7, sender_id=22, pattern_match=match,
                  edit=AsyncMock(), answer=AsyncMock(), delete=AsyncMock(),
                  reply=AsyncMock(return_value=NS(id=7)),
                  get_sender=AsyncMock(return_value=NS(first_name="Sky")))

    def test_routing(self):
        cmd = bot.command(pattern=r"^/help(?:@\w+)?(?:\s+(.+))?$")
        for prefix in "/.!":
            self.assertEqual(cmd.pattern(prefix+"HELP mute").group(1), "mute")
        self.assertFalse(cmd.func(NS(raw_text="/help@another_bot")))
        self.assertTrue(cmd.func(NS(raw_text="/help@Avikuxbot")))

    async def test_award_once(self):
        for mode in bot.GAME_NAMES:
            await bot.start_round(self.event(), mode)
            _, token, _, _, _, answer = bot.rounds[(-100, 7)]
            pick = (answer+1)%3 if mode == "rps" else answer
            event = self.event(token.encode(), str(pick).encode())
            await bot.play_round(event)
            await bot.play_round(event)
            event.edit.assert_awaited_once()
        self.assertIn("3 pts / 3 rounds", bot.score_view(-100))
        self.assertNotIn("Sky", bot.score_view(-200))

    async def test_timeout_and_wrong_token(self):
        bot.rounds[-100,7] = (0, "token", "math", "1+2", ["3"], 0)
        await bot.play_round(self.event(b"other", b"0"))
        self.assertIn((-100,7), bot.rounds)
        e = self.event(b"token", b"0")
        await bot.play_round(e)
        self.assertIn("expired", e.edit.call_args.args[0])
        self.assertNotIn("Sky", bot.score_view(-100))

    async def test_captions_and_consent(self):
        for action in bot.MOTION:
            self.assertIn("/"+action, bot.reaction_caption(action))
            for line in bot.MOTION[action][2]:
                self.assertIn("{a}", line)
                self.assertIn("{b}", line)
            with patch.object(bot, "pick_media", AsyncMock(return_value=None)):
                event = AsyncMock()
                await bot.preview(event, action)
                self.assertIn("/"+action, event.reply.call_args.args[0])
        record = dict(requester_id=11, target_id=22, action="hug", requester_name="Jay", target_name="Sky")
        bot.pending_perms[-100,7] = record
        bot.pending_perms[-200,7] = record.copy()
        with patch.object(bot, "client", AsyncMock()) as client, patch.object(bot, "pick_media", AsyncMock(return_value="legacy.mp4")):
            e = self.event(b"yes", b"11", b"22", b"hug")
            e.sender_id = 999
            await bot.cb_permission(e)
            client.send_file.assert_not_called()
            await bot.cb_permission(self.event(b"no", b"11", b"22", b"hug"))
            client.send_file.assert_not_called()
            e.chat_id, e.sender_id = -200, 22
            await bot.cb_permission(e)
            await bot.cb_permission(e)
            client.send_file.assert_awaited_once()
            self.assertEqual(client.send_file.call_args.args[0], -200)


    async def test_styled_captions(self):
        from telethon import types
        from telethon.errors import RPCError
        with patch.dict(bot.REACTION_BADGES, {"hug": ("💎", 123)}):
            caption = bot.reaction_caption("hug", bot.mention(11, "Kai"), bot.mention(22, "Sky"))
            text, entities = bot.styled_parse(caption)
            badge = entities[0]
            self.assertEqual(text.encode("utf-16-le")[badge.offset*2:(badge.offset+badge.length)*2].decode("utf-16-le"), "💎")
            self.assertEqual(sum(isinstance(e, types.MessageEntityBold) for e in entities), 2)
            self.assertEqual(sum(isinstance(e, types.MessageEntityTextUrl) for e in entities), 2)
            send = AsyncMock(side_effect=[RPCError(None, "PREMIUM_REQUIRED"), True])
            await bot.styled_send(send, caption)
            self.assertEqual(send.await_count, 2)
            self.assertNotIn("parse_mode", send.call_args.kwargs)

    async def test_permission_card_lifecycle(self):
        event = self.event()
        event.get_sender.return_value = NS(id=11, first_name="Jay")
        with patch.object(bot, "resolve_target", AsyncMock(return_value=(22, "Sky"))), \
             patch.object(bot.asyncio, "create_task", side_effect=lambda coro: coro.close()):
            await bot.request_consent(event, "hug")
        call = event.reply.call_args
        plain, entities = bot.styled_parse(call.args[0])
        self.assertIn("Jay  →  Sky", plain)
        self.assertIn("60s", plain)
        self.assertEqual(call.kwargs["buttons"][0][0].data, b"perm:yes:11:22:hug")
        with patch.object(bot.asyncio, "sleep", AsyncMock()), patch.object(bot, "client", AsyncMock()) as client:
            await bot._expire_permission(7, -100)
            self.assertNotIn((-100, 7), bot.pending_perms)
            self.assertIn("Time ran out", client.edit_message.call_args.args[2])
            self.assertIsNone(client.edit_message.call_args.kwargs["buttons"])

    async def test_family_card_decline(self):
        bot.pending_family[-100,7] = dict(kind="friend", requester_name="Jay", target_name="Sky",
                                           requester_id=11, target_id=22)
        e = self.event(b"friend", b"no", b"11", b"22")
        await bot.cb_family(e)
        self.assertIn("declined", e.edit.call_args.args[0])
        self.assertIsNone(e.edit.call_args.kwargs["buttons"])
