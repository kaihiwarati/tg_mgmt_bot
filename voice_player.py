"""Voice playback for authorized Telegram groups."""
import asyncio
import csv
from urllib.parse import parse_qs, urlsplit
import io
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
GUIDE = ("Start a voice chat. Use /play with a song or YouTube playlist link.\n"
         "Reply to audio or a Spotify CSV/JSON export with /play.\n"
         "For multiple playlists, reply with /play spotify Playlist Name.\n\n"
         "/music · /queue · /pause · /resume · /skip · /autoplay · /end\n"
         "Members can /play. Admins control playback. 8 regular queue slots, "
         "up to 100 with playlist import. 20 MB and 15 minutes per track.")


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
    video_id: str = ""
    imported: bool = False


def playlist_url(value):
    if "://" not in value:
        return None
    try:
        link = urlsplit(value)
        ids = parse_qs(link.query, max_num_fields=40).get("list", [])
    except ValueError:
        raise PlayerNotice("Invalid playlist link.") from None
    if link.hostname == "open.spotify.com":
        raise PlayerNotice("Reply to your Spotify playlist CSV or JSON export with /play.")
    if (link.scheme != "https" or link.netloc.lower() not in {
            "youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com", "youtu.be"}
            or len(ids) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{10,100}", ids[0])):
        raise PlayerNotice("Use an HTTPS YouTube playlist link with a list ID.")
    return "https://www.youtube.com/playlist?list=" + ids[0]


async def youtube_playlist(url):
    raw, _ = await run_search("--yes-playlist", "--flat-playlist", "--playlist-end", "100",
                              "--dump-json", "--", url, timeout=20)
    for line in raw.splitlines():
        try:
            row = json.loads(line)
            vid = row.get("id")
            title = " ".join(row.get("title", "").split())[:150]
            if (title and title.strip("[]").lower() not in ("private video", "deleted video")
                    and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid)
                    and row.get("availability") not in ("private", "premium_only", "subscriber_only")
                    and not row.get("is_live") and float(row.get("duration") or 0) <= 900):
                yield title, vid
        except (ValueError, AttributeError, TypeError):
            continue


def spotify_tracks(data, filename, selection=""):
    try:
        text = data.decode("utf-8-sig")
        if filename.lower().endswith(".json"):
            doc = json.loads(text)
            lists = doc.get("playlists", [doc]) if isinstance(doc, dict) else doc
            if selection:
                lists = [p for p in lists if p.get("name", "").casefold() == selection.casefold()]
            if len(lists) != 1:
                raise PlayerNotice("Choose one playlist with /play spotify Playlist Name.")
            rows = (item.get("track") or {} for item in lists[0]["items"])
        else:
            header = text.splitlines()[0]
            rows = csv.DictReader(io.StringIO(text), delimiter=max(",;\t", key=header.count))
        tracks = []
        for row in rows:
            fields = {re.sub("[^a-z]", "", k.lower()): v.strip() for k, v in row.items()
                      if k and isinstance(v, str)}
            title = fields.get("trackname") or fields.get("track") or fields.get("title") or fields.get("name")
            artist = fields.get("artistnames") or fields.get("artistname") or fields.get("artists") or fields.get("artist")
            if title and artist:
                query = " ".join((artist.split(";")[0] + " - " + title).split())
                if "://" not in query and "\0" not in query and len(query) <= 150:
                    tracks.append((query, ""))
            if len(tracks) == 100:
                break
        return tracks
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, RecursionError, csv.Error):
        raise PlayerNotice("Use Spotify playlist JSON or UTF-8 CSV with track and artist columns.") from None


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


class AudioData(bytes):
    def __new__(cls, data, video_id):
        blob = super().__new__(cls, data)
        blob.video_id = video_id
        return blob


