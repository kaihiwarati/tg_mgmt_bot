import asyncio
import io
import shutil
import unittest
import wave
from unittest.mock import AsyncMock, Mock
from types import SimpleNamespace as NS
from voice_player import Player, PlayerNotice, register
from telethon import events


class MusicTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import os
        from unittest.mock import patch
        env = patch.dict(os.environ, YOUTUBE_COOKIES="")
        env.start()
        self.addCleanup(env.stop)
        self.p = Player()
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p.library = Path(tmp.name)
        self.p.chat = "-5"
        self.p.calls = AsyncMock()

    async def test_transport(self):
        p = self.p
        p.tracks = [("one", Mock()), ("two", Mock())]
        await p.control(-5, "pause", None)
        self.assertTrue(p.paused)
        await p.control(-5, "resume", None)
        self.assertFalse(p.paused)
        p.play = AsyncMock()
        await p.control(-5, "skip", None)
        self.assertEqual(p.tracks[0][0], "two")
        p.play.assert_awaited_once()
        await p.control(-5, "end", None)
        self.assertFalse(p.tracks)
        p.calls.leave_call.assert_awaited_once_with(-5)

    async def test_guards(self):
        with self.assertRaises(PlayerNotice):
            await self.p.prepare(None)
        with self.assertRaises(PlayerNotice):
            await self.p.prepare(NS(audio=True, file=NS(size=21000000)))
        self.assertIn("offline", self.p.panel(-6)[0])
        self.p.tracks = [("x", None)] * 8
        with self.assertRaises(PlayerNotice):
            await self.p.control(-5, "play", None)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires ffmpeg")
    async def test_audio(self):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "NONE"))
            wav.writeframes(bytes(96000))
        msg = NS(audio=True, file=NS(size=len(buf.getvalue()), duration=1, title="track"),
                 download_media=AsyncMock(return_value=buf.getvalue()))
        event = NS(get_reply_message=AsyncMock(return_value=msg))
        await self.p.control(-5, "play", event)
        path = self.p.tracks[0][1]
        self.assertEqual(path.stat().st_size, 96000)
        from ntgcalls import MediaSource
        stream = self.p.calls.play.call_args.args[1].microphone
        self.assertEqual(stream.media_source, MediaSource.FILE)
        self.assertEqual((stream.parameters.bitrate, stream.parameters.channels), (48000, 1))
        _, archive = await self.p.prepare(msg, archive=True)
        self.assertEqual(archive.read_bytes()[:4], b"OggS")
        from voice_player import duration
        self.assertEqual(duration(path), 1)
        self.p.calls.play.assert_awaited_once()
        self.assertFalse(self.p.calls.play.call_args.kwargs["config"].auto_start)
        await self.p.advance(-5)
        self.assertFalse(path.exists())

    async def test_song_search_and_queue(self):
        from unittest.mock import patch
        e = NS(raw_text="/play Artist Song", reply=AsyncMock())
        p = self.p
        p.encode = AsyncMock(side_effect=[("First", Mock()), ("Second", Mock())])
        p.play = AsyncMock()
        with patch("voice_player.youtube", AsyncMock(return_value=(b"audio", "Title"))) as search:
            await p.control(-5, "play", e)
            search.assert_awaited_once_with("Artist Song")
            e.raw_text = "!play Another song"
            await p.control(-5, "play", e)
        p.play.assert_awaited_once_with(-5)
        self.assertEqual([t[0] for t in p.tracks], ["First", "Second"])

    async def test_cancel_search(self):
        from unittest.mock import patch
        async def slow(query):
            await self.p.control(-5, "end", None)
            return b"audio", "Cancelled"
        with patch("voice_player.youtube", slow):
            with self.assertRaisesRegex(PlayerNotice, "cancelled"):
                await self.p.control(-5, "play", NS(raw_text="/play test", reply=AsyncMock()))
        self.assertFalse(self.p.tracks)
        self.assertFalse(self.p.searching)

    async def test_reject_urls(self):
        from voice_player import youtube
        with self.assertRaises(PlayerNotice):
            await youtube("https://example.org/")

    async def test_search_skips_unavailable_match(self):
        from unittest.mock import patch
        from pathlib import Path
        from voice_player import youtube
        async def run(*args, **kwargs):
            self.assertEqual(args[-1], "ytsearch3:shape of you")
            Path(args[args.index("-o")+1]).write_bytes(b"audio")
            return NS(returncode=101, communicate=AsyncMock(return_value=(b"Ed Sheeran", b"unavailable")))
        with patch("asyncio.create_subprocess_exec", run):
            self.assertEqual(await youtube("shape of you"), (b"audio", "Ed Sheeran"))

    async def test_youtube_errors_do_not_leak_details(self):
        from voice_player import youtube_error
        reason = youtube_error(b"Sign in to confirm you are not a bot. private-data")
        self.assertIn("sign-in", reason)
        self.assertNotIn("private-data", reason)

    async def test_saved_track(self):
        import tempfile
        from unittest.mock import patch
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch("voice_player.youtube", AsyncMock()) as search:
            p = self.p
            p.library = Path(tmp) / "music"
            audio = Path(tmp) / "sample.ogg"
            audio.write_bytes(b"sound")
            p.prepare = AsyncMock(return_value=("Title", audio))
            await p.save(None, "Some Title")
            p.encode = AsyncMock(return_value=("Saved", Mock()))
            p.play = AsyncMock()
            await p.control(-5, "play", NS(raw_text="/play saved: some  title"))
            search.assert_not_called()
            p.encode.assert_awaited_once_with(b"sound", "Saved · Some Title")
            self.assertEqual(p.saved_path("../escape").parent, p.library)

    async def test_youtube_only_retries_after_failure(self):
        from unittest.mock import patch
        e = NS(raw_text="/play Artist Song", reply=AsyncMock())
        with patch("voice_player.run_search", AsyncMock(return_value=(b"", b"Sign in to confirm"))) as search:
            for _ in range(2):
                with self.assertRaisesRegex(PlayerNotice, "sign-in"):
                    await self.p.control(-5, "play", e)
            self.assertEqual(search.await_count, 2)
            for call in search.await_args_list:
                self.assertIn("ytsearch3:Artist Song", call.args)
            self.assertFalse(self.p.searching)

    async def test_title_search_bypasses_library(self):
        from unittest.mock import patch
        e = NS(raw_text="/play Artist Song", reply=AsyncMock())
        with patch.object(self.p, "saved_path") as saved, patch("voice_player.youtube",
                AsyncMock(side_effect=PlayerNotice("YouTube timed out."))) as search:
            with self.assertRaisesRegex(PlayerNotice, "timed out"):
                await self.p.control(-5, "play", e)
            saved.assert_not_called()
            search.assert_awaited_once_with("Artist Song")

    async def test_repeat_uses_private_cache_after_restart(self):
        from unittest.mock import patch
        event = NS(raw_text="/play Artist Song", reply=AsyncMock())
        with patch("voice_player.youtube", AsyncMock(return_value=(b"audio", "Title"))) as yt:
            for p in (self.p, Player()):
                p.library = self.p.library
                p.play = AsyncMock()
                path = Mock()
                p.encode = AsyncMock(return_value=("Title", path))
                await p.control(-5, "play", event)
                event.raw_text = "/play ARTIST   song"
            yt.assert_awaited_once()
            self.assertEqual(p.details[path][1], "YouTube · cached")

    async def test_cache_limits(self):
        from unittest.mock import patch
        cache = self.p.youtube_cache
        for n in range(6):
            cache(str(n), (b"data", "Song"))
        self.assertIsNone(cache("0"))
        self.assertEqual(cache("5"), (b"data", "Song"))
        with patch("voice_player.time.time", return_value=9999999999):
            self.assertIsNone(cache("5"))

    async def test_failed_decode_is_not_cached(self):
        from unittest.mock import patch
        event = NS(raw_text="/play Test", reply=AsyncMock())
        self.p.encode = AsyncMock(side_effect=PlayerNotice("invalid"))
        with patch("voice_player.youtube", AsyncMock(return_value=(b"bad", "Title"))):
            with self.assertRaises(PlayerNotice):
                await self.p.control(-5, "play", event)
        self.assertIsNone(self.p.youtube_cache("Test"))

    async def test_youtube_session_is_scoped_and_removed(self):
        import os
        from pathlib import Path
        from unittest.mock import patch
        from voice_player import youtube
        export = ("# Netscape HTTP Cookie File\n"
                  ".example.com\tTRUE\t/\tTRUE\t0\tOTHER\tunrelated\n"
                  "#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t0\tTEST\tfake-value\n")
        jars = []
        async def launch(*args, **kwargs):
            jar = Path(args[args.index("--cookies")+1])
            jars.append(jar)
            self.assertIn("fake-value", jar.read_text())
            self.assertNotIn("unrelated", jar.read_text())
            self.assertNotIn("YOUTUBE_COOKIES", kwargs["env"])
            self.assertNotIn("fake-value", repr(args))
            return NS(returncode=1, communicate=AsyncMock(return_value=(b"", b"sign in fake-value")))
        with patch.dict(os.environ, YOUTUBE_COOKIES=export), patch("asyncio.create_subprocess_exec", launch):
            with self.assertRaisesRegex(PlayerNotice, "rejected the configured session") as error:
                await youtube("Artist Song")
            self.assertNotIn("fake-value", str(error.exception))
            self.assertFalse(jars[0].exists())

    async def test_invalid_youtube_session_never_sent(self):
        import os
        from unittest.mock import patch
        from voice_player import youtube
        for raw in ("bad", ".youtube.com.example.com\tTRUE\t/\tTRUE\t0\tTEST\tfake",
                    ".youtube.com\tTRUE\t/\tTRUE\t1\tTEST\tfake"):
            with patch.dict(os.environ, YOUTUBE_COOKIES=raw), patch("voice_player.run_search") as search:
                with self.assertRaisesRegex(PlayerNotice, "invalid or expired"):
                    await youtube("Artist Song")
                search.assert_not_called()
