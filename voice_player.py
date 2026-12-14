"""Voice playback for one explicitly selected Telegram group."""
import asyncio
import os
import re
import tempfile
import shutil
import time
import random
import sqlite3
import hashlib
import sys
from pathlib import Path
from telethon import TelegramClient, events
from aviku_ui import Button, lettering
from telethon.sessions import StringSession

TITLE = "🖤  𝑨𝒗𝒊𝒌𝒖 𝑴𝒖𝒔𝒊𝒄  🩷"
GUIDE = ("Start a group voice chat. Try /play song name for YouTube, /play saved: title for saved music, or reply to audio "
         "with /play.\n\n/music · /queue · /pause · /resume · /skip · /end\n"
         "Admins control playback. Up to 8 tracks, 20 MB and 15 minutes each.")


class PlayerNotice(Exception):
    pass


def youtube_error(stderr):
    error = stderr.decode("utf8", "replace").lower()
    for keywords, reason in [
        (("sign in", "not a bot", "confirm you", "login required"), "YouTube requires sign-in on this server"),
        (("http error 429", "too many requests"), "YouTube is rate-limiting this server"),
        (("http error 403", "forbidden"), "YouTube denied the audio download"),
        (("requested format", "no video formats"), "YouTube offered no supported audio format"),
        (("network is unreachable", "resolve", "connection refused", "timed out"), "The server could not reach YouTube"),
        (("not available in your country",), "These matches are unavailable in the server region"),
        (("no module named", "unsupported python"), "The YouTube player installation needs attention"),
    ]:
        if any(word in error for word in keywords):
            return reason
    return "No playable YouTube match within 15 minutes and 20 MB"


def valid_query(query):
    query = " ".join(query.split())
    if not query or len(query) > 150 or "://" in query or "\0" in query:
        raise PlayerNotice("Use /play followed by a song name and artist (up to 150 characters).")
    return query


async def run_search(*args, timeout=45):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
        "--quiet", "--no-progress", "--no-cache-dir", "--ignore-errors", "--force-ipv4",
        "--socket-timeout", "8", "--retries", "1", "--extractor-retries", "1",
        "--encoding", "utf-8", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env={k: v for k, v in os.environ.items() if k.upper() in
                 {"PATH", "HOME", "LANG", "TEMP", "TMP", "TMPDIR", "SYSTEMROOT", "USERPROFILE",
                  "LOCALAPPDATA", "APPDATA", "PYTHONPATH", "PATHEXT", "WINDIR"}})
    try:
        return await asyncio.wait_for(proc.communicate(), timeout)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


