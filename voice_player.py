"""Voice playback for one explicitly selected Telegram group."""
import asyncio
from dataclasses import dataclass
import os
import re
import tempfile
import shutil
import json
import time
import random
import unicodedata
import hashlib
import sys
from pathlib import Path
from telethon import TelegramClient, events
from aviku_ui import Button, lettering
from telethon.sessions import StringSession

TITLE = "🖤  𝑨𝒗𝒊𝒌𝒖 𝑴𝒖𝒔𝒊𝒄  🩷"
GUIDE = ("Start a group voice chat. Try /play song name for YouTube or SoundCloud, or reply to audio "
         "with /play.\n\n/music · /queue · /pause · /resume · /skip · /autoplay · /end\n"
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


@dataclass(frozen=True)
class Request:
    requester: str


def valid_query(query):
    query = " ".join(query.split())
    if not query or len(query) > 150 or "://" in query or "\0" in query:
        raise PlayerNotice("Use /play followed by a song name and artist (up to 150 characters).")
    return query


async def run_search(*args, timeout=45):
    priority = ("nice", "-n", "18") if sys.platform.startswith("linux") and shutil.which("nice") else ()
    proc = await asyncio.create_subprocess_exec(
        *priority, sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
        "--quiet", "--no-progress", "--no-cache-dir", "--ignore-errors", "--force-ipv4",
        "--socket-timeout", "5", "--retries", "0", "--extractor-retries", "0",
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


def dedicated_cookies():
    # Accept a separate, explicitly configured Netscape export. Never load
    # browser profiles or forward other sites' sessions to the downloader.
    raw = os.getenv("AVIKU_YOUTUBE_COOKIES", "")
    rows = []
    for line in raw.splitlines():
        fields = line.removeprefix("#HttpOnly_").split("\t")
        if len(fields) != 7:
            continue
        domain, subdomains, path, secure, expiry, name, value = fields
        if (domain.lower() not in {".youtube.com", "youtube.com", "www.youtube.com"}
                or subdomains not in {"TRUE", "FALSE"} or secure not in {"TRUE", "FALSE"}
                or not path.startswith("/") or not name or not value or "\0" in line
                or not re.fullmatch(r"[0-9]{1,12}", expiry)
                or (int(expiry) and int(expiry) <= time.time())):
            continue
        rows.append(line)
    return "# Netscape HTTP Cookie File\n" + "\n".join(rows) + "\n" if rows else ""


async def download(source, selector, minimum, timeout, *, cookies=""):
    with tempfile.TemporaryDirectory(prefix="aviku-search-") as tmp:
        output = Path(tmp) / "track"
        auth = ()
        if cookies and source.startswith("ytsearch"):
            jar = Path(tmp) / "session.txt"
            with os.fdopen(os.open(jar, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                           "w", encoding="utf8", newline="\n") as stream:
                stream.write(cookies)
            auth = ("--cookies", str(jar))
        result, errors = await run_search(
            *auth,
            "--max-downloads", "1", "--max-filesize", "20000000",
            "--match-filter", f"duration > {minimum} & duration <= 900 & !is_live",
            "-f", selector, "--abort-on-unavailable-fragments", "--fragment-retries", "1",
            "--no-simulate", "--print", "after_move:%(title)s", "--fixup", "never",
            "-o", str(output), "--", source, timeout=timeout)
        if not result.strip() or not output.is_file() or not 0 < output.stat().st_size <= 20_000_000:
            return None, youtube_error(errors) if source.startswith("ytsearch") else "Unavailable"
        return await asyncio.to_thread(output.read_bytes), result.decode("utf8", "replace").strip()


class SignInRequired(PlayerNotice):
    pass


async def youtube(query, *, cookies=""):
    try:
        data, title = await download("ytsearch3:" + valid_query(query),
            "bestaudio[protocol=https][ext=webm][filesize<=?20000000]/bestaudio[protocol=https][ext=m4a][filesize<=?20000000]/bestaudio[protocol=https][filesize<=?20000000]", 0, 18, cookies=cookies)
    except asyncio.TimeoutError:
        raise PlayerNotice("YouTube timed out.")
    if not data:
        if "sign-in" in title or "rate-limiting" in title:
            raise SignInRequired(title)
        raise PlayerNotice(title)
    return data, title


def words(text):
    normalized = unicodedata.normalize("NFKC", text.casefold())
    return set(re.findall(r"[^\W_]+", normalized))


def matches(query, entry):
    title = entry.get("title") or ""
    artist = entry.get("uploader") or ""
    duration = entry.get("duration") or 0
    url = entry.get("webpage_url") or ""
    if not (35 < duration <= 900) or not re.fullmatch(r"https://soundcloud\.com/[\w-]+/[\w-]+", url):
        return False
    requested = words(query) - {"official", "video", "audio", "lyrics", "by", "music"}
    actual = words(title)
    variants = {"remix", "cover", "slowed", "sped", "nightcore", "instrumental", "karaoke",
                "bootleg", "rework", "mashup", "edit", "live", "flip", "acoustic", "reverb"}
    if actual & {"preview", "snippet", "teaser"} or (actual & variants) - requested:
        return False
    return bool(requested & actual) and requested <= (actual | words(artist))


def artist_first(query):
    parts = re.split(r"\s+by\s+", query, maxsplit=1, flags=re.I)
    return " ".join(reversed(parts)) if len(parts) == 2 else query


def track_key(title):
    title = re.split(r"\s+(?:ft\.?|feat\.?|featuring)\s+", title, flags=re.I)[0]
    title = re.sub(r"\([^)]*\)|\[[^]]*\]", "", title)
    return words(title) - {"official", "video", "audio", "lyrics", "lyric", "music", "hd", "4k"}


async def flat_titles(query, count):
    raw, _ = await run_search("--flat-playlist", "--dump-json", "--",
                              f"ytsearch{count}:" + valid_query(query), timeout=9)
    for line in raw.splitlines():
        try:
            row = json.loads(line)
            if 60 <= float(row.get("duration") or 0) <= 600 and not row.get("is_live"):
                yield row
        except (ValueError, AttributeError, TypeError):
            continue


HITS = {
    "English": ("Ed Sheeran - Shape of You", "The Weeknd - Blinding Lights",
                "Justin Bieber - Sorry", "Adele - Rolling in the Deep",
                "Bruno Mars - Just the Way You Are", "Ed Sheeran - Perfect",
                "Taylor Swift - Blank Space", "Coldplay - Yellow",
                "OneRepublic - Counting Stars", "Dua Lipa - Levitating"),
    "Hindi": ("Arijit Singh - Tum Hi Ho", "Arijit Singh - Kesariya",
              "Atif Aslam - Tera Hone Laga Hoon", "Arijit Singh - Channa Mereya",
              "Jubin Nautiyal - Raataan Lambiyan", "Arijit Singh - Apna Bana Le",
              "Mohit Chauhan - Tum Se Hi", "Arijit Singh - Shayad",
              "Atif Aslam - Jeena Jeena", "KK - Zara Sa"),
}


def radio_language(title):
    text = " " + " ".join(re.findall(r"\w+", title.casefold())) + " "
    hints = ("hindi", "bollywood", "arijit", "atif aslam", "jubin", "shreya ghoshal",
             "sonu nigam", "pritam", "vishal mishra", "mohit chauhan", "t series",
             "tum", "dil", "tera", "teri", "mera", "meri", "pyar", "pyaar", "ishq",
             "hai", "mujhe", "tujhe", "saiyaara", "chaleya", "tujh", "kya", "sanam")
    if re.search(r"[\u0900-\u097f]", title) or any(f" {h} " in text for h in hints):
        return "Hindi"
    if any(track_key(song.split(" - ")[1]) <= words(title) for song in HITS["Hindi"]):
        return "Hindi"
    return "English"


def radio_choices(title, history):
    hits = HITS[radio_language(title)]
    # Prefer a different artist and avoid the six most recent songs, even
    # when a provider adds a channel name or an official-video suffix.
    recent = [track_key(t) for t in (history + [title])[-7:]]
    choices = [hit for hit in hits if not any(
        track_key(hit.split(" - ")[1]) <= old for old in recent)]
    random.shuffle(choices)
    return sorted(choices, key=lambda hit: words(hit.split(" - ")[0]) <= words(title))


async def soundcloud(query):
    query = valid_query(query)
    try:
        async with asyncio.timeout(22):
            results, _ = await run_search("--flat-playlist", "--dump-json", "--", "scsearch12:" + artist_first(query), timeout=10)
            attempts = 0
            for line in results.splitlines():
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not matches(query, entry):
                    continue
                attempts += 1
                data, title = await download(entry["webpage_url"],
                    "bestaudio[format_id!*=preview][filesize<=?20000000]", 35, 12)
                if data:
                    return data, "SoundCloud · " + title
                if attempts >= 3:
                    break
    except asyncio.TimeoutError:
        raise PlayerNotice("SoundCloud timed out. Try again in a moment.")
    raise PlayerNotice("No matching full track available on SoundCloud. Try the artist and title.")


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
        self.retry_youtube = 0
        self.auth_retry_at = 0
        self.song_cache = {}
        self.radio_lang = "English"
        self.autoplay = True
        self.pending_auto = None
        self.loading = None
        self.history = []
        self.auto_note = ""
        self.library = Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "data")) / "music" / self.chat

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
                    if self.tracks and self.tracks[0] is first and not self.loading:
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

    def auto_row(self):
        return [Button.inline("Autoplay: " + ("on" if self.autoplay else "off"), b"vc:autoplay")]

    def panel(self, chat, queue=False):
        close = [Button.inline("Close", b"vc:close")]
        if str(chat) != self.chat or not self.calls or not self.tracks:
            status = "Player offline in this chat." if str(chat) != self.chat or not self.calls else "Ready · Queue empty"
            if self.pending_auto:
                status = "Autoplay · Finding a popular " + self.radio_lang + " song…"
            elif self.auto_note:
                status = self.auto_note
            return TITLE + "\n\n🎵 " + status + "\n" + GUIDE, [[Button.inline("Refresh", b"vc:panel")], self.auto_row(), close]
        name, path = self.tracks[0]
        total, source, requester = self.details.get(path, (0, "Telegram", "Member"))
        count = len(self.tracks) - 1
        if queue:
            lines = ["🎶  " + lettering("Play Queue"), "", ("⌛ " if self.loading else "▶  ") + name]
            lines.extend(f"{i}. {title}" for i, (title, _) in enumerate(self.tracks[1:], 1))
            if not count:
                lines.append("Autoplay will look for another song." if self.autoplay else "Use /play to add a song.")
            return "\n".join(lines), [[Button.inline("Now Playing", b"vc:panel")], close]
        if isinstance(path, Request):
            return (f"🖤  Finding your track…\n🎶 {name}\nRequested by {path.requester} · Queue {count}",
                    [[Button.inline("Skip", b"vc:skip"), Button.inline("Stop", b"vc:end"),
                      Button.inline("Queue", b"vc:queue")], close])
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
        if count:
            text += "\n🩷 Up next · " + self.tracks[1][0][:100]
        toggle = ("Resume", b"vc:resume") if self.paused else ("Pause", b"vc:pause")
        return text, [[Button.inline(*toggle), Button.inline("Skip", b"vc:skip"), Button.inline("Stop", b"vc:end")],
                      [Button.inline("Loop: " + loop, b"vc:loop"), Button.inline("Shuffle", b"vc:shuffle"),
                       Button.inline(f"Queue ({count})", b"vc:queue")], self.auto_row(), close]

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
            if not self.tracks and not self.pending_auto:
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
        self.history = (self.history + [self.tracks[0][0]])[-20:]
        self.auto_note = ""

    async def clear(self, chat):
        self.cancel_loading()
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

    def cancel_auto(self):
        if self.pending_auto:
            self.pending_auto.cancel()
            self.pending_auto = None
        self.auto_note = ""

    async def continue_radio(self, chat, title):
        task = asyncio.current_task()
        try:
            recent = [track_key(t) for t in self.history[-6:] + [title]]
            for query in radio_choices(title, self.history)[:4]:
                try:
                    async with asyncio.timeout(32):
                        data, name = await self.lookup(query, None, self.generation)
                    actual = name.split(" · ", 1)[-1]
                    if track_key(actual) not in recent:
                        break
                except (PlayerNotice, asyncio.TimeoutError, OSError):
                    continue
            else:
                raise PlayerNotice("Providers unavailable")
            async with self.lock:
                if task is not self.pending_auto or self.tracks or self.searching:
                    return
                source = "SoundCloud" if name.startswith("SoundCloud · ") else "YouTube"
                if name.startswith("YouTube Relay · "):
                    source = "YouTube Relay"
                name = name.removeprefix(source + " · ")
                if name.startswith("Saved · "):
                    source, name = name.split(" · ", 1)
                name, path = await self.encode(data, name)
                self.details[path] = (duration(path), source, "Aviku · Autoplay")
                self.tracks.append((name, path))
                await self.play(chat)
        except Exception as exc:
            print("Autoplay:", type(exc).__name__)
            async with self.lock:
                if task is self.pending_auto:
                    await self.clear(chat)
                self.auto_note = "Music unavailable right now. Try /play again shortly."
        finally:
            if self.pending_auto is task:
                self.pending_auto = None

    def cancel_loading(self):
        if self.loading:
            self.loading.cancel()
            self.loading = None

    async def resolve_next(self, chat, query, request):
        task = asyncio.current_task()
        try:
            async with asyncio.timeout(60):
                data, title = await self.lookup(query, None, self.generation)
            async with self.lock:
                if self.loading is not task:
                    return
                name, path = await self.encode(data, title)
                source = "YouTube"
                if name.startswith(("SoundCloud · ", "Saved · ", "YouTube Relay · ")):
                    source, name = name.split(" · ", 1)
                self.details[path] = (duration(path), source, request.requester)
                self.tracks[0] = (name, path)
                await self.play(chat)
                self.loading = None
        except Exception as exc:
            print("Queued track:", type(exc).__name__)
            async with self.lock:
                if self.loading is not task:
                    return
                self.loading = None
                try:
                    await self.advance(chat)
                except Exception:
                    await self.clear(chat)
                if not self.tracks:
                    self.auto_note = "Couldn't play the queued track. Try /play again."

    async def advance(self, chat, natural=False):
        self.cancel_loading()
        if natural and self.loop:
            return await self.play(chat)
        if len(self.tracks) == 1:
            if natural and self.autoplay and not self.searching:
                title, path = self.tracks.pop()
                self.details.pop(path, None)
                path.unlink(missing_ok=True)
                self.radio_lang = radio_language(title)
                self.pending_auto = asyncio.create_task(self.continue_radio(chat, title))
                return
            return await self.clear(chat)
        _, old = self.tracks.pop(0)
        if not isinstance(old, Request):
            self.details.pop(old, None)
            old.unlink(missing_ok=True)
        query, item = self.tracks[0]
        if isinstance(item, Request):
            self.paused = False
            self.loading = asyncio.create_task(self.resolve_next(chat, query, item))
        else:
            await self.play(chat)

    async def lookup(self, query, event, generation):
        saved = self.saved_path(query)
        if saved.is_file():
            return await asyncio.to_thread(saved.read_bytes), "Saved · " + query.title()
        key = " ".join(query.casefold().split())
        now = time.monotonic()
        self.song_cache = {k: v for k, v in self.song_cache.items() if v[0] > now}
        if key in self.song_cache:
            _, data, name = self.song_cache[key]
            return data, name
        data, name = await self.find_song(query, event, generation)
        if self.user and generation == self.generation and not name.startswith("SoundCloud · "):
            # Per-player memory only. Bound the total compressed audio to 20 MB.
            while self.song_cache and sum(len(v[1]) for v in self.song_cache.values()) + len(data) > 20_000_000:
                self.song_cache.pop(next(iter(self.song_cache)))
            if 0 < len(data) <= 20_000_000:
                self.song_cache[key] = (time.monotonic() + 1800, data, name)
        return data, name

    async def relay_audio(self, query, generation):
        # The private Telegram Serverless handler accepts only /audio VIDEO_ID.
        relay = await self.user.get_entity("AvikuMusicRelayBot")
        if not relay.bot or relay.id != 8671727457:
            return
        attempted = set()
        async for row in flat_titles(artist_first(query), 6):
            vid = row.get("id", "")
            title = row.get("title") or ""
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) or not title:
                continue
            tokens = words(query) - {"by", "official", "video", "music", "audio"}
            if not tokens or not tokens <= (words(title) | words(row.get("uploader") or "")):
                continue
            if (words(title) & {"remix", "cover", "slowed", "karaoke", "sped", "live"}) - words(query):
                continue
            if vid in attempted:
                continue
            if len(attempted) >= 2 or generation != self.generation:
                return
            attempted.add(vid)
            async with self.user.conversation(relay, timeout=12) as conv:
                sent = await conv.send_message("/audio " + vid)
                reply = await conv.get_reply(sent)
                if reply.sender_id == relay.id and reply.raw_text.startswith("Unavailable "):
                    print("Relay unavailable:", reply.raw_text.split()[1][:16])
                    continue
                if (reply.sender_id != relay.id or reply.raw_text != vid or not reply.audio
                        or reply.file.mime_type != "audio/mp4"
                        or not 0 < (reply.file.size or 0) <= 20_000_000
                        or generation != self.generation):
                    return
                data = await reply.download_media(bytes)
                if data and len(data) == reply.file.size and data[4:8] == b"ftyp":
                    return data, "YouTube Relay · " + title[:150]
                return

    async def find_song(self, query, event, generation):
        query = valid_query(query)
        if self.user and os.getenv("AVIKU_RELAY", "1") == "1":
            if event:
                await event.reply("🩷  Searching YouTube via Telegram…", parse_mode=None)
            try:
                async with asyncio.timeout(20):
                    result = await self.relay_audio(query, generation)
                    if result:
                        return result
            except Exception as exc:
                print("Music relay:", type(exc).__name__)
            if generation != self.generation:
                raise PlayerNotice("Search cancelled.")
        cookies = dedicated_cookies()
        if cookies and time.monotonic() >= self.auth_retry_at:
            try:
                return await youtube(query)
            except SignInRequired as exc:
                if generation != self.generation:
                    raise PlayerNotice("Search cancelled.")
                if "sign-in" in str(exc):
                    try:
                        return await youtube(query, cookies=cookies)
                    except (PlayerNotice, OSError):
                        self.auth_retry_at = time.monotonic() + 900
            except PlayerNotice:
                pass
            if generation != self.generation:
                raise PlayerNotice("Search cancelled.")
            return await soundcloud(query)
        if time.monotonic() < self.retry_youtube:
            if event:
                await event.reply("🩷  Searching SoundCloud…", parse_mode=None)
            try:
                return await soundcloud(query)
            except PlayerNotice:
                if generation != self.generation:
                    raise PlayerNotice("Search cancelled.")
                return await youtube(query)

        if event:
            await event.reply("🩷  Searching for a full track…", parse_mode=None)
        # Avoid two simultaneous downloaders competing with voice playback.
        if self.tracks and not self.loading:
            try:
                async with asyncio.timeout(12):
                    return await youtube(query)
            except (PlayerNotice, asyncio.TimeoutError) as exc:
                if isinstance(exc, SignInRequired):
                    self.retry_youtube = time.monotonic() + 900
                if generation != self.generation:
                    raise PlayerNotice("Search cancelled.")
                return await soundcloud(query)
        yt = asyncio.create_task(youtube(query))
        tasks = [yt]
        try:
            # Give direct YouTube time to finish before trying another provider.
            done, _ = await asyncio.wait(tasks, timeout=12 if self.user else 1.5)
            pending = set(tasks)
            while pending:
                if generation != self.generation:
                    raise PlayerNotice("Search cancelled.")
                for task in tasks:
                    if task not in done:
                        continue
                    pending.remove(task)
                    try:
                        return task.result()
                    except PlayerNotice as exc:
                        if task is yt and isinstance(exc, SignInRequired):
                            self.retry_youtube = time.monotonic() + 900
                        if len(tasks) == 2 and not pending:
                            raise
                if len(tasks) == 1:
                    tasks.append(asyncio.create_task(soundcloud(query)))
                    pending.add(tasks[-1])
                done, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def control(self, chat, action, event):
        found = None
        if action in ("autoplay", "end", "play", "skip"):
            async with self.lock:
                if action == "autoplay":
                    self.autoplay = not self.autoplay
                if self.pending_auto:
                    self.cancel_auto()
                    await self.clear(chat)
                    if action in ("end", "skip"):
                        return
                if action == "autoplay":
                    return
        if action == "end":
            self.generation += 1
            if not self.tracks and self.searching:
                return
        if action == "play":
            words = (getattr(event, "raw_text", "") or "").split(maxsplit=1)
            sender = await event.get_sender() if hasattr(event, "get_sender") else None
            requester = " ".join((getattr(sender, "first_name", None) or "Member").split())[:32]
            if len(words) == 2:
                query = valid_query(words[1])
                async with self.lock:
                    if len(self.tracks) >= 8:
                        raise PlayerNotice("Queue full. Skip a track first.")
                    if self.tracks:
                        self.tracks.append((query, Request(requester)))
                        return
            if self.searching:
                raise PlayerNotice("A music search is already in progress.")
            if len(words) == 2:
                if len(self.tracks) >= 8:
                    raise PlayerNotice("Queue full. Skip a track first.")
                generation = self.generation
                self.searching = True
                try:
                    found = await self.lookup(query, event, generation)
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
                if found and name.startswith(("SoundCloud · ", "Saved · ", "YouTube Relay · ")):
                    source, name = name.split(" · ", 1)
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
            elif self.loading and action in ("pause", "resume"):
                raise PlayerNotice("Please wait for the track to start.")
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
        await event.reply("Saved for the music group. Use /play " + name, parse_mode=None)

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
            if action != "queue" and (player.tracks or player.pending_auto):
                player.refresh = asyncio.create_task(player.update_panel(bot, chat, mid))

    @bot.on(command(pattern=r"^/(music|queue|play|pause|resume|skip|end|loop|autoplay|shuffle)(?:@\w+)?(?:\s+.*)?$"))
    async def music_command(event):
        await handle(event, event.pattern_match.group(1).lower())

    @bot.on(events.CallbackQuery(data=re.compile(br"^vc:(pause|resume|skip|end|queue|music|loop|autoplay|shuffle|panel|close)$")))
    async def music_button(event):
        action = event.data.decode().split(":")[1]
        if action == "music":
            await event.answer()
            return await handle(event, action)
        await handle(event, action, True)

    async def start():
        await player.connect(api_id, api_hash)
    return start