async def download(source, selector, minimum, timeout):
    with tempfile.TemporaryDirectory(prefix="aviku-search-") as tmp:
        output = Path(tmp) / "track"
        result, errors = await run_search(
            "--max-downloads", "1", "--max-filesize", "20000000",
            "--match-filter", f"duration > {minimum} & duration <= 900 & !is_live",
            "-f", selector, "--abort-on-unavailable-fragments", "--fragment-retries", "1",
            "--no-simulate", "--print", "after_move:%(id)s\t%(title)s", "--fixup", "never",
            "-o", str(output), "--", source, timeout=timeout)
        if not result.strip() or not output.is_file() or not 0 < output.stat().st_size <= 20_000_000:
            return None, youtube_error(errors)
        data = await asyncio.to_thread(output.read_bytes)
        video_id, sep, title = result.decode("utf8", "replace").strip().partition("\t")
        if sep and re.fullmatch(r"[\w-]{11}", video_id, re.ASCII):
            data = AudioData(data, video_id)
        return data, title if sep else video_id


class SignInRequired(PlayerNotice):
    pass


async def youtube(query, video_id=""):
    source = "ytsearch3:" + valid_query(query)
    if video_id:
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise PlayerNotice("Invalid YouTube video ID.")
        source = "https://www.youtube.com/watch?v=" + video_id
    try:
        data, title = await download(source,
            "bestaudio[protocol=https][ext=webm][filesize<=?20000000]/bestaudio[protocol=https][ext=m4a][filesize<=?20000000]/bestaudio[protocol=https][filesize<=?20000000]", 0, 18)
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


def clip_pcm(source, target, seconds):
    with source.open("rb") as src, target.open("xb") as dst:
        src.seek(seconds * 96000)
        shutil.copyfileobj(src, dst, 512 * 1024)


def photo_file(cover):
    if isinstance(cover, bytes):
        image = io.BytesIO(cover)
        image.name = "aviku.jpg"
        return image
    return cover


async def waveform(path):
    # A local cover for uploads and tracks without a YouTube thumbnail.
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-v", "error", "-threads", "1", "-f", "s16le", "-ar", "48000",
        "-ac", "1", "-t", "24", "-i", str(path), "-filter_complex",
        "showwavespic=s=640x228:colors=0xff66ac:scale=sqrt,format=rgb24,pad=640:360:0:66:black",
        "-frames:v", "1", "-threads", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        image, _ = await asyncio.wait_for(proc.communicate(), 5)
        return image if proc.returncode == 0 and image else None
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def zefron_download(session, vid, key):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        return
    import aiohttp
    params = {"url": vid, "type": "audio", "api_key": key}
    timeout = aiohttp.ClientTimeout(total=12, connect=4, sock_read=6)
    for attempt in range(3):
        try:
            async with session.get("https://yt.zefronapi.me/download", params=params,
                                   timeout=timeout, allow_redirects=False) as response:
                if response.status == 200:
                    return await _read_zefron_audio(response, vid)
                if response.status not in (408, 500, 502, 503, 504):
                    return
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
        if attempt < 2:
            await asyncio.sleep(0.5 * (attempt + 1))


async def _read_zefron_audio(response, vid):
    if not response.content_type.startswith(("audio/", "video/", "application/octet-stream")):
        return
    if (response.content_length or 0) > 20_000_000:
        return
    data = bytearray()
    async for chunk in response.content.iter_chunked(65536):
        if len(data) + len(chunk) > 20_000_000:
            return
        data.extend(chunk)
    if len(data) < 10240 or (response.content_length and len(data) != response.content_length):
        return
    if (data[4:8] == b"ftyp" or data.startswith((b"ID3", b"OggS", b"fLaC", b"RIFF",
            bytes.fromhex("1a45dfa3"))) or (data[0] == 255 and data[1] & 224 == 224)):
        return AudioData(data, vid)