def youtube_auth(folder):
    """Scope a private Netscape export to YouTube, inside the search temp dir."""
    raw = os.getenv("YOUTUBE_COOKIES", "")
    if not raw.strip():
        return []
    invalid = PlayerNotice("YouTube session configuration is invalid or expired.")
    if len(raw) > 131072:
        raise invalid
    rows = []
    for line in raw.splitlines():
        line = line.removeprefix("#HttpOnly_")
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7 or "\0" in line:
            raise invalid
        host, subdomains, path, secure, expiry, name, value = fields
        if host not in {".youtube.com", "youtube.com", "www.youtube.com", "music.youtube.com"}:
            continue
        if (subdomains != ("TRUE" if host.startswith(".") else "FALSE")
                or secure not in {"TRUE", "FALSE"} or not path.startswith("/")
                or not re.fullmatch(r"[0-9]{1,12}", expiry) or not name or not value):
            raise invalid
        if int(expiry) and int(expiry) <= time.time():
            continue
        rows.append(line)
    if not rows:
        raise invalid
    jar = Path(folder) / "youtube.cookies"
    with os.fdopen(os.open(jar, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                   "w", encoding="utf8", newline="\n") as out:
        out.write("# Netscape HTTP Cookie File\n" + "\n".join(rows) + "\n")
    return ["--cookies", str(jar)]


async def download(source, selector, minimum, timeout):
    with tempfile.TemporaryDirectory(prefix="aviku-search-") as tmp:
        output = Path(tmp) / "track"
        result, errors = await run_search(
            *youtube_auth(tmp), "--max-downloads", "1", "--max-filesize", "20000000",
            "--match-filter", f"duration > {minimum} & duration <= 900 & !is_live",
            "-f", selector, "--abort-on-unavailable-fragments", "--fragment-retries", "1",
            "--no-simulate", "--print", "after_move:%(title)s", "--fixup", "never",
            "-o", str(output), "--", source, timeout=timeout)
        if not result.strip() or not output.is_file() or not 0 < output.stat().st_size <= 20_000_000:
            reason = youtube_error(errors)
            if os.getenv("YOUTUBE_COOKIES", "").strip() and "sign-in" in reason:
                reason = "YouTube rejected the configured session. Ask the bot owner to check it."
            return None, reason
        return await asyncio.to_thread(output.read_bytes), result.decode("utf8", "replace").strip()


async def youtube(query):
    try:
        data, title = await download("ytsearch3:" + valid_query(query),
            "bestaudio[protocol=https][ext=webm][filesize<=?20000000]/bestaudio[protocol=https][ext=m4a][filesize<=?20000000]/bestaudio[protocol=https][filesize<=?20000000]", 0, 45)
    except asyncio.TimeoutError:
        raise PlayerNotice("YouTube timed out.")
    if not data:
        raise PlayerNotice(title)
    return data, title


def clock(seconds):
    mins, secs = divmod(max(0, int(seconds)), 60)
    return f"{mins}:{secs:02d}"


def duration(path):
    # 48 kHz signed 16-bit mono, 96,000 bytes for each second.
    if not isinstance(path, Path):
        return 0
    try:
        return round(path.stat().st_size / 96000)
    except OSError:
        return 0


class Player:
    def __init__(self):
        self.calls = self.user = None
        self.chat = os.getenv("MUSIC_CHAT_ID", "-1005981817502").strip()
        self.lock = asyncio.Lock()
        self.tracks = []
        self.paused = False
        self.folder = None
        self.searching = False
        self.generation = 0
        self.loop = False
        self.started = self.paused_at = 0
        self.details = {}
        self.refresh = None
        self.library = Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "data")) / "music" / self.chat

    def youtube_cache(self, query, track=None):
        """Private per-group cache. Disk failures must never block playback."""
        key = hashlib.sha256(valid_query(query).casefold().encode()).hexdigest()
        now = int(time.time())
        try:
            self.library.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.library / "youtube.sqlite", timeout=1)
            try:
                with db:
                    db.execute("CREATE TABLE IF NOT EXISTS tracks (key TEXT PRIMARY KEY, "
                               "created INTEGER, title TEXT, digest BLOB, audio BLOB)")
                    db.execute("DELETE FROM tracks WHERE created <= ?", (now - 86400,))
                    if track is None:
                        row = db.execute("SELECT audio, title, digest FROM tracks WHERE key=?", (key,)).fetchone()
                        if row and hashlib.sha256(row[0]).digest() == row[2]:
                            return row[:2]
                        if row:
                            db.execute("DELETE FROM tracks WHERE key=?", (key,))
                    else:
                        audio, title = track
                        if 0 < len(audio) <= 20_000_000 and shutil.disk_usage(self.library).free > 70_000_000:
                            db.execute("DELETE FROM tracks WHERE key=?", (key,))
                            db.execute("DELETE FROM tracks WHERE rowid IN (SELECT rowid FROM tracks "
                                       "ORDER BY created DESC, rowid DESC LIMIT -1 OFFSET 4)")
                            db.execute("INSERT INTO tracks VALUES (?, ?, ?, ?, ?)",
                                       (key, now, title, hashlib.sha256(audio).digest(), audio))
            finally:
                db.close()
        except (OSError, sqlite3.Error) as exc:
            print("YouTube cache unavailable:", type(exc).__name__)

    def saved_path(self, name):
        key = " ".join(name.casefold().split())
        return self.library / (hashlib.sha256(key.encode()).hexdigest() + ".ogg")

    async def save(self, msg, name):
        async with self.lock:
            path = self.saved_path(name)
            self.library.mkdir(parents=True, exist_ok=True)
            if not path.exists() and len(list(self.library.glob("*.ogg"))) >= 8:
                raise PlayerNotice("Eight saved songs already. Use /forgetaudio title first.")
            _, audio = await self.prepare(msg, archive=True)
            tmp = path.with_suffix(".tmp")
            try:
                await asyncio.to_thread(shutil.copyfile, audio, tmp)
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
                audio.unlink(missing_ok=True)

    async def connect(self, api_id, api_hash):
        key = os.environ.get("MUSIC_SESSION", "").strip()
        if not key or not self.chat.startswith("-") or not self.chat[1:].isdigit():
            return
        try:
            from pytgcalls import PyTgCalls, filters
            self.user = TelegramClient(StringSession(key), api_id, api_hash)
            await self.user.connect()
            me = await self.user.get_me()
            if not me or me.bot:
                raise PlayerNotice("User account required")
            # String sessions do not persist access hashes between deployments.
            if not any(d.id == int(self.chat) for d in await self.user.get_dialogs()):
                raise PlayerNotice("Join the selected group first")
            calls = PyTgCalls(self.user)
            @calls.on_update(filters.stream_end())
            async def ended(_, update):
                if str(update.chat_id) != self.chat or not self.tracks:
                    return
                first = self.tracks[0]
                async with self.lock:
                    if self.tracks and self.tracks[0] is first:
                        try:
                            await self.advance(update.chat_id, natural=True)
                        except Exception:
                            await self.clear(update.chat_id)
            await calls.start()
            self.calls = calls
            print("Voice player ready")
        except Exception as exc:
            print("Voice player offline:", type(exc).__name__)
            if self.user:
                await self.user.disconnect()

    def panel(self, chat, queue=False):
        close = [Button.inline("Close", b"vc:close")]
        if str(chat) != self.chat or not self.calls or not self.tracks:
            status = "Player offline in this chat." if str(chat) != self.chat or not self.calls else "Ready · Queue empty"
            return TITLE + "\n\n🎵 " + status + "\n" + GUIDE, [[Button.inline("Refresh", b"vc:panel")], close]
        name, path = self.tracks[0]
        total, source, requester = self.details.get(path, (0, "Telegram", "Member"))
        count = len(self.tracks) - 1
        if queue:
            lines = ["🎶  " + lettering("Play Queue"), "", "▶  " + name]
            lines.extend(f"{i}. {title}" for i, (title, _) in enumerate(self.tracks[1:], 1))
            if not count:
                lines.append("No upcoming songs. Use /play to add one.")
            return "\n".join(lines), [[Button.inline("Now Playing", b"vc:panel")], close]
        elapsed = max(0, int((self.paused_at if self.paused else time.monotonic()) - self.started))
        elapsed = min(total, elapsed) if total else elapsed
        filled = min(10, int(10 * elapsed / total)) if total else 0
        bar = "■" * filled + "🩷" + "□" * (10 - filled)
        status = "Paused" if self.paused else "Playing"
        loop = "on" if self.loop else "off"
        text = (f"🖤  {lettering('Now Playing')}  🩷\n\n🎶 Stream Details\n"
                f"• Track: {name}\n• Progress: {clock(elapsed)} {bar} {clock(total) if total else '—'}\n"
                f"• Status: {status} · Loop: {loop} · Queue: {count}\n"
                f"• Source: {source}\n• Requested by: {requester}")
        toggle = ("Resume", b"vc:resume") if self.paused else ("Pause", b"vc:pause")
        return text, [[Button.inline(*toggle), Button.inline("Skip", b"vc:skip"), Button.inline("Stop", b"vc:end")],
                      [Button.inline("Loop: " + loop, b"vc:loop"), Button.inline("Shuffle", b"vc:shuffle"),
                       Button.inline(f"Queue ({count})", b"vc:queue")], close]

    async def update_panel(self, bot, chat, mid):
        from telethon.errors import MessageNotModifiedError
        while True:
            await asyncio.sleep(12)
            text, keys = self.panel(chat)
            try:
                await bot.edit_message(chat, mid, text, buttons=keys, parse_mode=None)
            except MessageNotModifiedError:
                pass
            except Exception:
                return
            if not self.tracks:
                return

    async def prepare(self, msg, archive=False):
        if not msg or not (msg.audio or msg.voice):
            raise PlayerNotice("Reply to a Telegram audio file or voice note with /play.")
        f = msg.file
        if not 0 < (f.size or 0) <= 20_000_000 or not 0 < (f.duration or 0) <= 900:
            raise PlayerNotice("Choose audio up to 20 MB and 15 minutes.")
        data = await asyncio.wait_for(msg.download_media(file=bytes), 90)
        return await self.encode(data, f.title or f.name or "Voice note", archive=archive)

    async def encode(self, data, title, archive=False):
        if not self.folder:
            self.folder = tempfile.TemporaryDirectory(prefix="aviku-")
        # Keep the permanent library compact. Decode queue items once, before
        # joining, so the native call thread never waits on a live FFmpeg pipe.
        path = Path(self.folder.name) / (os.urandom(12).hex() + (".ogg" if archive else ".pcm"))
        if not archive and shutil.disk_usage(self.folder.name).free < 110_000_000:
            raise PlayerNotice("Not enough temporary storage. Let the queue play down first.")
        output = ("-c:a", "libopus", "-b:a", "96k") if archive else (
            "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", "-f", "s16le")
        priority = ("nice", "-n", "10") if sys.platform.startswith("linux") and shutil.which("nice") else ()
        # Only decode audio containers from stdin. Never open user URLs or playlists.
        proc = await asyncio.create_subprocess_exec(
            *priority, "ffmpeg", "-v", "error", "-nostdin", "-threads", "1", "-filter_threads", "1", "-protocol_whitelist", "pipe",
            "-format_whitelist", "mp3,ogg,mov,flac,wav,aac,matroska", "-i", "pipe:0",
            "-map", "0:a:0", "-vn", "-t", "900", *output,
            str(path), stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(proc.communicate(data), 90)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            if proc.returncode:
                path.unlink(missing_ok=True)
        if proc.returncode or not path.stat().st_size:
            raise PlayerNotice("Could not decode that track. Try MP3 or a voice note.")
        title = " ".join(title.split())[:65]
        return title, path

    async def play(self, chat):
        from ntgcalls import MediaSource
        from pytgcalls.types import GroupCallConfig
        from pytgcalls.types.raw import AudioParameters, AudioStream, Stream
        stream = Stream(microphone=AudioStream(
            MediaSource.FILE, str(self.tracks[0][1]), AudioParameters(48000, 1)))
        await self.calls.play(chat, stream, config=GroupCallConfig(auto_start=False))
        self.paused = False
        self.started = time.monotonic()

    async def clear(self, chat):
        try:
            await self.calls.leave_call(chat)
        except Exception as exc:
            print("Voice leave:", type(exc).__name__)
        self.tracks.clear()
        self.loop = False
        self.details.clear()
        self.paused = False
        if self.folder:
            self.folder.cleanup()
            self.folder = None

    async def advance(self, chat, natural=False):
        if natural and self.loop:
            return await self.play(chat)
        if len(self.tracks) == 1:
            return await self.clear(chat)
        _, old = self.tracks.pop(0)
        self.details.pop(old, None)
        await self.play(chat)
        old.unlink(missing_ok=True)

    async def find_song(self, query, event, generation):
        query = valid_query(query)
        await event.reply("🩷  Searching YouTube…", parse_mode=None)
        if generation != self.generation:
            raise PlayerNotice("Search cancelled.")
        return await youtube(query)

    async def control(self, chat, action, event):
        found = None
        cached = False
        saved_request = False
        if action == "end":
            self.generation += 1
            if not self.tracks and self.searching:
                return
        if action == "play":
            words = (getattr(event, "raw_text", "") or "").split(maxsplit=1)
            if self.searching:
                raise PlayerNotice("A music search is already in progress.")
            if len(words) == 2:
                if len(self.tracks) >= 8:
                    raise PlayerNotice("Queue full. Skip a track first.")
                generation = self.generation
                self.searching = True
                try:
                    saved_request = words[1].casefold().startswith("saved:")
                    if saved_request:
                        title = " ".join(words[1][6:].split())
                        saved = self.saved_path(title)
                        if not saved.is_file():
                            raise PlayerNotice("Saved track not found. Try /play song name for YouTube.")
                        found = (await asyncio.to_thread(saved.read_bytes), "Saved · " + title.title())
                    else:
                        found = await asyncio.to_thread(self.youtube_cache, words[1])
                        cached = found is not None
                        if not cached:
                            found = await self.find_song(words[1], event, generation)
                finally:
                    self.searching = False
        async with self.lock:
            if action == "play":
                if found and self.generation != generation:
                    raise PlayerNotice("Search cancelled.")
                if len(self.tracks) >= 8:
                    raise PlayerNotice("Queue full. Skip a track first.")
                track = await self.encode(*found) if found else await self.prepare(await event.get_reply_message())
                name, path = track
                source = "YouTube" if found else "Telegram"
                if cached:
                    source = "YouTube · cached"
                elif found and not saved_request:
                    await asyncio.to_thread(self.youtube_cache, words[1], found)
                if found and saved_request:
                    source, name = "Saved", name.removeprefix("Saved · ")
                sender = await event.get_sender() if hasattr(event, "get_sender") else None
                requester = " ".join((getattr(sender, "first_name", None) or "Member").split())[:32]
                self.details[path] = (duration(path), source, requester)
                self.tracks.append((name, path))
                if len(self.tracks) == 1:
                    try:
                        await self.play(chat)
                    except Exception:
                        await self.clear(chat)
                        raise
            elif not self.tracks:
                raise PlayerNotice("The queue is empty.")
            elif action == "end":
                await self.clear(chat)
            elif action == "skip":
                try:
                    await self.advance(chat)
                except Exception:
                    await self.clear(chat)
                    raise
            elif action == "loop":
                self.loop = not self.loop
            elif action == "shuffle":
                remaining = self.tracks[1:]
                if len(remaining) < 2:
                    raise PlayerNotice("Add at least two upcoming tracks to shuffle.")
                random.shuffle(remaining)
                if remaining == self.tracks[1:]:
                    remaining.append(remaining.pop(0))
                self.tracks[1:] = remaining
            elif action == "pause" and not self.paused:
                await self.calls.pause(chat)
                self.paused_at = time.monotonic()
                self.paused = True
            elif action == "resume" and self.paused:
                await self.calls.resume(chat)
                self.started += time.monotonic() - self.paused_at
                self.paused = False


def register(bot, command, is_admin, api_id, api_hash):
    player = Player()

    @bot.on(command(pattern=r"^/(saveaudio|forgetaudio)(?:@\w+)?(?:\s+(.+))?$"))
    async def library_command(event):
        if not event.is_private or not re.fullmatch(r"-[0-9]+", player.chat):
            return await event.reply("Use the private bot chat for saved audio.")
        if not await is_admin(int(player.chat), event.sender_id):
            return await event.reply("Music group admins only.")
        name = (event.pattern_match.group(2) or "").strip()
        if not 1 <= len(name) <= 120:
            return await event.reply("Caption an audio file with /saveaudio song name.")
        if event.pattern_match.group(1).lower() == "forgetaudio":
            async with player.lock:
                player.saved_path(name).unlink(missing_ok=True)
            return await event.reply("Removed from saved music.")
        try:
            await player.save(event.message, name)
        except PlayerNotice as exc:
            return await event.reply(str(exc))
        except Exception as exc:
            print("Audio library:", type(exc).__name__)
            return await event.reply("Could not save this track. Try an MP3.")
        await event.reply("Saved for the music group. Use /play saved: " + name, parse_mode=None)

    async def handle(event, action, button=False):
        chat = event.chat_id
        async def notice(text):
            if button:
                return await event.answer(text, alert=True)
            return await event.reply(text, parse_mode=None)
        if action == "close":
            if chat < 0 and not await is_admin(chat, event.sender_id):
                return await notice("Only admins can close this panel.")
            await event.answer("Panel closed")
            return await event.delete()
        if action not in ("music", "queue", "panel"):
            if str(chat) != player.chat or not player.calls:
                return await notice("Voice player offline here. See /music.")
            if not await is_admin(chat, event.sender_id):
                return await notice("Only group admins can control the voice player.")
            try:
                await player.control(chat, action, event)
            except PlayerNotice as exc:
                return await notice(str(exc))
            except Exception as exc:
                print("Voice playback:", type(exc).__name__)
                return await notice("Playback failed. Check the voice chat and the player's speaking permissions.")
        text, buttons = player.panel(chat, queue=action == "queue")
        if button:
            await event.answer()
            from telethon.errors import MessageNotModifiedError
            try:
                await event.edit(text, buttons=buttons, parse_mode=None)
            except MessageNotModifiedError:
                pass
            mid = event.message_id
        else:
            mid = (await event.reply(text, buttons=buttons, parse_mode=None)).id
        if str(chat) == player.chat and (action != "queue" or button):
            if player.refresh:
                player.refresh.cancel()
            if action != "queue" and player.tracks:
                player.refresh = asyncio.create_task(player.update_panel(bot, chat, mid))

    @bot.on(command(pattern=r"^/(music|queue|play|pause|resume|skip|end|loop|shuffle)(?:@\w+)?(?:\s+.*)?$"))
    async def music_command(event):
        await handle(event, event.pattern_match.group(1).lower())

    @bot.on(events.CallbackQuery(data=re.compile(br"^vc:(pause|resume|skip|end|queue|music|loop|shuffle|panel|close)$")))
    async def music_button(event):
        action = event.data.decode().split(":")[1]
        if action == "music":
            await event.answer()
            return await handle(event, action)
        await handle(event, action, True)

    async def start():
        await player.connect(api_id, api_hash)
    return start
