"""Offline regression checks for the Telegram command handlers."""
import re
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from test_guardian import bot


class CommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        self.enterContext(patch.multiple(bot, conn=db, cur=db.cursor(),
                                         is_admin=AsyncMock(return_value=True)))
        bot.init_db()

    def event(self, *args):
        match = Mock()
        match.group.side_effect = lambda n: args[n - 1]
        return SimpleNamespace(chat_id=-100, sender_id=4, message_id=10,
                               pattern_match=match, is_reply=False,
                               message=SimpleNamespace(entities=[], message="hello"),
                               is_group=True, reply=AsyncMock(), edit=AsyncMock(),
                               answer=AsyncMock(), get_sender=AsyncMock(
                                   return_value=SimpleNamespace(first_name="Test", id=4)))

    async def test_live_locks_and_permission_preservation(self):
        rights = bot.ChatBannedRights(until_date=0, send_polls=True, invite_users=True)
        api = AsyncMock()
        api.get_entity.return_value = SimpleNamespace(default_banned_rights=rights)
        with patch.object(bot, "client", api), patch.object(bot, "require_admin", AsyncMock(return_value=True)):
            e = self.event()
            await bot.cmd_locks(e)
            self.assertIn("polls", e.reply.await_args.args[0])
            api.assert_not_awaited()
            await bot.cmd_lock(self.event("gifs"))
            updated = api.await_args.args[0].banned_rights
            self.assertTrue(updated.send_polls and updated.send_gifs and updated.invite_users)
            api.side_effect = PermissionError()
            await bot.cmd_lock(self.event("links"))
            await bot.cmd_unlockall(self.event())
            self.assertEqual([r[0] for r in bot.cur.execute("SELECT lock_type FROM locks")], ["gifs"])

    async def test_aviku_profile(self):
        e = self.event()
        e.message.message = "/profile"
        e.get_sender.return_value.first_name = "<Kai> & Co"
        await bot.cmd_profile(e)
        text = e.reply.call_args.args[0]
        self.assertIn("&lt;Kai&gt; &amp; Co", text)
        self.assertIn("Unranked", text)
        self.assertIn("0 / 50", text)
        self.assertIn(b"pf:4:4:edit", [b.data for row in e.reply.call_args.kwargs["buttons"] for b in row])
        e.data = b"pf:4:4:bonds"
        await bot.profile_button(e)
        self.assertIn("No bonds", e.edit.call_args.args[0])
        e.data = b"pf:4:4:today"
        await bot.profile_button(e)
        self.assertIn("No active pick", e.edit.call_args.args[0])
        e.data = b"pf:4:4:close"
        e.delete = AsyncMock()
        e.sender_id = 8
        await bot.profile_button(e)
        e.delete.assert_not_called()
        e.sender_id = 4
        await bot.profile_button(e)
        e.delete.assert_awaited_once()

    def test_profile_daily_rollover(self):
        bot.cur.execute("INSERT INTO streaks(chat_id,user_id,current,longest,today_count,last_counted,last_streak_day,name) "
                        "VALUES(-100,4,7,10,68,?,?, 'Test')", (bot._yesterday_str(), bot._yesterday_str()))
        text, _ = bot.profile_panel(-100, 4, "Test", 4)
        self.assertIn("0 / 50", text)
        self.assertIn("7d", text)
        self.assertIn("#1", text)
        bot.cur.execute("UPDATE streaks SET last_counted=?,last_streak_day='2000-01-01'", (bot._today_str(),))
        text, _ = bot.profile_panel(-100, 4, "Test", 4)
        self.assertIn("100%", text)
        self.assertIn("Unranked", text)

    async def test_profile_invalid_target_and_privacy(self):
        e = self.event()
        e.message.message = "/profile not-a-user"
        await bot.cmd_profile(e)
        self.assertIn("find that member", e.reply.call_args.args[0])
        text, keys = bot.profile_panel(4, 7, "Other", 4)
        self.assertNotIn("across groups", text)
        self.assertFalse(any(b.data.endswith(b":edit") for row in keys for b in row))
        self.assertIn("across groups", bot.profile_panel(4, 4, "Test", 4)[0])

    async def test_profile_photo_fallback(self):
        e = self.event()
        with patch.object(bot, "get_profile", return_value={"photo_ref":"msg:-100:1","custom_name":"Sam"}), \
             patch.object(bot, "client", AsyncMock()) as client:
            client.get_messages.side_effect = OSError()
            await bot.send_profile(e, 7, "Sam")
            e.reply.assert_awaited_once()
            client.get_messages.side_effect = None
            client.get_messages.return_value = SimpleNamespace(media="photo")
            await bot.send_profile(e, 7, "Sam")
            self.assertIn("Sam", client.send_file.call_args.kwargs["caption"])
            self.assertTrue(client.send_file.call_args.kwargs["buttons"])

    async def test_upgrade_and_filter_lifecycle(self):
        bot.conn.executescript("""
            DROP TABLE filters;
            CREATE TABLE filters(chat_id INTEGER,key TEXT,value TEXT,PRIMARY KEY(chat_id,key));
            INSERT INTO filters VALUES(-100,'old','kept');
            DROP TABLE wyr_votes;
            CREATE TABLE wyr_votes(msg_id INTEGER,chat_id INTEGER,user_id INTEGER,
                                   choice TEXT,PRIMARY KEY(msg_id,user_id));
            INSERT INTO wyr_votes VALUES(10,-100,4,'A');
        """)
        bot.init_db()
        bot.init_db()
        self.assertEqual(bot.cur.execute("SELECT text FROM filters WHERE keyword='old'").fetchone()[0], "kept")
        self.assertEqual(bot.cur.execute("SELECT choice FROM wyr_votes").fetchone()[0], "A")
        await bot.cmd_filter(self.event("Hello", "Welcome"))
        e = self.event()
        await bot.cmd_filters(e)
        self.assertIn("hello", e.reply.call_args.args[0])
        await bot.message_handler(e)
        e.reply.assert_awaited_with("Welcome")
        await bot.cmd_stop_filter(self.event("hello"))
        self.assertEqual(bot.cur.execute("SELECT count(*) FROM filters").fetchone()[0], 1)

    async def test_chat_scoped_votes(self):
        for chat, choice in [(-100, b"A"), (-200, b"B"), (-100, b"B")]:
            e = self.event(choice)
            e.chat_id = chat
            bot.set_setting(chat, "wyr_opts_10", "first|second")
            await bot.cb_wyr(e)
            self.assertIn("Voted: 1", e.edit.call_args.args[0])
        self.assertEqual(bot.cur.execute("SELECT count(*) FROM wyr_votes").fetchone()[0], 2)
        expired = self.event(b"A")
        expired.message_id = 99
        await bot.cb_wyr(expired)
        self.assertEqual(bot.cur.execute("SELECT count(*) FROM wyr_votes").fetchone()[0], 2)

    async def test_tmute_target_and_bounds(self):
        client = AsyncMock()
        client.get_entity.return_value = SimpleNamespace(id=42, first_name="Other")
        with patch.object(bot, "client", client), patch.object(bot, "apply_mute", AsyncMock()) as mute, \
                patch.object(bot, "log_action", AsyncMock()):
            client.iter_participants = Mock(return_value=AsyncMock())
            for duration in ("1s", "366d", "10m"):
                e = self.event(duration, "@other")
                e.message.message = f"/tmute {duration} @other"
                await bot.cmd_tmute(e)
            mute.assert_awaited_once()
            self.assertEqual(mute.call_args.args, (-100, 42))

    async def test_group_stats_isolation(self):
        bot.increment_messages(-100, 1)
        bot.increment_messages(-200, 2)
        bot.increment_messages(-200, 3)
        bot.increment_messages(10, 2)
        self.assertEqual([tuple(r) for r in bot.tracked_groups()], [(-200, 2), (-100, 1)])
        for sub in ("", "groups", "users", "active"):
            e = self.event(sub)
            await bot.cmd_stats(e)
            response = e.reply.call_args.args[0]
            self.assertIn("Group stats", response)
            self.assertNotIn("-200", response)
        bot.is_admin.return_value = False
        await bot.cmd_stats(e)
        self.assertIn("Permission denied", e.reply.call_args.args[0])

    async def test_private_stats_require_configured_owner(self):
        e = self.event("groups")
        e.is_group = False
        e.is_private = True
        with patch.object(bot, "SUPERADMINS", set()):
            await bot.cmd_stats(e)
            self.assertIn("Permission denied", e.reply.call_args.args[0])
        with patch.object(bot, "SUPERADMINS", {4}), patch.object(bot, "client", AsyncMock()) as client:
            client.get_me.return_value = SimpleNamespace(username="example")
            bot.increment_messages(-100, 4)
            await bot.cmd_stats(e)
            self.assertIn("-100", e.reply.call_args.args[0])
            e.pattern_match.group.return_value = ""
            e.pattern_match.group.side_effect = None
            await bot.cmd_stats(e)
            self.assertIn("TRACKED GROUPS", e.reply.call_args.args[0])
            client.iter_dialogs.assert_not_called()

    def button_event(self, data):
        e = self.event(data.encode())
        e.get_sender.return_value = SimpleNamespace(first_name="Kai")
        return e

    async def test_private_cards(self):
        for action in ("profile", "streak"):
            e = self.button_event(action)
            await bot.cb_menu(e)
            e.edit.assert_not_called()
            self.assertTrue(e.answer.call_args.kwargs["alert"])
            self.assertIn("0/50", e.answer.call_args.args[0])

    async def test_button_permissions(self):
        for action in ("admin", "activity", "set:warn:5"):
            bot.is_admin.return_value = False
            e = self.button_event(action)
            await bot.cb_menu(e)
            e.edit.assert_not_called()
            self.assertIn("Only group admins", e.answer.call_args.args[0])
        self.assertEqual(bot.warn_limit(-100), 3)
        bot.is_admin.return_value = True
        for action in ("set:warn:0", "set:warn:99", "set:fake:1"):
            e = self.button_event(action)
            await bot.cb_menu(e)
            e.edit.assert_not_called()
        e = self.button_event("set:warn:5")
        e.is_group = False
        await bot.cb_menu(e)
        self.assertEqual(bot.warn_limit(-100), 3)

    async def test_live_menu_options(self):
        for action in ["games", "truth", "dare", "board", "admin", "activity", *bot.OPTIONS]:
            e = self.button_event(action)
            await bot.cb_menu(e)
            e.edit.assert_awaited_once()
            for row in e.edit.call_args.kwargs["buttons"]:
                for button in row:
                    self.assertLessEqual(len(button.data), 64)
        for action, (key, _, _, choices) in bot.OPTIONS.items():
            for value in choices:
                e = self.button_event(f"set:{action}:{value}")
                await bot.cb_menu(e)
                self.assertIn("Group settings", e.edit.call_args.args[0])
                self.assertIsNone(bot.get_setting(-200, key))
                stored = bot.get_setting(-100, key)
                if action in ("raid", "flood") and value == "off":
                    self.assertIsNone(stored)
                else:
                    self.assertEqual(stored, "1" if action == "raid" else value)
        e = self.button_event("poll")
        e.reply.return_value = SimpleNamespace(id=111)
        await bot.cb_menu(e)
        self.assertIn("|", bot.get_setting(-100, "wyr_opts_111"))

    async def test_home_and_navigation(self):
        self.assertIn("startgroup=true", bot.start_buttons(True)[0][0].url)
        self.assertEqual(bot.start_buttons(False)[0][0].data, b"ui:admin")
        self.assertIn("Group pulse", bot.start_hero("Kai", -100))
        self.assertIn("Bot status", bot.start_hero("Kai", 33))
        for action in ("dir:0", "dir:1", "close", "day", "all", "setup", "about"):
            e = self.button_event(action)
            await bot.cb_menu(e)
            e.edit.assert_awaited_once()
        e = self.button_event("mine")
        await bot.cb_menu(e)
        e.edit.assert_not_called()
        e.chat_id = 4
        await bot.cb_menu(e)
        e.edit.assert_awaited_once()

    async def test_exclude_bot_replies(self):
        with patch.object(bot, "BOT_ID", 44):
            bot.increment_messages(-100, 44)
            bot.cur.execute("INSERT INTO streaks(chat_id,user_id,name,today_count,last_counted) VALUES (?,?,?,1,?)",
                            (-100, 44, "Aviku", bot._today_str()))
            for mode in ("day", "all"):
                self.assertNotIn("Aviku", bot.ranking_view(-100, mode)[0])
            self.assertIn("0 active", bot.start_hero("Kai", -100))
            e = self.event()
            e.get_sender.return_value.bot = True
            await bot.message_handler(e)
            self.assertEqual(bot.get_total_messages(-100, e.sender_id), 0)

    def test_rankings_do_not_mix_chats(self):
        for chat, uid, name in [(-100, 4, "Blue"), (-200, 5, "Red")]:
            bot.increment_messages(chat, uid)
            bot.cur.execute("INSERT INTO streaks(chat_id,user_id,name,today_count,last_counted) VALUES (?,?,?,1,?)",
                            (chat, uid, name, bot._today_str()))
        for mode in ("day", "all"):
            text, rows = bot.ranking_view(-100, mode)
            self.assertIn("Blue", text)
            self.assertNotIn("Red", text)
            self.assertEqual(len(rows[0]), 3)
        self.assertIn("Messages · 1", bot.my_stats(4))

    def test_all_help_topics_fit(self):
        commands = set()
        for page, (_, lines) in bot.HELP_PAGES.items():
            commands.update(re.findall(r'(?<!\w)/([a-z_]+)', " ".join(lines)))
            self.assertLess(len(bot.help_page_text(page).encode("utf-16-le")), 2048)
        self.assertGreaterEqual(len(commands), 101)


if __name__ == "__main__":
    unittest.main()