class Player:
    def __init__(self, chat=None):
        self.calls = self.user = None
        self.chat = str(chat) if chat is not None else os.getenv("MUSIC_CHAT_ID", "-1005981817502").strip()
        self.lock = asyncio.Lock()
        self.tracks = []
        self.paused = False
        self.folder = None
        self.searching = False
        self.generation = 0
        self.loop = False
        self.started = self.paused_at = 0
        self.details = {}
        self.covers = {}
        self.slice_path = None
        self.skip_note = ""
        self.refresh = None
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

    async def connect(self, api_id, api_hash, players):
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
            await self.user.get_dialogs()
            calls = PyTgCalls(self.user)
            @calls.on_update(filters.stream_end())
            async def ended(_, update):
                target = players.get(update.chat_id)
                if not target or not target.tracks:
                    return
                first = target.tracks[0]
                async with target.lock:
                    if target.tracks and target.tracks[0] is first and not target.loading:
                        try:
                            await target.advance(update.chat_id, natural=True)
                        except Exception:
                            await target.clear(update.chat_id)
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
            if str(chat) != self.chat or not self.calls:
                return TITLE + "\n\n" + status, [close]
            if self.pending_auto:
                status = "Autoplay · Finding a popular " + self.radio_lang + " song…"
                return TITLE + "\n\n" + self.skip_note + "\n🩷 " + status, [[Button.inline("Stop", b"vc:end")], close]
            elif self.auto_note:
                status = self.auto_note
            return TITLE + "\n\n🎵 " + status + "\n" + GUIDE, [[Button.inline("Refresh", b"vc:panel")], self.auto_row(), close]
        name, path = self.tracks[0]
        total, source, requester = self.details.get(path, (0, "Telegram", "Member"))
        if source == "YouTube (Zefron)":
            source = "YouTube"
        count = len(self.tracks) - 1
        if queue:
            lines = ["🎶  " + lettering("Play Queue"), "", ("⌛ " if self.loading else "▶  ") + name]
            lines.extend(f"{i}. {title[:35]}" for i, (title, _) in enumerate(self.tracks[1:9], 1))
            if count > 8:
                lines.append(f"… and {count - 8} more")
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
        loop = "on" if self.loop else "off"
        progress = f"{clock(elapsed)} {bar} {clock(total) if total else '—'}"
        text = (f"🖤  {lettering('Now Playing' if not self.paused else 'Paused')}  🩷\n\n"
                f"🎶 {name}\n{source}  ·  {clock(total) if total else '—'}\n"
                f"Requested by: {requester}")
        if self.skip_note:
            text += "\n" + self.skip_note
        if count:
            text += "\n🩷 Up next · " + self.tracks[1][0][:100]
        toggle = ("Resume", b"vc:resume") if self.paused else ("Pause", b"vc:pause")
        from telethon import Button as Native
        return text, [[Native.inline(progress, b"vc:panel")],
                      [Native.inline("−20s", b"vc:back"), Button.inline(*toggle), Native.inline("+20s", b"vc:forward")],
                      [Button.inline("Loop " + loop, b"vc:loop"), Button.inline("Skip", b"vc:skip"), Button.inline("Stop", b"vc:end")],
                      self.auto_row(),
                      [Button.inline(f"Queue ({count})", b"vc:queue"), Button.inline("Shuffle", b"vc:shuffle"), close[0]]]

    def cover(self, chat):
        if str(chat) == self.chat and self.tracks:
            return self.covers.get(self.tracks[0][1])

    async def edit_panel(self, bot, chat, mid, queue=False, artwork=False):
        text, keys = self.panel(chat, queue)
        args = dict(buttons=keys, parse_mode=None)
        cover = self.cover(chat)
        if artwork and cover and not queue:
            try:
                await bot.edit_message(chat, mid, text, file=photo_file(cover), **args)
                return
            except Exception as exc:
                print("Music cover:", type(exc).__name__)
        await bot.edit_message(chat, mid, text, **args)

    async def update_panel(self, bot, chat, mid):
        from telethon.errors import MessageNotModifiedError
        cover = self.cover(chat)
        while True:
            await asyncio.sleep(3 if self.pending_auto or self.loading else 9)
            next_cover = self.cover(chat)
            try:
                await self.edit_panel(bot, chat, mid, artwork=cover != next_cover)
                cover = next_cover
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
        if not archive and getattr(data, "video_id", None):
            self.covers[path] = f"https://i.ytimg.com/vi/{data.video_id}/hqdefault.jpg"
        elif not archive:
            try:
                self.covers[path] = await waveform(path)
            except (OSError, asyncio.TimeoutError):
                pass
        title = " ".join(title.split())[:100]
        return title, path

    async def start_pcm(self, chat, path):
        from ntgcalls import MediaSource
        from pytgcalls.types import GroupCallConfig
        from pytgcalls.types.raw import AudioParameters, AudioStream, Stream
        stream = Stream(microphone=AudioStream(
            MediaSource.FILE, str(path), AudioParameters(48000, 1)))
        await self.calls.play(chat, stream, config=GroupCallConfig(auto_start=False))
        if self.slice_path:
            self.slice_path.unlink(missing_ok=True)
            self.slice_path = None

    async def seek(self, chat, delta):
        _, path = self.tracks[0]
        total = duration(path)
        if total < 2:
            raise PlayerNotice("Seeking is unavailable for this track.")
        now = self.paused_at if self.paused else time.monotonic()
        target = max(0, min(total - 1, int(now - self.started) + delta))
        part = path.with_name(os.urandom(12).hex() + ".pcm")
        try:
            if target:
                await asyncio.to_thread(clip_pcm, path, part, target)
            await self.start_pcm(chat, part if target else path)
        except Exception:
            part.unlink(missing_ok=True)
            raise
        self.slice_path = part if target else None
        self.tracks[0] = (self.tracks[0][0], path)
        self.started = time.monotonic() - target
        if self.paused:
            self.paused = False
            await self.calls.pause(chat)
            self.paused_at = self.started + target
            self.paused = True

    async def play(self, chat):
        await self.start_pcm(chat, self.tracks[0][1])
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
        self.covers.clear()
        self.slice_path = None
        self.skip_note = ""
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
                raise PlayerNotice("YouTube unavailable")
            async with self.lock:
                if task is not self.pending_auto or self.tracks or self.searching:
                    return
                source = "YouTube"
                if name.startswith(("YouTube Relay · ", "YouTube (Zefron) · ")):
                    source = name.split(" · ", 1)[0]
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
                if request.imported:
                    data, title = await self.find_song(query, None, self.generation, request.video_id)
                else:
                    data, title = await self.lookup(query, None, self.generation)
            async with self.lock:
                if self.loading is not task:
                    return
                name, path = await self.encode(data, title)
                source = "YouTube"
                if name.startswith(("Saved · ", "YouTube Relay · ", "YouTube (Zefron) · ")):
                    source, name = name.split(" · ", 1)
                self.details[path] = (duration(path), source, request.requester)
                self.tracks[0] = (name, path)
                try:
                    await self.play(chat)
                except Exception:
                    self.loading = None
                    await self.clear(chat)
                    self.auto_note = "Playback failed. Check the voice chat and Miku’s permissions."
                    return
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

    async def advance(self, chat, natural=False, skipped=False):
        self.cancel_loading()
        if not skipped:
            self.skip_note = ""
        if natural and self.loop:
            return await self.play(chat)
        if len(self.tracks) == 1:
            if (natural or skipped) and self.autoplay and not self.searching and not isinstance(self.tracks[0][1], Request):
                title, path = self.tracks.pop()
                self.details.pop(path, None)
                self.covers.pop(path, None)
                path.unlink(missing_ok=True)
                self.radio_lang = radio_language(title)
                self.pending_auto = asyncio.create_task(self.continue_radio(chat, title))
                return
            return await self.clear(chat)
        _, old = self.tracks.pop(0)
        if not isinstance(old, Request):
            self.details.pop(old, None)
            self.covers.pop(old, None)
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
        return await self.find_song(query, event, generation)

    async def relay_audio(self, query, generation, video_id=""):
        # The private Telegram Serverless handler accepts only /audio VIDEO_ID.
        relay = await self.user.get_entity("AvikuMusicRelayBot")
        if not relay.bot or relay.id != 8671727457:
            return
        async for vid, title in self.candidates(query, generation, video_id):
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
                    return AudioData(data, vid), "YouTube Relay · " + title[:150]
                return

    async def candidates(self, query, generation, video_id=""):
        if video_id:
            if generation == self.generation:
                yield video_id, query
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
            yield vid, title

    async def find_song(self, query, event, generation, video_id=""):
        query = valid_query(query)
        key = os.getenv("ZEFRON_API_KEY", "").strip()
        if key:
            try:
                import aiohttp
                async with asyncio.timeout(18), aiohttp.ClientSession() as session:
                    async for vid, title in self.candidates(query, generation, video_id):
                        data = await zefron_download(session, vid, key)
                        if data and generation == self.generation:
                            return data, "YouTube (Zefron) · " + title[:150]
                        break
            except Exception as exc:
                print("Zefron unavailable:", type(exc).__name__)
            if generation != self.generation:
                raise PlayerNotice("Search cancelled.")
        if self.user and os.getenv("AVIKU_RELAY", "1") == "1":
            if event:
                await event.reply("🩷  Searching YouTube via Telegram…", parse_mode=None)
            try:
                async with asyncio.timeout(20):
                    result = await self.relay_audio(query, generation, video_id)
                    if result:
                        return result
            except Exception as exc:
                print("Music relay:", type(exc).__name__)
            if generation != self.generation:
                raise PlayerNotice("Search cancelled.")
        if event:
            await event.reply("🩷  Searching YouTube…", parse_mode=None)
        try:
            result = await youtube(query, video_id) if video_id else await youtube(query)
        except asyncio.TimeoutError:
            raise PlayerNotice("YouTube timed out.") from None
        if generation != self.generation:
            raise PlayerNotice("Search cancelled.")
        return result

    async def import_playlist(self, chat, requester, url, document, selection, generation):
        if self.searching:
            raise PlayerNotice("A music search is already in progress.")
        self.searching = True
        try:
            if url:
                entries = [item async for item in youtube_playlist(url)]
            else:
                if not 0 < (document.file.size or 0) <= 5_000_000:
                    raise PlayerNotice("Choose a playlist export up to 5 MB.")
                data = await asyncio.wait_for(document.download_media(file=bytes), 25)
                entries = await asyncio.to_thread(spotify_tracks, data, document.file.name, selection)
            if not entries:
                raise PlayerNotice("No playable tracks found. Check playlist visibility or export columns.")
            async with self.lock:
                if generation != self.generation:
                    raise PlayerNotice("Import cancelled.")
                available = 100 - len(self.tracks)
                if available <= 0:
                    raise PlayerNotice("Queue full. Skip a track first.")
                idle = not self.tracks
                self.tracks.extend((title, Request(requester, vid, True))
                                   for title, vid in entries[:available])
                if idle:
                    self.paused = False
                    self.loading = asyncio.create_task(self.resolve_next(chat, *self.tracks[0]))
        except asyncio.TimeoutError:
            raise PlayerNotice("Playlist import timed out. Please retry.") from None
        finally:
            self.searching = False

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
            generation = self.generation
            words = (getattr(event, "raw_text", "") or "").split(maxsplit=1)
            sender = await event.get_sender() if hasattr(event, "get_sender") else None
            requester = " ".join((getattr(sender, "first_name", None) or "Member").split())[:32]
            arg = words[1].strip() if len(words) == 2 else ""
            url = playlist_url(arg)
            if url:
                return await self.import_playlist(chat, requester, url, None, "", generation)
            if not arg or arg.lower().startswith("spotify "):
                doc = getattr(event, "message", None)
                if not getattr(doc, "file", None) and hasattr(event, "get_reply_message"):
                    doc = await event.get_reply_message()
                filename = getattr(getattr(doc, "file", None), "name", "") or ""
                if filename.lower().endswith((".csv", ".json")):
                    return await self.import_playlist(chat, requester, None, doc, arg[8:].strip(), generation)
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
                    found = await self.lookup(query, None, generation)
                finally:
                    self.searching = False
        async with self.lock:
            if action == "play":
                if found and self.generation != generation:
                    raise PlayerNotice("Search cancelled.")
                if len(self.tracks) >= 8:
                    raise PlayerNotice("Queue full. Skip a track first.")
                track = await self.encode(*found) if found else await self.prepare(doc)
                name, path = track
                source = "YouTube" if found else "Telegram"
                if found and name.startswith(("Saved · ", "YouTube Relay · ", "YouTube (Zefron) · ")):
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
                    sender = await event.get_sender() if hasattr(event, "get_sender") else None
                    who = " ".join((getattr(sender, "first_name", None) or "Admin").split())[:30]
                    self.skip_note = "⏭ Skipped by " + who
                    await self.advance(chat, skipped=True)
                except Exception:
                    await self.clear(chat)
                    raise
            elif self.loading and action in ("pause", "resume", "back", "forward"):
                raise PlayerNotice("Please wait for the track to start.")
            elif action in ("back", "forward"):
                await self.seek(chat, -20 if action == "back" else 20)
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


