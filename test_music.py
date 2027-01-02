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
    def test_playlist_link_validation(self):
        from voice_player import playlist_url
        self.assertEqual(playlist_url("https://music.youtube.com/watch?v=abc&list=PL1234567890&si=secret"),
                         "https://www.youtube.com/playlist?list=PL1234567890")
        for link in ["http://youtube.com/playlist?list=PL1234567890",
                     "https://youtube.com.example.com/?list=PL1234567890",
                     "https://youtube.com/?list=../../bad", "https://open.spotify.com/playlist/abc"]:
            with self.assertRaises(PlayerNotice):
                playlist_url(link)

    def test_spotify_exports(self):
        from voice_player import spotify_tracks
        csv = b'\xef\xbb\xbfTrack Name,Artist Name(s)\n"Song, one","Artist;Guest"\nTwo,Next\n'
        self.assertEqual(spotify_tracks(csv, "songs.csv"), [("Artist - Song, one", ""), ("Next - Two", "")])
        data = b'{"playlists":[{"name":"A","items":[]},{"name":"B","items":[{"episode":{}},{"track":{"trackName":"Baby","artistName":"Justin Bieber"}}]}]}'
        with self.assertRaises(PlayerNotice):
            spotify_tracks(data, "Playlist1.json")
        self.assertEqual(spotify_tracks(data, "Playlist1.json", "b"), [("Justin Bieber - Baby", "")])
        with self.assertRaises(PlayerNotice):
            spotify_tracks(b'{', "bad.json")

    async def test_playlist_exact_ids_and_radio(self):
        from unittest.mock import patch
        p = self.p
        p.encode = AsyncMock(side_effect=[("First", Mock()), ("Second", Mock())])
        p.play = AsyncMock()
        p.continue_radio = AsyncMock()
        raw = (b'{"title":"First","id":"abcdefghijk"}\n{"title":"Private video","id":"zzzzzzzzzzz"}\n'
               b'{"title":"Too long","id":"xxxxxxxxxxx","duration":901}\n{"title":"Second","id":"12345678901"}')
        with patch.dict("os.environ", ZEFRON_API_KEY=""), patch("voice_player.run_search",
                AsyncMock(return_value=(raw, b""))) as search, patch("voice_player.youtube",
                AsyncMock(return_value=(b"data", "Song"))) as yt:
            await p.control(-5, "play", NS(raw_text="/play https://youtube.com/playlist?list=PL1234567890"))
            await p.loading
            self.assertIn("--yes-playlist", search.await_args.args)
            yt.assert_awaited_once_with("First", "abcdefghijk")
            self.assertEqual(p.tracks[1][0], "Second")
            await p.advance(-5, natural=True)
            await p.loading
            yt.assert_awaited_with("Second", "12345678901")
            p.continue_radio.assert_not_awaited()
            await p.advance(-5, natural=True)
            await p.pending_auto
            p.continue_radio.assert_awaited_once_with(-5, "Second")

    async def test_spotify_reply_limit_and_order(self):
        p = self.p
        p.tracks = [("Existing", Mock())]
        data = ("Track,Artist\n" + "".join(f"Track {i},Artist\n" for i in range(120))).encode()
        doc = NS(file=NS(name="export.csv", size=len(data)), download_media=AsyncMock(return_value=data))
        event = NS(raw_text="/play", get_reply_message=AsyncMock(return_value=doc))
        await p.control(-5, "play", event)
        self.assertEqual(len(p.tracks), 100)
        self.assertEqual(p.tracks[-1][0], "Artist - Track 98")
        self.assertLess(len(p.panel(-5, queue=True)[0]), 1024)
        p.find_song = AsyncMock(return_value=(b"audio", "First"))
        p.play = AsyncMock()
        p.encode = AsyncMock(return_value=("First", Mock()))
        await p.advance(-5, natural=True)
        await p.loading
        p.find_song.assert_awaited_once_with("Artist - Track 0", None, 0, "")

    async def test_import_stop_cancels_pending_file(self):
        async def fetch(**kwargs):
            await self.p.control(-5, "end", None)
            return b"Track,Artist\nOne,Two"
        doc = NS(file=NS(name="a.csv", size=40), download_media=fetch)
        with self.assertRaisesRegex(PlayerNotice, "cancelled"):
            await self.p.control(-5, "play", NS(raw_text="/play", message=doc))
        self.assertFalse(self.p.tracks)

    def test_player_source_label(self):
        self.p.tracks = [("Baby", "song")]
        for source, label in [("YouTube (Zefron)", "YouTube"), ("Telegram", "Telegram")]:
            self.p.details["song"] = (193, source, "Kai")
            caption = self.p.panel(-5)[0]
            self.assertIn(label + "  ·  3:13", caption)
            self.assertNotIn("Zefron", caption)

    async def test_zefron_audio_and_limits(self):
        from voice_player import zefron_download
        session = Mock()
        result = NS(status=200, content_type="audio/mp4", content_length=None)
        session.get.return_value = AsyncMock()
        session.get.return_value.__aenter__.return_value = result
        async def chunks(size):
            yield b"0000ftyp" + bytes(12000)
        result.content = NS(iter_chunked=chunks)
        vid = "kffacxfA7G4"
        audio = await zefron_download(session, vid, "dummy")
        self.assertEqual(audio.video_id, vid)
        args = session.get.call_args.kwargs
        self.assertFalse(args["allow_redirects"])
        self.assertEqual(session.get.call_args.args[0], "https://yt.zefronapi.me/download")
        self.assertEqual(args["params"], {"url": vid, "type": "audio", "api_key": "dummy"})
        from unittest.mock import patch
        session.get.return_value.__aenter__.side_effect = [
            asyncio.TimeoutError(), NS(status=503), result]
        with patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
            self.assertEqual((await zefron_download(session, vid, "dummy")).video_id, vid)
            self.assertEqual(sleep.await_count, 2)
        session.get.return_value.__aenter__.side_effect = None
        for status, mime, size in [(403, "audio/mp4", None), (200, "text/html", None),
                                   (200, "audio/mp4", 20000001), (200, "audio/mp4", 15000)]:
            result.status, result.content_type, result.content_length = status, mime, size
            self.assertIsNone(await zefron_download(session, vid, "dummy"))

    async def test_zefron_priority(self):
        from unittest.mock import patch
        async def titles(*args):
            yield {"id": "kffacxfA7G4", "title": "Justin Bieber - Baby ft. Ludacris"}
        with patch.dict("os.environ", ZEFRON_API_KEY="dummy"), patch("voice_player.flat_titles", titles), \
                patch("voice_player.zefron_download", AsyncMock(return_value=b"song")):
            data, name = await self.p.find_song("baby by justin bieber", None, 0)
            self.assertEqual(data, b"song")
            self.assertTrue(name.startswith("YouTube (Zefron) · "))

    async def test_group_music_access(self):
        import sqlite3
        import re
        from unittest.mock import patch
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        handlers = {}
        bot = Mock()
        bot.on = lambda pattern: lambda fn: handlers.setdefault(fn.__name__, fn)
        def setup():
            handlers.clear()
            return register(bot, lambda pattern: pattern, AsyncMock(return_value=False),
                            1, "test", db, {42})
        def event(action, uid=7, chat=-101):
            return NS(is_group=True, chat_id=chat, sender_id=uid, raw_text="/"+action,
                      pattern_match=re.match("(.+)", action), reply=AsyncMock(return_value=NS(id=1)))
        setup()
        denied = event("auth")
        await handlers["authorize"](denied)
        self.assertIn("owner", denied.reply.await_args.args[0])
        await handlers["authorize"](event("auth", 42))
        async def connect(root, api_id, api_hash, players):
            root.calls = root.user = AsyncMock()
        with patch.object(Player, "connect", connect), patch.object(Player, "control", autospec=True) as control:
            await setup()()
            run = handlers["music_command"]
            await run(event("play"))
            control.assert_awaited_once()
            first = control.await_args.args[0]
            self.assertEqual(first.chat, "-101")
            await run(event("skip"))
            await run(event("play", chat=-102))
            self.assertEqual(control.await_count, 1)
            await handlers["authorize"](event("auth", 42, -102))
            await run(event("play", chat=-102))
            self.assertIsNot(first.tracks, control.await_args.args[0].tracks)
            await handlers["authorize"](event("deauth", 42))
            await run(event("play"))
            self.assertEqual(control.await_count, 2)
            first.calls.leave_call.assert_awaited_once_with(-101)

    async def asyncSetUp(self):
        self.p = Player()
        self.p.chat = "-5"
        self.p.calls = AsyncMock()

    async def test_seek_uses_original_and_preserves_pause(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "song.pcm"
            original.write_bytes(b"".join(bytes([i])*96000 for i in range(42)))
            p = self.p
            p.tracks = [("Track", original)]
            p.paused, p.paused_at, p.started = True, 103, 100
            p.start_pcm = AsyncMock()
            await p.control(-5, "forward", None)
            self.assertEqual(p.slice_path.read_bytes()[0], 23)
            self.assertTrue(p.paused)
            await p.control(-5, "forward", None)
            self.assertEqual(p.slice_path.read_bytes()[0], 41)
            await p.control(-5, "back", None)
            self.assertEqual(p.slice_path.read_bytes()[0], 21)
            self.assertEqual(original.stat().st_size, 42*96000)
            self.assertFalse(p.history)

    async def test_skip_starts_radio(self):
        p = self.p
        p.tracks = [("Baby", Mock())]
        p.lookup = AsyncMock(return_value=(b"song", "Perfect"))
        p.encode = AsyncMock(return_value=("Perfect", Mock()))
        p.play = AsyncMock()
        await p.control(-5, "skip", NS(get_sender=AsyncMock(return_value=NS(first_name="Kai"))))
        await p.pending_auto
        self.assertIn("Skipped by Kai", p.panel(-5)[0])
        self.assertEqual(p.tracks[0][0], "Perfect")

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
        self.assertTrue(self.p.cover(-5).startswith(b"\xff\xd8"))
        self.assertIsNone(self.p.cover(-6))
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

    async def test_relay_matching_and_validation(self):
        from unittest.mock import patch
        async def results(*args):
            yield dict(id="12345678901", title="Justin Bieber Baby Remix")
            yield dict(id="kffacxfA7G4", title="Justin Bieber - Baby")
        p = self.p
        p.user = Mock()
        peer = NS(bot=True, id=8671727457)
        p.user.get_entity = AsyncMock(return_value=peer)
        conv = AsyncMock()
        p.user.conversation.return_value = conv
        conv.__aenter__.return_value = conv
        reply = NS(sender_id=peer.id, raw_text="kffacxfA7G4", audio=True,
                   file=NS(size=8, mime_type="audio/mp4"),
                   download_media=AsyncMock(return_value=b"1234ftyp"))
        conv.get_reply.return_value = reply
        with patch("voice_player.flat_titles", results):
            track = await p.find_song("baby by justin bieber", None, 0)
            self.assertEqual(track[1], "YouTube Relay · Justin Bieber - Baby")
            conv.send_message.assert_awaited_once_with("/audio kffacxfA7G4")
            reply.file.size = 20000001
            self.assertIsNone(await p.relay_audio("baby", 0))
            reply.download_media.assert_awaited_once()
            peer.id = 1
            self.assertIsNone(await p.relay_audio("baby", 0))
            self.assertEqual(conv.send_message.await_count, 2)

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
            search.assert_awaited_once_with("Artist Song")
            self.assertIn("Another song", p.panel(-5)[0])
            await p.advance(-5, natural=True)
            await p.loading
            search.assert_awaited_with("Another song")
        self.assertEqual(p.play.await_count, 2)
        self.assertEqual(p.tracks[0][0], "Second")

    async def test_cancel_loading(self):
        p = self.p
        p.tracks = [("First", Mock())]
        p.play = AsyncMock()
        async def slow(*args):
            await asyncio.Event().wait()
        p.lookup = slow
        for song in ("Second", "Third"):
            await p.control(-5, "play", NS(raw_text="/play " + song))
        await p.control(-5, "skip", None)
        first = p.loading
        await asyncio.sleep(0)
        await p.control(-5, "skip", None)
        second = p.loading
        self.assertIn("Third", p.panel(-5)[0])
        await p.control(-5, "end", None)
        await asyncio.gather(first, second, return_exceptions=True)
        self.assertTrue(first.cancelled() and second.cancelled())
        self.assertFalse(p.tracks)
        p.play.assert_not_awaited()

    async def test_failed_request_moves_forward(self):
        p = self.p
        p.tracks = [("First", Mock())]
        p.play = AsyncMock()
        p.lookup = AsyncMock(side_effect=PlayerNotice("Unavailable"))
        await p.control(-5, "play", NS(raw_text="/play missing"))
        p.tracks.append(("Local", Mock()))
        await p.advance(-5, natural=True)
        await p.loading
        self.assertEqual(p.tracks[0][0], "Local")
        p.play.assert_awaited_once_with(-5)

    async def test_failed_relay_uses_direct_youtube(self):
        from unittest.mock import patch
        self.p.user = Mock()
        self.p.relay_audio = AsyncMock(return_value=None)
        with patch.dict("os.environ", ZEFRON_API_KEY="", AVIKU_RELAY="1"), \
                patch("voice_player.youtube", AsyncMock(return_value=(b"track", "Song"))) as yt:
            self.assertEqual(await self.p.find_song("Song", None, 0), (b"track", "Song"))
            self.p.relay_audio.assert_awaited_once()
            yt.assert_awaited_once_with("Song")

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
            await p.control(-5, "play", NS(raw_text="/play some  title"))
            search.assert_not_called()
            p.encode.assert_awaited_once_with(b"sound", "Saved · Some Title")
            self.assertEqual(p.saved_path("../escape").parent, p.library)

    async def test_youtube_failure_leaves_queue_empty_and_allows_retry(self):
        from unittest.mock import patch
        from voice_player import SignInRequired
        event = NS(raw_text="/play Artist Song", reply=AsyncMock())
        p = self.p
        p.encode = AsyncMock(return_value=("Song", Mock()))
        p.play = AsyncMock()
        with patch.dict("os.environ", ZEFRON_API_KEY=""), patch("voice_player.youtube",
                AsyncMock(side_effect=[SignInRequired("sign-in"), (b"track", "Song")])) as yt:
            with self.assertRaisesRegex(PlayerNotice, "sign-in"):
                await p.control(-5, "play", event)
            self.assertFalse(p.tracks)
            self.assertFalse(p.searching)
            await p.control(-5, "play", event)
            self.assertEqual(yt.await_count, 2)
            p.play.assert_awaited_once_with(-5)

    def test_language_radio(self):
        from voice_player import radio_choices, HITS
        for seed in ["Arijit Singh - Kesariya", "Tum Hi Ho", "Chaleya", "Saiyaara"]:
            hits = radio_choices(seed, ["Arijit Singh - Shayad (Official Video)"])
            self.assertTrue(hits and set(hits) <= set(HITS["Hindi"]))
            self.assertNotIn("Arijit Singh - Shayad", hits)
        hits = radio_choices("Justin Bieber baby", ["Shape of You"])
        self.assertTrue(hits and set(hits) <= set(HITS["English"]))
        self.assertNotIn("Ed Sheeran - Shape of You", hits)

    async def test_radio_retries(self):
        p = self.p
        p.tracks = [("Kesariya", Mock())]
        p.play = AsyncMock()
        p.lookup = AsyncMock(side_effect=[PlayerNotice("Unavailable"), (b"x","Kesariya"),
                                          (b"ok","Tum Hi Ho")])
        p.encode = AsyncMock(return_value=("Tum Hi Ho", Mock()))
        await p.advance(-5, natural=True)
        self.assertIn("Hindi", p.panel(-5)[0])
        await p.pending_auto
        self.assertEqual(p.lookup.await_count, 3)
        p.play.assert_awaited_once()

    async def test_radio_plays_on_natural_end(self):
        from unittest.mock import patch
        p = self.p
        p.tracks = [("Singer - First", Mock())]
        p.play = AsyncMock()
        p.find_song = AsyncMock(return_value=(b"audio", "Singer - Second"))
        p.encode = AsyncMock(return_value=("Singer - Second", Mock()))
        with patch("voice_player.radio_choices", return_value=["Singer - Second"]):
            await p.advance(-5, natural=True)
            await p.pending_auto
        self.assertEqual(p.tracks[0][0], "Singer - Second")
        p.play.assert_awaited_once()
        self.assertIn("Autoplay", p.panel(-5)[0])

    async def test_radio_off_and_manual_priority(self):
        p = self.p
        p.play = AsyncMock()
        p.tracks = [("First", Mock()), ("Manual", Mock())]
        await p.advance(-5, natural=True)
        self.assertEqual(p.tracks[0][0], "Manual")
        self.assertIsNone(p.pending_auto)
        await p.control(-5, "autoplay", None)
        await p.advance(-5, natural=True)
        self.assertFalse(p.tracks)
        self.assertIsNone(p.pending_auto)

    async def test_stop_cancels_radio(self):
        from unittest.mock import patch
        p = self.p
        p.tracks = [("First", Mock())]
        with patch("voice_player.radio_choices", return_value=["Next"]):
            await p.advance(-5, natural=True)
            job = p.pending_auto
            await p.control(-5, "end", None)
            await asyncio.gather(job, return_exceptions=True)
        self.assertTrue(job.cancelled())
        self.assertIsNone(p.pending_auto)
        self.assertFalse(p.tracks)

    async def test_youtube_timeout_during_playback(self):
        from unittest.mock import patch
        p = self.p
        p.tracks = [("First", Mock())]
        with patch.dict("os.environ", ZEFRON_API_KEY=""), \
                patch("voice_player.youtube", AsyncMock(side_effect=asyncio.TimeoutError)):
            with self.assertRaisesRegex(PlayerNotice, "YouTube timed out"):
                await p.find_song("Second", None, 0)
            self.assertEqual(p.tracks[0][0], "First")
