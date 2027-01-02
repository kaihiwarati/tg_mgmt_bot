"""Local, bounded visual moderation. No external inference services."""
import asyncio
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

MAX_BYTES = 20_000_000
EXPLICIT = {"FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED",
            "ANUS_EXPOSED", "FEMALE_BREAST_EXPOSED", "BUTTOCKS_EXPOSED"}
_worker = asyncio.Semaphore(1)
_notice_at = {}
_last_scan = {}
_last_removal = {}


def timing_status(chat):
    lines = []
    if chat in _last_scan:
        lines.append(f"Last scan (including wait and download) · {_last_scan[chat]:.2f}s")
    if chat in _last_removal:
        lines.append(f"Last removal (including scan) · {_last_removal[chat]:.2f}s")
    return "\n".join(lines) or "No completed scans since startup."


@lru_cache(maxsize=1)
def detector():
    from nudenet import NudeDetector
    return NudeDetector()


async def warm_up():
    def prime():
        import numpy as np
        detector().detect(np.zeros((320, 320, 3), dtype=np.uint8))

    # Serialize initialization with real scans so only one model is loaded.
    async with _worker:
        try:
            await asyncio.to_thread(prime)
        except Exception as exc:
            print("Media warmup unavailable:", type(exc).__name__)


def visual(msg):
    f = msg.file
    mime = (getattr(f, "mime_type", "") or "").lower()
    ext = Path(getattr(f, "name", "") or "").suffix.lower()
    return bool(msg.photo or msg.video or msg.gif or msg.sticker or
                mime.startswith(("image/", "video/")) or
                ext in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov",
                        ".mkv", ".webm", ".avi", ".avif", ".heic"})


def scan(data, duration, strict):
    import numpy as np
    # Keep the input seekable for videos with metadata at the end of the file.
    interval = max(0.5, float(duration or 0) / 12)
    with tempfile.TemporaryDirectory(prefix="aviku-scan-") as folder:
        path = Path(folder) / "media"
        path.write_bytes(data)
        frames = subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-filter_threads", "1",
            "-max_alloc", "67108864", "-protocol_whitelist", "file",
            "-format_whitelist", "image2,jpeg_pipe,png_pipe,webp_pipe,gif,apng,mov,matroska,webm,avi",
            "-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn",
            "-vf", f"select=isnan(prev_selected_t)+gte(t-prev_selected_t\\,{interval}),"
                   "scale=320:320:force_original_aspect_ratio=decrease,pad=320:320:(ow-iw)/2:(oh-ih)/2",
            "-fps_mode", "passthrough", "-frames:v", "12", "-pix_fmt", "bgr24", "-f", "rawvideo", "pipe:1"
        ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12, check=True).stdout
    if not frames or len(frames) % (320 * 320 * 3):
        return None
    for frame in np.frombuffer(frames, dtype=np.uint8).reshape(-1, 320, 320, 3):
        if any(hit["class"] in EXPLICIT and hit["score"] >= (0.50 if strict else 0.70)
               for hit in detector().detect(frame)):
            return True
    return False


async def inspect_media(msg, strict):
    f = msg.file
    if not f or not 0 < (f.size or 0) <= MAX_BYTES:
        return None
    try:
        await asyncio.wait_for(_worker.acquire(), 15)
        try:
            data = await asyncio.wait_for(msg.download_media(file=bytes), 25)
            if not data or len(data) > MAX_BYTES:
                return None
            return await asyncio.to_thread(scan, data, f.duration, strict)
        finally:
            _worker.release()
    except Exception as exc:
        print("Media scan unavailable:", type(exc).__name__)
        return None


async def notify(event, reason, text):
    key = (event.chat_id, reason)
    now = time.monotonic()
    if now < _notice_at.get(key, 0):
        return
    _notice_at[key] = now + 120
    try:
        await event.respond(text)
    except Exception as exc:
        print("Media guard notice:", type(exc).__name__)


async def moderate(event, mode_for):
    if not event.is_group or not visual(event.message):
        return False
    mode = mode_for(event.chat_id)
    if mode == "off":
        return False
    started = time.monotonic()
    result = await inspect_media(event.message, mode == "strict")
    if result is not None:
        _last_scan[event.chat_id] = time.monotonic() - started
    if mode_for(event.chat_id) != mode or result is False:
        return False
    if result is None and mode != "strict":
        await notify(event, "unscanned", "🛡 Aviku couldn't scan a media post. It was left in the group for admin review.")
        return False
    try:
        await event.delete()
        _last_removal[event.chat_id] = time.monotonic() - started
    except Exception as exc:
        print("Media removal failed:", type(exc).__name__)
        await notify(event, "permissions", "🛡 Couldn’t remove a flagged post. Admins, check Aviku’s Delete Messages permission.")
    else:
        reason = "possible nudity" if result else "strict mode couldn’t verify the file"
        await notify(event, "removed", "🛡 Media removed · " + reason + ".")
    return True