async def animate_search(message, query):
    frames = ("▂ ▅ █ ▅ ▂", "▅ █ ▃ ▂ ▅", "█ ▃ ▂ ▅ █", "▃ ▂ ▅ █ ▃")
    for i in range(15):
        await asyncio.sleep(2.5)
        try:
            await message.edit(f"🖤  {lettering('Finding your song')}\n\n{query}\n🩷  {frames[i % 4]}",
                               parse_mode=None)
        except Exception:
            return


def register(bot, command, is_admin, api_id, api_hash, db, owners):
    player = Player()
    home = int(player.chat)
    players = {home: player}
    primary = player
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS music_access(chat INTEGER PRIMARY KEY, enabled INTEGER)")
        db.execute("INSERT OR IGNORE INTO music_access VALUES (?, 1)", (home,))

    def enabled(chat):
        return bool(db.execute("SELECT 1 FROM music_access WHERE chat=? AND enabled=1", (chat,)).fetchone())

    @bot.on(command(pattern=r"^/(auth|deauth)(?:@\w+)?\s*$"))
    async def authorize(event):
        chat = event.chat_id
        if not event.is_group:
            return await event.reply("Use this command in the group you want to manage.")
        owner = event.sender_id in owners
        if not owners and event.sender_id and event.sender_id > 0:
            try:
                owner = (await bot.get_permissions(home, event.sender_id)).is_creator
            except Exception:
                owner = False
        if not owner:
            return await event.reply("Only Aviku’s owner can change music access.")
        allow = event.pattern_match.group(1).lower() == "auth"
        with db:
            db.execute("INSERT OR REPLACE INTO music_access VALUES (?, ?)", (chat, int(allow)))
        if not allow:
            target = players.get(chat)
            if target:
                async with target.lock:
                    target.generation += 1
                    target.cancel_auto()
                    if target.refresh:
                        target.refresh.cancel()
                    if target.calls:
                        await target.clear(chat)
            return await event.reply("🖤 Music disabled in this group.")
        await event.reply("🩷 Music enabled here. Everyone can use /play.\n"
                          "Make sure Miku is a member and a voice chat is open.")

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
        loading_card = animation = None
        async def notice(text):
            if button:
                return await event.answer(text, alert=True)
            if loading_card:
                return await loading_card.edit(text, parse_mode=None)
            return await event.reply(text, parse_mode=None)
        if action == "close":
            if chat < 0 and not await is_admin(chat, event.sender_id):
                return await notice("Only admins can close this panel.")
            await event.answer("Panel closed")
            return await event.delete()
        if not chat or chat >= 0 or not enabled(chat):
            return await notice("Music is disabled here. Aviku’s owner can use /auth in the group.")
        if chat not in players:
            players[chat] = Player(chat)
        player = players[chat]
        player.calls, player.user = primary.calls, primary.user
        if action not in ("music", "queue", "panel"):
            if str(chat) != player.chat or not player.calls:
                return await notice("Voice player offline here. See /music.")
            if action != "play" and not await is_admin(chat, event.sender_id):
                return await notice("Only group admins can control the voice player.")
            if action == "play" and not player.tracks and not player.searching:
                try:
                    await player.user.get_input_entity(chat)
                except ValueError:
                    if not any(d.id == chat for d in await player.user.get_dialogs()):
                        return await notice("Add Miku to this group and start a voice chat, then retry /play.")
                if not enabled(chat):
                    return await notice("Music disabled in this group.")
                parts = event.raw_text.split(maxsplit=1)
                if len(parts) == 2:
                    query = ("YouTube playlist" if "://" in parts[1] else " ".join(parts[1].split())[:150])
                    loading_card = await event.reply(
                        f"🖤  {lettering('Finding your song')}\n\n{query}\n🩷  ▃ ▂ ▅ █ ▃",
                        parse_mode=None, link_preview=False)
                    animation = asyncio.create_task(animate_search(loading_card, query))
            try:
                try:
                    if not enabled(chat):
                        return await notice("Music disabled in this group.")
                    await player.control(chat, action, event)
                finally:
                    if animation:
                        animation.cancel()
                        await asyncio.gather(animation, return_exceptions=True)
            except PlayerNotice as exc:
                return await notice(str(exc))
            except Exception as exc:
                print("Voice playback:", type(exc).__name__)
                return await notice("Playback failed. Check the voice chat and the player's speaking permissions.")
        text, buttons = player.panel(chat, queue=action == "queue")
        if str(chat) == player.chat and player.refresh and (action != "queue" or button):
            player.refresh.cancel()
        if button or loading_card:
            if button:
                await event.answer("Skipped" if action == "skip" else None)
            from telethon.errors import MessageNotModifiedError
            mid = event.message_id if button else loading_card.id
            try:
                await player.edit_panel(bot, chat, mid, queue=action == "queue",
                                        artwork=bool(loading_card) or action == "skip")
            except MessageNotModifiedError:
                pass
        else:
            cover = player.cover(chat) if action != "queue" else None
            try:
                card = await event.reply(text, buttons=buttons, parse_mode=None, file=photo_file(cover))
            except Exception:
                if not cover:
                    raise
                card = await event.reply(text, buttons=buttons, parse_mode=None)
            mid = card.id
        if str(chat) == player.chat and (action != "queue" or button):
            if action != "queue" and (player.tracks or player.pending_auto):
                player.refresh = asyncio.create_task(player.update_panel(bot, chat, mid))

    @bot.on(command(pattern=r"^/(music|queue|play|pause|resume|skip|end|loop|autoplay|shuffle)(?:@\w+)?(?:\s+.*)?$"))
    async def music_command(event):
        await handle(event, event.pattern_match.group(1).lower())

    @bot.on(events.CallbackQuery(data=re.compile(br"^vc:(pause|resume|skip|end|queue|music|loop|autoplay|shuffle|panel|close|back|forward)$")))
    async def music_button(event):
        action = event.data.decode().split(":")[1]
        if action == "music":
            await event.answer()
            return await handle(event, action)
        await handle(event, action, True)

    async def start():
        await player.connect(api_id, api_hash, players)
    return start
