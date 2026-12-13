"""Voice playback for one explicitly selected Telegram group."""
import asyncio
import os
import re
import tempfile
from pathlib import Path
from telethon import Button, TelegramClient, events
from telethon.sessions import StringSession

TITLE = "🎧  𝑨𝒗𝒊𝒌𝒖 𝑴𝒖𝒔𝒊𝒄  ✦"
GUIDE = ("Start a group voice chat. Reply to a Telegram audio file or voice note "
         "with /play.\n\n/music · /queue · /pause · /resume · /skip · /end\n"
         "Admins control playback. Up to 8 tracks, 20 MB and 15 minutes each.")


class PlayerNotice(Exception):
    pass


class Player:
    def __init__(self):
        self.calls = self.user = None
        self.chat = os.getenv("MUSIC_CHAT_ID", "-1005981817502").strip()
        self.lock = asyncio.Lock()
        self.tracks = []
        self.paused = False
        self.folder = None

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
                            await self.advance(update.chat_id)
                        except Exception:
                            await self.clear(update.chat_id)
            await calls.start()
            self.calls = calls
            print("Voice player ready")
        except Exception as exc:
            print("Voice player offline:", type(exc).__name__)
            if self.user:
                await self.user.disconnect()

    def panel(self, chat):
        if str(chat) != self.chat or not self.calls:
            return TITLE + "\n\n" + GUIDE + "\n\nPlayer offline in this chat.", None
        if not self.tracks:
            return TITLE + "\n\n" + GUIDE + "\n\nReady · Queue empty", None
        state = "Paused" if self.paused else "Now playing"
        lines = [TITLE, "", state + "  •  " + self.tracks[0][0]]
        lines.extend(f"{i}. {name}" for i, (name, _) in enumerate(self.tracks[1:], 1))
        switch = ("▶ Resume", b"vc:resume") if self.paused else ("⏸ Pause", b"vc:pause")
        return "\n".join(lines), [[Button.inline(*switch), Button.inline("⏭ Skip", b"vc:skip")],
                                  [Button.inline("♫ Queue", b"vc:queue"), Button.inline("⏹ End", b"vc:end")]]

    async def prepare(self, msg):
        if not msg or not (msg.audio or msg.voice):
            raise PlayerNotice("Reply to a Telegram audio file or voice note with /play.")
        f = msg.file
        if not 0 < (f.size or 0) <= 20_000_000 or not 0 < (f.duration or 0) <= 900:
            raise PlayerNotice("Choose audio up to 20 MB and 15 minutes.")
        if not self.folder:
            self.folder = tempfile.TemporaryDirectory(prefix="aviku-")
        path = Path(self.folder.name) / (os.urandom(12).hex() + ".ogg")
        data = await asyncio.wait_for(msg.download_media(file=bytes), 90)
        # Only decode audio containers from stdin. Never open user URLs or playlists.
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "pipe",
            "-format_whitelist", "mp3,ogg,mov,flac,wav,aac,matroska", "-i", "pipe:0",
            "-map", "0:a:0", "-vn", "-t", "900", "-c:a", "libopus", "-b:a", "96k",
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
        title = " ".join((f.title or f.name or "Voice note").split())[:65]
        return title, path

    async def play(self, chat):
        from pytgcalls.types import MediaStream, GroupCallConfig
        stream = MediaStream(self.tracks[0][1], video_flags=MediaStream.Flags.IGNORE)
        await self.calls.play(chat, stream, config=GroupCallConfig(auto_start=False))
        self.paused = False

    async def clear(self, chat):
        try:
            await self.calls.leave_call(chat)
        except Exception as exc:
            print("Voice leave:", type(exc).__name__)
        self.tracks.clear()
        self.paused = False
        if self.folder:
            self.folder.cleanup()
            self.folder = None

    async def advance(self, chat):
        if len(self.tracks) == 1:
            return await self.clear(chat)
        _, old = self.tracks.pop(0)
        await self.play(chat)
        old.unlink(missing_ok=True)

    async def control(self, chat, action, event):
        async with self.lock:
            if action == "play":
                if len(self.tracks) >= 8:
                    raise PlayerNotice("Queue full. Skip a track first.")
                self.tracks.append(await self.prepare(await event.get_reply_message()))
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
            elif action == "pause" and not self.paused:
                await self.calls.pause(chat)
                self.paused = True
            elif action == "resume" and self.paused:
                await self.calls.resume(chat)
                self.paused = False


def register(bot, command, is_admin, api_id, api_hash):
    player = Player()

    async def handle(event, action, button=False):
        chat = event.chat_id
        async def notice(text):
            if button:
                return await event.answer(text, alert=True)
            return await event.reply(text, parse_mode=None)
        if action not in ("music", "queue"):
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
        text, buttons = player.panel(chat)
        if button:
            await event.answer()
            from telethon.errors import MessageNotModifiedError
            try:
                return await event.edit(text, buttons=buttons, parse_mode=None)
            except MessageNotModifiedError:
                return
        await event.reply(text, buttons=buttons, parse_mode=None)

    @bot.on(command(pattern=r"^/(music|queue|play|pause|resume|skip|end)(?:@\w+)?(?:\s+.*)?$"))
    async def music_command(event):
        await handle(event, event.pattern_match.group(1).lower())

    @bot.on(events.CallbackQuery(data=re.compile(br"^vc:(pause|resume|skip|end|queue|music)$")))
    async def music_button(event):
        action = event.data.decode().split(":")[1]
        if action == "music":
            await event.answer()
            return await handle(event, action)
        await handle(event, action, True)

    async def start():
        await player.connect(api_id, api_hash)
    return start
