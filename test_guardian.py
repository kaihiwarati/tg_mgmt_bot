import unittest
from unittest.mock import AsyncMock, patch, Mock
import tempfile
import os
import importlib.util
from pathlib import Path


def load_bot():
    spec = importlib.util.spec_from_file_location("guardian", Path(__file__).with_name("bot.py"))
    bot = importlib.util.module_from_spec(spec)
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
        "API_ID": "1", "API_HASH": "offline", "RAILWAY_VOLUME_MOUNT_PATH": tmp
    }), patch("dotenv.load_dotenv"), patch("telethon.TelegramClient") as client:
        client.return_value.on.return_value = lambda handler: handler
        os.chdir(tmp)
        try:
            spec.loader.exec_module(bot)
            bot.conn.close()
        finally:
            os.chdir(cwd)
    return bot


bot = load_bot()


class BotTests(unittest.IsolatedAsyncioTestCase):
    def test_menu(self):
        _, rows = bot.find_commands("")
        self.assertEqual(rows, bot.directory(0)[1])
        topics = [b.data for page in (0, 1) for row in bot.directory(page)[1]
                  for b in row if b.data.startswith(b"help:")]
        self.assertCountEqual(topics, [f"help:{p}".encode() for p in bot.HELP_PAGES])
        for page in bot.HELP_PAGES:
            self.assertLess(len(bot.help_page_text(page).encode("utf-16-le")), 2048)
            self.assertTrue(bot.help_page_buttons(page))
        self.assertTrue(bot.find_commands("/MUTE")[0].splitlines()[2].startswith("/mute "))
        self.assertIn("No matches", bot.find_commands("zzzzzz")[0])

    def test_surge(self):
        self.assertFalse(bot.join_surge(1, [1, 1, 2, 3, 4], 0))
        self.assertFalse(bot.join_surge(2, [5], 1))
        self.assertFalse(bot.join_surge(1, [5], 60))
        self.assertTrue(bot.join_surge(1, [1, 2, 3, 4], 61))
        self.assertFalse(bot.join_surge(1, range(1, 6), 360))
        self.assertTrue(bot.join_surge(1, range(1, 6), 361))

    async def test_dashboard(self):
        event = Mock(is_group=True, chat_id=42, reply=AsyncMock())
        with patch.object(bot, "require_admin", AsyncMock(return_value=False)):
            await bot.cmd_dashboard(event)
            event.reply.assert_not_awaited()
        with patch.object(bot, "require_admin", AsyncMock(return_value=True)), patch.object(
            bot, "get_setting", lambda chat, key, default=None: default
        ):
            await bot.cmd_dashboard(event)
            self.assertIn("Warning limit · 3", event.reply.call_args.args[0])

    async def test_alert_without_greetings(self):
        event = Mock(is_group=True, chat_id=7, user_joined=False, user_added=True,
                     user_ids=[1, 2, 3, 4, 5], reply=AsyncMock())
        with patch.object(bot, "get_setting", side_effect=[1, "off"]):
            await bot.on_chat_action(event)
            event.reply.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
