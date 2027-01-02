import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from telethon import events
from test_guardian import bot
import media_guard as guard


class MediaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        guard._notice_at.clear()
        guard._last_scan.clear()
        guard._last_removal.clear()
        self.msg = NS(photo=True, video=False, gif=False, sticker=False,
                      file=NS(name="pic.jpg", mime_type="image/jpeg", size=400, duration=None),
                      download_media=AsyncMock(return_value=b"fixture"))
        self.event = NS(message=self.msg, chat_id=-5, is_group=True, respond=AsyncMock(),
                        delete=AsyncMock(), reply=AsyncMock())

    async def test_flagged_post_stops_other_handlers(self):
        with patch.object(bot, "nsfw_mode", return_value="on"), patch.object(guard, "scan", return_value=True):
            with self.assertRaises(events.StopPropagation):
                await bot.guard_media(self.event)
        self.event.delete.assert_awaited_once()
        self.event.respond.assert_awaited_once()

    async def test_off_private_and_text_skip_download(self):
        await guard.moderate(self.event, lambda _: "off")
        self.event.is_group = False
        await guard.moderate(self.event, lambda _: "strict")
        self.event.is_group = True
        self.msg.photo = self.msg.file = None
        await guard.moderate(self.event, lambda _: "strict")
        self.msg.download_media.assert_not_awaited()
        self.event.delete.assert_not_awaited()

    async def test_unscanned_policy(self):
        self.msg.file.size = guard.MAX_BYTES + 1
        self.assertFalse(await guard.moderate(self.event, lambda _: "on"))
        self.assertTrue(await guard.moderate(self.event, lambda _: "strict"))
        self.msg.download_media.assert_not_awaited()
        self.event.delete.assert_awaited_once()

    async def test_permission_failure_and_throttle(self):
        self.event.delete.side_effect = PermissionError()
        with patch.object(guard, "scan", return_value=True):
            for _ in range(2):
                await guard.moderate(self.event, lambda _: "on")
        self.event.respond.assert_awaited_once()
        self.assertIn("Delete Messages", self.event.respond.await_args.args[0])

    async def test_warmup_uses_blank_frame(self):
        with patch.object(guard, "detector") as model:
            await guard.warm_up()
            frame = model.return_value.detect.call_args.args[0]
            self.assertEqual(frame.shape, (320, 320, 3))
            self.assertFalse(frame.any())
        self.assertFalse(guard._worker.locked())

    async def test_timings_are_private_to_each_chat(self):
        with patch.object(guard, "inspect_media", AsyncMock(return_value=True)):
            await guard.moderate(self.event, lambda _: "on")
        self.assertIn("Last removal", guard.timing_status(-5))
        self.assertIn("Last scan", guard.timing_status(-5))
        self.assertNotIn("Last scan", guard.timing_status(-6))

    async def test_admin_controls(self):
        self.event.pattern_match = Mock()
        self.event.pattern_match.group.return_value = "strict"
        with patch.object(bot, "require_admin", AsyncMock(side_effect=[False, True])), \
                patch.object(bot, "set_setting") as save, patch.object(bot, "nsfw_mode", return_value="strict"), \
                patch.object(bot.client, "get_permissions", AsyncMock(return_value=NS(is_creator=True))):
            await bot.cmd_antinsfw(self.event)
            save.assert_not_called()
            await bot.cmd_antinsfw(self.event)
            save.assert_called_once_with(-5, "antinsfw", "strict")
            self.assertIn("STRICT", self.event.reply.await_args.args[0])

    def test_thresholds_and_safe_classes(self):
        frame = bytes(320 * 320 * 3)
        with patch.object(guard.subprocess, "run", return_value=NS(stdout=frame)), \
                patch.object(guard, "detector") as model:
            for label, score, strict, expected in [
                    ("FACE_FEMALE", .99, True, False), ("BELLY_EXPOSED", .99, True, False),
                    ("BUTTOCKS_EXPOSED", .60, False, False), ("BUTTOCKS_EXPOSED", .60, True, True),
                    ("MALE_GENITALIA_EXPOSED", .90, False, True)]:
                model.return_value.detect.return_value = [{"class": label, "score": score}]
                self.assertEqual(guard.scan(b"fixture", None, strict), expected)
