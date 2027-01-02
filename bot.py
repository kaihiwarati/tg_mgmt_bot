"""
Telegram Management Bot — Aesthetic UI Edition
Telethon + SQLite + nekos.best

Made For My Love
"""

import asyncio
import secrets
import os
import random
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

import aiohttp
import media_guard
from telethon.errors import MessageNotModifiedError
from telethon import TelegramClient, events
from aviku_ui import Button, install, lettering
from telethon.tl.types import Channel, Chat, ChatBannedRights, ChatAdminRights
from telethon.tl.functions.channels import EditBannedRequest, EditAdminRequest
from telethon.tl.functions.messages import EditChatDefaultBannedRightsRequest

# ═══════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_NAME = "Aviku"
SUPERADMINS = {int(x) for x in os.getenv("SUPERADMINS", "").split(",") if x.strip().isdigit()}
LOG_CHANNEL = os.getenv("LOG_CHANNEL", "").strip()
LOG_CHANNEL_ID = int(LOG_CHANNEL) if LOG_CHANNEL.lstrip("-").isdigit() else None
STARTUP_NOTIFY = os.getenv("STARTUP_NOTIFY", "").strip()
DEBUG = os.getenv("DEBUG", "false").lower() in ("1", "true", "yes", "on")

DATA_DIR = Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
ASSETS_DIR = Path("assets")
ASSETS_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "bot.db"

SESSION = "bot_session" if BOT_TOKEN else "session"
client = TelegramClient(SESSION, API_ID, API_HASH)
install(client)


def command(*, pattern, func=None):
    """Keep the original capture groups for slash, dot and bang commands."""
    matcher = re.compile(pattern.replace("^/", "^[/!.]", 1), re.I)
    def addressed(event):
        first = (event.raw_text or "").split(maxsplit=1)
        if not first:
            return False
        _, _, username = first[0].partition("@")
        if username and username.casefold() != BOT_USERNAME.casefold():
            return False
        return func(event) if func else True
    return events.NewMessage(pattern=matcher, func=addressed)


START_TIME = time.time()
PERMISSION_TIMEOUT = 60

# Consent actions — ask target first
CONSENT_ACTIONS = {"hug", "kiss", "sex","dance","cuddle"}

# Custom assets-only categories (no nekos)
CUSTOM_ONLY = {"hug", "kiss", "sex", "dance", "bite", "lick", "cuddle","kill","punch","spank","shy"}


def log(*args):
    if DEBUG:
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}]", *args)


# ═══════════════════════════════════════════════════════════
# AESTHETIC UI SYSTEM
# ═══════════════════════════════════════════════════════════

BULLET = "▸"
DOT = "·"


def mention(user_id: int, name: str) -> str:
    if not user_id:
        return name
    return f"[{name}](tg://user?id={user_id})"


def success(heading: str, fields: list[tuple[str, str]] | None = None, flavor: str = "") -> str:
    icon = "✅"
    out = f"{icon} **{heading}**"
    if fields:
        out += "\n\n" + "\n".join(f"  {BULLET} **{k}** · {v}" for k, v in fields)
    if flavor:
        out += f"\n\n✨ {flavor}"
    return out


def error(heading: str, msg: str = "") -> str:
    out = f"❌ **{heading}**" if heading != "Permission denied" else "🔐  𝑨𝒄𝒄𝒆𝒔𝒔  ✦\n**Permission denied**"
    if msg:
        out += f"\n\n  {BULLET} {msg}"
    return out


def info(heading: str, fields: list[tuple[str, str]] | None = None) -> str:
    out = f"ℹ️ **{heading}**"
    if fields:
        out += "\n\n" + "\n".join(f"  {BULLET} **{k}** · {v}" for k, v in fields)
    return out


def action_line(icon: str, actor: str, verb: str, target: str = "") -> str:
    title = lettering(verb.title() if target else "Moderation")
    result = f"{icon}  {title}\n\n🛡 **Action Details**\n• Admin: **{actor}**"
    return result + (f"\n• Member: **{target}**" if target else f"\n• Action: {verb}")


def stats_panel(icon: str, heading: str, fields: list[tuple[str, str]]) -> str:
    out = f"{icon} **{heading}**\n"
    out += "\n" + "\n".join(f"  {BULLET} **{k}** · {v}" for k, v in fields)
    return out


def list_panel(icon: str, heading: str, items: list[str], count: int = None, max_show: int = 30) -> str:
    total = count if count is not None else len(items)
    out = f"{icon} **{heading}** ({total})\n"
    shown = items[:max_show]
    out += "\n" + "\n".join(f"  {BULLET} {it}" for it in shown)
    if total > max_show:
        out += f"\n  {BULLET} ... and {total - max_show} more"
    return out


def greet_for_hour() -> str:
    h = datetime.now().hour
    if 5 <= h < 12:
        return "Good morning ☀️"
    if 12 <= h < 17:
        return "Good afternoon 🌤"
    if 17 <= h < 22:
        return "Good evening 🌆"
    return "Still awake? 🌙"


def humanize_uptime(sec: float) -> str:
    sec = int(sec)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, sec = divmod(sec, 60)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    parts.append(f"{sec}s")
    return " ".join(parts)


def humanize_duration(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m {s}s"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h}h {m}m"
    d, h = divmod(h, 24)
    return f"{d}d {h}h"


async def typing(event, seconds: float = 0.4):
    try:
        async with client.action(event.chat_id, "typing"):
            await asyncio.sleep(seconds)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════
# FLAVOR
# ═══════════════════════════════════════════════════════════

FLAVOR = {
    "ban": ["obliterated. RIP.", "voted off the island.", "→ /dev/null",
            "gone. Poof.", "got the hammer.", "left the multiverse."],
    "kick": ["took a one-way flight.", "yeeted into the void.",
             "launched into orbit.", "took the express exit.",
             "escorted out.", "vanished from the room."],
    "fuck": ["got the big F.", "F. Gone.", "→ 🚫", "FF. Press F.",
             "received the F.", "was F'd. Into the abyss."],
    "mute": ["silenced.", "🔇 shhh.", "can't talk now.",
             "chat privileges revoked.", "went quiet. Forcefully."],
    "warn": ["eyes on you.", "watch it.", "noted.", "strike recorded.",
             "careful now.", "one more and things get serious."],
    "unwarn": ["clean slate. Almost.", "a little leniency goes a long way.",
               "forgiven. This time.", "one warning lifted."],
    "promote": ["crown delivered.", "rose through the ranks.",
                "new power unlocked.", "welcome to the council.",
                "one of us now.", "the throne awaits."],
    "demote": ["back to civilian life.", "the crown returns.",
               "power revoked.", "down the ladder.", "stripped of rank."],
    "lock": ["sealed. 🔒", "no more of that.", "doors closed.",
             "shut. Barred. Locked.", "off the menu."],
    "unlock": ["freed. 🔓", "open for business.", "doors opened.",
               "back online.", "let it flow."],
    "filter": ["filter armed.", "watching for that word.",
               "auto-response loaded.", "trigger set.", "locked and loaded."],
    "purge": ["messages swept away.", "gone. All of it.",
              "the void called.", "cleaned. Spotless.", "history erased."],
    "afk": ["away. Don't burn the place down.", "gone but not forgotten.",
            "AFK mode engaged.", "brb. Maybe. Or later."],
}


def flavor(key: str) -> str:
    pool = FLAVOR.get(key)
    return random.choice(pool) if pool else ""


# ═══════════════════════════════════════════════════════════
# DATABASE
# ═══════════════════════════════════════════════════════════

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
conn.row_factory = sqlite3.Row
cur = conn.cursor()


def init_db():
    # Drop old media table (feature removed)
    cur.execute("DROP TABLE IF EXISTS media")

    # ─── One-time migration: drop per-chat family tables ───
    # (Option A wipe — clean slate for global data)
    cur.execute("DROP TABLE IF EXISTS marriages")
    cur.execute("DROP TABLE IF EXISTS adoptions")
    cur.execute("DROP TABLE IF EXISTS friendships")
    cur.execute("DROP TABLE IF EXISTS siblingship")
    cur.execute("DROP TABLE IF EXISTS user_profiles")

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS arcade_scores (
        chat_id INTEGER, user_id INTEGER, name TEXT, wins INTEGER, plays INTEGER,
        PRIMARY KEY(chat_id, user_id)
    );
    CREATE TABLE IF NOT EXISTS settings (
        chat_id INTEGER, key TEXT, value TEXT,
        PRIMARY KEY (chat_id, key)
    );
    CREATE TABLE IF NOT EXISTS filters (
        chat_id INTEGER, keyword TEXT, text TEXT, media_type TEXT, file_id TEXT,
        PRIMARY KEY (chat_id, keyword)
    );
    CREATE TABLE IF NOT EXISTS warnings (
        chat_id INTEGER, user_id INTEGER, count INTEGER DEFAULT 0,
        PRIMARY KEY (chat_id, user_id)
    );
    CREATE TABLE IF NOT EXISTS afk (
        user_id INTEGER PRIMARY KEY,
        reason TEXT, since REAL
    );
    CREATE TABLE IF NOT EXISTS locks (
        chat_id INTEGER, lock_type TEXT,
        PRIMARY KEY (chat_id, lock_type)
    );
    CREATE TABLE IF NOT EXISTS wyr_votes (
        msg_id INTEGER,
        chat_id INTEGER,
        user_id INTEGER,
        choice TEXT,
        PRIMARY KEY (chat_id, msg_id, user_id)
    );
    CREATE TABLE IF NOT EXISTS couple_daily (
        chat_id INTEGER PRIMARY KEY,
        user1_id INTEGER,
        user1_name TEXT,
        user2_id INTEGER,
        user2_name TEXT,
        pct INTEGER,
        set_at REAL
    );
    CREATE TABLE IF NOT EXISTS waifu_daily (
        chat_id INTEGER,
        user_id INTEGER,
        waifu_id INTEGER,
        waifu_name TEXT,
        pct INTEGER,
        set_at REAL,
        PRIMARY KEY (chat_id, user_id)
    );
    CREATE TABLE IF NOT EXISTS streaks (
        chat_id INTEGER,
        user_id INTEGER,
        current INTEGER DEFAULT 0,
        longest INTEGER DEFAULT 0,
        today_count INTEGER DEFAULT 0,
        last_counted TEXT,
        last_streak_day TEXT,
        name TEXT,
        PRIMARY KEY (chat_id, user_id)
    );
    CREATE INDEX IF NOT EXISTS idx_streaks_chat ON streaks(chat_id);

    CREATE TABLE IF NOT EXISTS user_stats (
        chat_id INTEGER,
        user_id INTEGER,
        total_messages INTEGER DEFAULT 0,
        PRIMARY KEY (chat_id, user_id)
    );
    CREATE INDEX IF NOT EXISTS idx_user_stats_chat ON user_stats(chat_id);

    -- ═══ GLOBAL TABLES (no chat_id in primary key) ═══

    CREATE TABLE IF NOT EXISTS user_profiles (
        user_id INTEGER PRIMARY KEY,
        custom_name TEXT,
        photo_ref TEXT,
        updated_at REAL
    );

    CREATE TABLE IF NOT EXISTS marriages (
        user1_id INTEGER PRIMARY KEY,
        user2_id INTEGER UNIQUE,
        user1_name TEXT,
        user2_name TEXT,
        married_at REAL,
        romance INTEGER DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_marriages_u2 ON marriages(user2_id);

    CREATE TABLE IF NOT EXISTS adoptions (
        parent_id INTEGER,
        child_id INTEGER UNIQUE,
        parent_name TEXT,
        child_name TEXT,
        adopted_at REAL,
        PRIMARY KEY (parent_id, child_id)
    );
    CREATE INDEX IF NOT EXISTS idx_adoptions_child ON adoptions(child_id);
    CREATE INDEX IF NOT EXISTS idx_adoptions_parent ON adoptions(parent_id);

    CREATE TABLE IF NOT EXISTS friendships (
        user1_id INTEGER,
        user2_id INTEGER,
        user1_name TEXT,
        user2_name TEXT,
        friended_at REAL,
        PRIMARY KEY (user1_id, user2_id)
    );

    CREATE TABLE IF NOT EXISTS siblingship (
        user1_id INTEGER,
        user2_id INTEGER,
        user1_name TEXT,
        user2_name TEXT,
        kind TEXT,
        bonded_at REAL,
        PRIMARY KEY (user1_id, user2_id, kind)
    );
    """)
    # Upgrade existing Railway volumes atomically. Keep all filters and votes.
    columns = {r[1] for r in cur.execute("PRAGMA table_info(filters)")}
    keys = {r[1] for r in cur.execute("PRAGMA table_info(wyr_votes)") if r[5]}
    with conn:
        cur.execute("BEGIN IMMEDIATE")
        if "key" in columns and "keyword" not in columns:
            cur.execute("ALTER TABLE filters RENAME COLUMN key TO keyword")
        if "value" in columns and "text" not in columns:
            cur.execute("ALTER TABLE filters RENAME COLUMN value TO text")
        if "media_type" not in columns:
            cur.execute("ALTER TABLE filters ADD COLUMN media_type TEXT")
        if "file_id" not in columns:
            cur.execute("ALTER TABLE filters ADD COLUMN file_id TEXT")
        if "chat_id" not in keys:
            cur.execute("ALTER TABLE wyr_votes RENAME TO wyr_votes_legacy")
            cur.execute("""CREATE TABLE wyr_votes (
                msg_id INTEGER, chat_id INTEGER, user_id INTEGER, choice TEXT,
                PRIMARY KEY (chat_id, msg_id, user_id))""")
            cur.execute("""INSERT INTO wyr_votes
                SELECT msg_id, chat_id, user_id, choice FROM wyr_votes_legacy""")
            cur.execute("DROP TABLE wyr_votes_legacy")


init_db()


def get_setting(chat_id: int, key: str, default=None):
    cur.execute("SELECT value FROM settings WHERE chat_id=? AND key=?", (chat_id, key))
    row = cur.fetchone()
    return row["value"] if row else default


def set_setting(chat_id: int, key: str, value):
    cur.execute(
        "INSERT INTO settings(chat_id,key,value) VALUES(?,?,?) "
        "ON CONFLICT(chat_id,key) DO UPDATE SET value=excluded.value",
        (chat_id, key, str(value)),
    )
    conn.commit()


def del_setting(chat_id: int, key: str):
    cur.execute("DELETE FROM settings WHERE chat_id=? AND key=?", (chat_id, key))
    conn.commit()

# ═══════════════════════════════════════════════════════════
# STREAK SYSTEM
# ═══════════════════════════════════════════════════════════

STREAK_THRESHOLD = 50
STREAK_MILESTONES = {7, 30, 100, 365}


def _today_str() -> str:
    """UTC date as YYYY-MM-DD."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _yesterday_str() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")


async def update_streak(chat_id: int, user_id: int, name: str):
    """Called on every group message. Returns (milestone, current) if hit, else None."""
    today = _today_str()
    yesterday = _yesterday_str()

    cur.execute(
        "SELECT * FROM streaks WHERE chat_id=? AND user_id=?",
        (chat_id, user_id)
    )
    row = cur.fetchone()

    if not row:
        # First message ever
        cur.execute(
            "INSERT INTO streaks(chat_id,user_id,current,longest,today_count,last_counted,last_streak_day,name) "
            "VALUES(?,?,0,0,1,?,NULL,?)",
            (chat_id, user_id, today, name)
        )
        conn.commit()
        return None

    last_counted = row["last_counted"]
    last_streak_day = row["last_streak_day"]
    current = row["current"]
    longest = row["longest"]

    # Update name in case it changed
    if row["name"] != name:
        cur.execute(
            "UPDATE streaks SET name=? WHERE chat_id=? AND user_id=?",
            (name, chat_id, user_id)
        )

    if last_counted == today:
        # Same day — just increment today_count
        new_count = row["today_count"] + 1
    else:
        # New day — reset today_count to 1
        new_count = 1

    # Check if streak should be broken
    # If last_streak_day is neither yesterday nor today, streak is broken
    if last_streak_day and last_streak_day not in (today, yesterday):
        # Broken — reset current to 0
        current = 0

    milestone_hit = None

    # Check if we just crossed the threshold today
    if new_count >= STREAK_THRESHOLD and last_streak_day != today:
        # First time hitting 50 today — increment streak
        current += 1
        if current > longest:
            longest = current
        last_streak_day = today

        # Check milestone
        if current in STREAK_MILESTONES:
            milestone_hit = (current, longest)

    cur.execute(
        "UPDATE streaks SET current=?, longest=?, today_count=?, last_counted=?, last_streak_day=?, name=? "
        "WHERE chat_id=? AND user_id=?",
        (current, longest, new_count, today, last_streak_day, name, chat_id, user_id)
    )
    conn.commit()

    if milestone_hit:
        return (milestone_hit[0], longest)
    return None


def get_streak(chat_id: int, user_id: int):
    """Return streak row or None."""
    cur.execute(
        "SELECT * FROM streaks WHERE chat_id=? AND user_id=?",
        (chat_id, user_id)
    )
    return cur.fetchone()


def get_streak_rank(chat_id: int, user_id: int) -> int:
    """Return the user's rank in this chat by current streak (1 = highest)."""
    cur.execute(
        "SELECT COUNT(*) + 1 AS rank FROM streaks "
        "WHERE chat_id=? AND current > (SELECT COALESCE(current,0) FROM streaks WHERE chat_id=? AND user_id=?)",
        (chat_id, chat_id, user_id)
    )
    row = cur.fetchone()
    return row["rank"] if row else 0

# ═══════════════════════════════════════════════════════════
# FAMILY SYSTEM — global helpers
# ═══════════════════════════════════════════════════════════

def _pair(a: int, b: int):
    """Return (min, max) for consistent pair ordering."""
    return (a, b) if a < b else (b, a)


# ─── Marriage (global) ───

def get_marriage(user_id: int):
    """Return the marriage row for this user, or None."""
    cur.execute(
        "SELECT * FROM marriages WHERE user1_id=? OR user2_id=?",
        (user_id, user_id)
    )
    return cur.fetchone()


# ─── Adoption (global) ───

def get_parent(user_id: int):
    """Return the adoption row where user is the child, or None."""
    cur.execute("SELECT * FROM adoptions WHERE child_id=?", (user_id,))
    return cur.fetchone()


def get_children(parent_id: int):
    cur.execute("SELECT * FROM adoptions WHERE parent_id=?", (parent_id,))
    return cur.fetchall()


def get_siblings(user_id: int):
    """Return users who share at least one parent with user_id."""
    parent = get_parent(user_id)
    if not parent:
        return []
    cur.execute(
        "SELECT DISTINCT child_id, child_name FROM adoptions "
        "WHERE parent_id=? AND child_id != ?",
        (parent["parent_id"], user_id)
    )
    return cur.fetchall()


def is_descendant(ancestor_id: int, target_id: int, max_depth: int = 5) -> bool:
    """Return True if target_id is a descendant of ancestor_id."""
    frontier = [ancestor_id]
    seen = set()
    depth = 0
    while frontier and depth < max_depth:
        next_frontier = []
        for pid in frontier:
            if pid in seen:
                continue
            seen.add(pid)
            cur.execute("SELECT child_id FROM adoptions WHERE parent_id=?", (pid,))
            for row in cur.fetchall():
                cid = row["child_id"]
                if cid == target_id:
                    return True
                next_frontier.append(cid)
        frontier = next_frontier
        depth += 1
    return False


def are_siblings(a: int, b: int) -> bool:
    """Return True if a and b share at least one parent."""
    cur.execute("SELECT parent_id FROM adoptions WHERE child_id=?", (a,))
    parents_a = {r["parent_id"] for r in cur.fetchall()}
    if not parents_a:
        return False
    cur.execute("SELECT parent_id FROM adoptions WHERE child_id=?", (b,))
    parents_b = {r["parent_id"] for r in cur.fetchall()}
    return bool(parents_a & parents_b)


def can_marry(a: int, b: int):
    if a == b:
        return False, "You can't marry yourself"
    if get_marriage(a):
        return False, "You're already married"
    if get_marriage(b):
        return False, "They're already married"
    if is_descendant(a, b) or is_descendant(b, a):
        return False, "You're in the same family line"
    if are_siblings(a, b):
        return False, "You're siblings"
    parent_a = get_parent(a)
    if parent_a and parent_a["parent_id"] == b:
        return False, "That's your parent"
    parent_b = get_parent(b)
    if parent_b and parent_b["parent_id"] == a:
        return False, "That's your child"
    return True, None


def can_adopt(parent_id: int, child_id: int):
    if parent_id == child_id:
        return False, "You can't adopt yourself"
    if is_descendant(child_id, parent_id):
        return False, "This would create a family loop"
    m = get_marriage(parent_id)
    if m and (m["user1_id"] == child_id or m["user2_id"] == child_id):
        return False, "You can't adopt your spouse"
    if get_parent(child_id):
        return False, "They already have a parent (disown them first)"
    return True, None


# ─── Friendship (global) ───

def get_friends(user_id: int):
    cur.execute(
        "SELECT user1_id, user1_name, user2_id, user2_name FROM friendships "
        "WHERE user1_id=? OR user2_id=?",
        (user_id, user_id)
    )
    rows = cur.fetchall()
    out = []
    for r in rows:
        if r["user1_id"] == user_id:
            out.append((r["user2_id"], r["user2_name"]))
        else:
            out.append((r["user1_id"], r["user1_name"]))
    return out


def get_bonds(user_id: int, kind: str):
    """kind = 'brother' or 'sister'"""
    cur.execute(
        "SELECT user1_id, user1_name, user2_id, user2_name FROM siblingship "
        "WHERE kind=? AND (user1_id=? OR user2_id=?)",
        (kind, user_id, user_id)
    )
    rows = cur.fetchall()
    out = []
    for r in rows:
        if r["user1_id"] == user_id:
            out.append((r["user2_id"], r["user2_name"]))
        else:
            out.append((r["user1_id"], r["user1_name"]))
    return out


# ─── Profile (global) ───

def get_profile(user_id: int):
    cur.execute("SELECT * FROM user_profiles WHERE user_id=?", (user_id,))
    return cur.fetchone()


def get_display_name(user_id: int, fallback: str) -> str:
    row = get_profile(user_id)
    if row and row["custom_name"]:
        return row["custom_name"]
    return fallback


def name_taken(name: str, exclude_user_id: int = 0) -> bool:
    cur.execute(
        "SELECT 1 FROM user_profiles WHERE LOWER(custom_name)=LOWER(?) AND user_id != ?",
        (name, exclude_user_id)
    )
    return bool(cur.fetchone())


# Pending family proposals: msg_id -> {kind, requester_id, target_id, ...}
pending_family: dict[tuple[int, int], dict] = {}


async def send_family_proposal(event, kind: str, target_id: int, target_name: str):
    """Send a proposal message with accept/decline buttons."""
    sender = await event.get_sender()
    sender_id = sender.id
    sender_name = getattr(sender, "first_name", "user")

    if target_id == sender_id:
        return await event.reply(error("Hmm", "You can't do that to yourself"))

    # Pre-validate
    if kind == "marry":
        ok, reason = can_marry(sender_id, target_id)
        if not ok:
            return await event.reply(error("Can't marry", reason))
    elif kind == "adopt":
        ok, reason = can_adopt(sender_id, target_id)
        if not ok:
            return await event.reply(error("Can't adopt", reason))
    elif kind == "friend":
        a, b = _pair(sender_id, target_id)
        cur.execute(
            "SELECT 1 FROM friendships WHERE user1_id=? AND user2_id=?",
            (a, b)
        )
        if cur.fetchone():
            return await event.reply(error("Already friends"))
    elif kind in ("brother", "sister"):
        a, b = _pair(sender_id, target_id)
        cur.execute(
            "SELECT 1 FROM siblingship WHERE user1_id=? AND user2_id=? AND kind=?",
            (a, b, kind)
        )
        if cur.fetchone():
            return await event.reply(error(f"Already {kind}s"))
        other_kind = "sister" if kind == "brother" else "brother"
        cur.execute(
            "SELECT 1 FROM siblingship WHERE user1_id=? AND user2_id=? AND kind=?",
            (a, b, other_kind)
        )
        if cur.fetchone():
            return await event.reply(error(f"Already {other_kind}s"))
        m = get_marriage(sender_id)
        if m and (m["user1_id"] == target_id or m["user2_id"] == target_id):
            return await event.reply(error("Can't be siblings with your spouse"))

    labels = {
        "marry": ("💌", "Marriage Proposal"),
        "adopt": ("👶", "Adoption Request"),
        "friend": ("🤝", "Friend Request"),
        "brother": ("🤜", "Brother Request"),
        "sister": ("🤛", "Sister Request"),
    }
    icon, title = labels[kind]

    sender_m = mention(sender_id, sender_name)
    target_m = mention(target_id, target_name)

    prompt = invite_card(icon, title, sender_m, target_m, "hug")
    sent = await styled_send(event.reply, prompt, buttons=[
        [Button.inline("💌 Accept", f"fam:{kind}:yes:{sender_id}:{target_id}".encode()),
         Button.inline("✕ Decline", f"fam:{kind}:no:{sender_id}:{target_id}".encode())],
    ])

    pending_family[(event.chat_id, sent.id)] = {
        "kind": kind,
        "requester_id": sender_id,
        "requester_name": sender_name,
        "target_id": target_id,
        "target_name": target_name,
        "chat_id": event.chat_id,
    }

    asyncio.create_task(_expire_family(sent.id, event.chat_id))


async def _expire_family(msg_id: int, chat_id: int):
    await asyncio.sleep(PERMISSION_TIMEOUT)
    if (chat_id, msg_id) in pending_family:
        info_ = pending_family.pop((chat_id, msg_id))
        try:
            await styled_send(client.edit_message, chat_id, msg_id,
                              closed_card(info_, expired=True), buttons=None)
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════
# PERMISSIONS
# ═══════════════════════════════════════════════════════════

async def is_admin(chat_id: int, user_id: int) -> bool:
    if user_id in SUPERADMINS:
        return True
    try:
        p = await client.get_permissions(chat_id, user_id)
        return bool(p.is_admin or p.is_creator)
    except Exception:
        return False


async def require_admin(event) -> bool:
    if not await is_admin(event.chat_id, event.sender_id):
        await event.reply(error("Permission denied", "Only group admins can use this."))
        return False
    return True


# ═══════════════════════════════════════════════════════════
# TARGET RESOLUTION
# ═══════════════════════════════════════════════════════════

async def resolve_target(event, *, argument=None):
    if event.is_reply:
        msg = await event.get_reply_message()
        if msg and msg.sender_id:
            try:
                u = await client.get_entity(msg.sender_id)
                return msg.sender_id, getattr(u, "first_name", str(msg.sender_id))
            except Exception:
                return msg.sender_id, str(msg.sender_id)

    if event.message.entities:
        for ent in event.message.entities:
            if hasattr(ent, "user_id"):
                try:
                    u = await client.get_entity(ent.user_id)
                    return ent.user_id, getattr(u, "first_name", str(ent.user_id))
                except Exception:
                    return ent.user_id, str(ent.user_id)

    text = event.message.message or ""
    parts = text.split(maxsplit=1)
    if argument is None:
        argument = parts[1] if len(parts) > 1 else ""
    if not argument.strip():
        return None, None
    arg = argument.split()[0]

    if arg.startswith("@"):
        uname = arg[1:].lower()
        try:
            async for u in client.iter_participants(event.chat_id, search=uname):
                if getattr(u, "username", "") and u.username.lower() == uname:
                    return u.id, getattr(u, "first_name", uname)
        except Exception:
            pass
        try:
            u = await client.get_entity(arg)
            return u.id, getattr(u, "first_name", uname)
        except Exception:
            return None, None

    if arg.lstrip("-").isdigit():
        uid = int(arg)
        try:
            u = await client.get_entity(uid)
            return uid, getattr(u, "first_name", str(uid))
        except Exception:
            return uid, str(uid)

    return None, None


# ═══════════════════════════════════════════════════════════
# MEDIA — assets/ for custom, nekos for the rest
# ═══════════════════════════════════════════════════════════

NEKOS_BASE = "https://nekos.best/api/v2"

NEKOS_MAP = {
    "angry": "baka",
    "sad": "cry",
    "pat": "pat", "slap": "slap", "bonk": "bonk", "tickle": "tickle",
    "cry": "cry", "highfive": "highfive", "murder": "punch",
    "smug": "smug", "blush": "blush", "smile": "smile",
    "wave": "wave", "wink": "wink", "pout": "pout",
    "happy": "happy", "laugh": "laugh", "facepalm": "facepalm",
    "afk": "sleep", "wish": "dance",
    "couple": "cuddle", "waifu": "waifu",
    "welcome": "wave", "goodbye": "wave", "start": "wave",
}

_session: aiohttp.ClientSession | None = None


async def http() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession()
    return _session


async def nekos_fetch(endpoint: str) -> str | None:
    try:
        s = await http()
        async with s.get(f"{NEKOS_BASE}/{endpoint}",
                         timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                return None
            data = await r.json()
            results = data.get("results") or []
            if not results:
                return None
            return results[0].get("url")
    except Exception:
        return None


MOTION = {
    "kiss": ("💋", ("A little lipstick on the envelope. No return address.", "Catch it before it floats away ♡"),
             ("{a} blows {b} a kiss. Perfect landing, right on the cheek.", "{a} leaves a kiss on {b}’s forehead and forgets what they were saying.")),
    "hug": ("🫂", ("One spare hug. No explanation needed.", "Leave the heavy stuff by the door. Arms are open."),
            ("{a} hugs {b} until their shoulders finally drop.", "{a} gives {b} a three-second hug. Both lose count.")),
    "cuddle": ("🌙", ("Blanket fort open. Bring snacks.", "Rain on the window, warm socks, one empty spot."),
               ("{a} pulls {b} under the blanket. The movie watches itself.", "{a} cuddles up to {b}. Nobody’s getting up for the remote.")),
    "dance": ("🪩", ("The kitchen floor is a disco until the kettle boils.", "One good song and suddenly the socks are dancing."),
              ("{a} spins {b} a beat too early. They call it choreography.", "{a} and {b} miss the same step and invent a new one.")),
    "kill": ("💥", ("One heart left. Boss music starts.", "Checkpoint saved. Cue the dramatic slow motion."),
             ("{a} lands a cartoon K.O. on {b}. Respawn in 3… 2… 1…", "{a} wins this round. {b} is already tapping rematch.")),
}


REACTION_TITLES = {
    "kiss": "𝑺𝒕𝒐𝒍𝒆𝒏 𝑩𝒍𝒖𝒔𝒉",
    "hug": "𝑺𝒂𝒇𝒆 𝑷𝒍𝒂𝒄𝒆",
    "cuddle": "𝑴𝒐𝒐𝒏𝒍𝒊𝒕 𝑵𝒂𝒑",
    "dance": "𝑨𝒇𝒕𝒆𝒓 𝑯𝒐𝒖𝒓𝒔",
    "kill": "𝑮𝒂𝒎𝒆 𝑶𝒗𝒆𝒓",
}
REACTION_BADGES = {}


async def load_reaction_badges():
    from telethon import functions, types
    try:
        pack = await asyncio.wait_for(client(functions.messages.GetStickerSetRequest(
            types.InputStickerSetEmojiDefaultTopicIcons(), 0)), 4)
        icons = {attr.alt: doc.id for doc in pack.documents for attr in doc.attributes
                 if isinstance(attr, types.DocumentAttributeCustomEmoji) and attr.alt}
        for action, choices in zip(REACTION_TITLES, [
            ("💋", "💖", "❤️"), ("🫂", "💛", "❤️"), ("🌙", "💜", "⭐️"),
            ("🪩", "🎵", "🎧"), ("💥", "🎮", "🔥")
        ]):
            for icon in (*choices, "✨", "⭐", "💎", "🔥"):
                if icon in icons:
                    REACTION_BADGES[action] = (icon, icons[icon])
                    break
    except Exception as exc:
        log(f"[emoji fallback] {type(exc).__name__}")


def script_title(title):
    # Only decorate labels. Preserve names, commands and user text verbatim.
    return "".join(chr(0x1D468 + ord(c) - 65) if "A" <= c <= "Z" else
                   chr(0x1D482 + ord(c) - 97) if "a" <= c <= "z" else c for c in title)


def caption_card(icon, title, body, theme="hug"):
    badge = REACTION_BADGES.get(theme, ("✦", None))[0]
    return f"{icon}  {script_title(title)}  {badge}\n\n{body}"


def invite_card(icon, title, sender, recipient, theme):
    return caption_card(icon, title,
                        f"💌 **Request Details**\n• {sender}  →  {recipient}\n\n"
                        f"__Only the recipient can answer.__\n"
                        f"⏳  **{PERMISSION_TIMEOUT}s**  ·  Accept or decline below", theme)


def closed_card(data, expired=False):
    kind = data.get("action") or data["kind"]
    title = {"marry": "Marriage", "adopt": "Adoption"}.get(kind, kind.title())
    state = "expired" if expired else "declined"
    note = "Time ran out." if expired else "The invitation was declined."
    return caption_card("⏳" if expired else "💌", f"{title} request {state}",
                        f"{mention(data['requester_id'], data['requester_name'])}  →  "
                        f"{mention(data['target_id'], data['target_name'])}\n\n__{note}__",
                        "cuddle")


def reaction_caption(action, actor=None, target=None):
    icon, solo, shared = MOTION[action]
    badge = REACTION_BADGES.get(action, ("✦", None))[0]
    title = f"{icon}  {REACTION_TITLES[action]}  {badge}"
    if actor is None:
        return f"{title}\n\n__{random.choice(solo)}__\n\n↳ Reply with /{action} to someone in a group."
    line = random.choice(shared).format(a=actor, b=target)
    lead, sep, end = line.partition(". ") if ". " not in actor + target and "K.O." not in line else (line, "", "")
    return f"{title}\n\n{lead}" + (f".\n__{end}__" if sep else "")


def styled_parse(text):
    from telethon.extensions import markdown
    from telethon import types
    plain, entities = markdown.parse(text)
    header = plain.split("\n", 1)[0]
    units = lambda value: len(value.encode("utf-16-le")) // 2
    for action, (icon, doc_id) in REACTION_BADGES.items():
        if header.endswith("  " + icon):
            entities.insert(0, types.MessageEntityCustomEmoji(
                units(header[:-len(icon)]), units(icon), doc_id))
            break
    for entity in list(entities):
        if isinstance(entity, types.MessageEntityTextUrl) and entity.url.startswith("tg://user?id="):
            entities.append(types.MessageEntityBold(entity.offset, entity.length))
    return plain, sorted(entities, key=lambda e: (e.offset, -e.length))


async def styled_send(send, *args, **kwargs):
    from telethon.errors import RPCError
    caption = kwargs.get("caption") or args[-1]
    if not isinstance(caption, str) or not re.search("[𝑨-𝒛]", caption.split("\n", 1)[0]):
        return await send(*args, **kwargs)
    try:
        return await send(*args, parse_mode=styled_parse, **kwargs)
    except RPCError as exc:
        if not any(word in str(exc).upper() for word in ("EMOJI", "PREMIUM", "ENTITY", "DOCUMENT_INVALID")):
            raise
        return await send(*args, **kwargs)


def reaction_buttons():
    return [[tap(f"{MOTION[k][0]} {k.title()}", "preview:"+k) for k in pair]
            for pair in (("kiss", "hug"), ("dance", "cuddle"), ("kill",))] + [home_row()]


async def preview(event, action):
    caption = reaction_caption(action)
    if not await send_media_reply(event, action, caption):
        await styled_send(event.reply, caption, buttons=reaction_keys(action))


def nsfw_mode(chat):
    return get_setting(chat, "antinsfw", "on")


@client.on(events.NewMessage(incoming=True))
@client.on(events.MessageEdited(incoming=True))
async def guard_media(event):
    if await media_guard.moderate(event, nsfw_mode):
        raise events.StopPropagation


@client.on(command(pattern=r"^/(?:antinsfw|nsfw|antinude|antinudes)(?:@\w+)?(?:\s+(on|off|strict|status))?$"))
async def cmd_antinsfw(event):
    if not event.is_group:
        return await event.reply("Use /antinsfw in a group.")
    if not await require_admin(event):
        return
    mode = (event.pattern_match.group(1) or "status").lower()
    if mode != "status":
        set_setting(event.chat_id, "antinsfw", mode)
    try:
        perms = await client.get_permissions(event.chat_id, "me")
        rights = getattr(perms, "admin_rights", None)
        allowed = perms.is_creator or getattr(perms, "delete_messages", False) or getattr(rights, "delete_messages", False)
        status = "Delete Messages enabled" if allowed else "Grant Aviku the Delete Messages permission"
    except Exception:
        status = "Check Aviku’s Delete Messages permission"
    await event.reply(f"🛡 **Media protection · {nsfw_mode(event.chat_id).upper()}**\n{status}\n\n"
                      "On removes likely nudity. Strict also removes unscannable media, including files over 20 MB. "
                      "Videos are sampled. Admin posts are checked too.\n\n"
                      + media_guard.timing_status(event.chat_id),
                      buttons=admin_view(event.chat_id, "nsfw")[1])


@client.on(command(pattern=r"^/reactions(?:@\w+)?$"))
async def cmd_reactions(event):
    await event.reply("🎬 **Reaction studio**\n\nTap a button for a solo preview. "
                      "For a shared reaction, reply to someone with the command.",
                      buttons=reaction_buttons())


async def pick_media(category: str) -> str | None:
    if category in CUSTOM_ONLY:
        folder = ASSETS_DIR / category
        if folder.is_dir():
            files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in
                     {".gif", ".png", ".jpg", ".jpeg", ".mp4", ".webm"}]
            loops = [p for p in files if p.suffix.lower() in {".gif", ".mp4", ".webm"}]
            if files:
                return str(random.choice(loops or files))
        return None
    endpoint = NEKOS_MAP.get(category)
    return await nekos_fetch(endpoint) if endpoint else None


def reaction_keys(action):
    if action in MOTION or action in NEKOS_FUN or action in DIRECT_CUSTOM_VERBS or action in SELF_ACTIONS:
        return [[tap("Reactions", "reactions"), tap("Close", "close")]]
    return None


async def send_media_reply(event, category: str, caption: str = "") -> bool:
    media = await pick_media(category)
    if not media:
        return False
    try:
        await styled_send(event.reply, caption or None, file=media, supports_streaming=media.endswith(".mp4"), buttons=reaction_keys(category))
        return True
    except Exception as exc:
        log(f"[reaction {category}] {type(exc).__name__}")
        return False


# ═══════════════════════════════════════════════════════════
# LOGGING
# ═══════════════════════════════════════════════════════════

async def log_action(action: str, actor, target_name: str = "",
                     chat_title: str = "", extra: str = ""):
    if not LOG_CHANNEL_ID:
        return
    try:
        actor_name = getattr(actor, "first_name", str(actor)) if actor else "system"
        actor_id = getattr(actor, "id", 0) if actor else 0
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        text = (
            f"⭐ **{action.upper()} EVENT**\n\n"
            f"  {BULLET} User: {target_name}\n"
            f"  {BULLET} By: {actor_name} (`{actor_id}`)\n"
            f"  {BULLET} Chat: {chat_title}\n"
        )
        if extra:
            text += f"  {BULLET} Note: {extra}\n"
        text += f"  {BULLET} Time: {ts}"
        await client.send_message(LOG_CHANNEL_ID, text)
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════
# BAN / MUTE CORE
# ═══════════════════════════════════════════════════════════

async def apply_ban(chat_id: int, user_id: int, until=None):
    rights = ChatBannedRights(
        until_date=until or 0, view_messages=True, send_messages=True,
        send_media=True, send_stickers=True, send_gifs=True,
        send_games=True, send_inline=True, embed_links=True,
    )
    await client(EditBannedRequest(chat_id, user_id, rights))


async def apply_mute(chat_id: int, user_id: int, until=None):
    rights = ChatBannedRights(until_date=until or 0, send_messages=True)
    await client(EditBannedRequest(chat_id, user_id, rights))


async def apply_unmute(chat_id: int, user_id: int):
    rights = ChatBannedRights(until_date=0)
    await client(EditBannedRequest(chat_id, user_id, rights))


TIME_RE = re.compile(r"^(\d+)([smhd])$", re.I)
UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_time(s: str):
    m = TIME_RE.match(s.strip())
    return int(m.group(1)) * UNIT[m.group(2).lower()] if m else None


# ═══════════════════════════════════════════════════════════
# START / HELP / ID / UPTIME
# ═══════════════════════════════════════════════════════════

HELP_PAGES = {
    1: ("🟢 Basic", [
        "/start — Greet",
        "/menu — Interactive controls",
        "/help [keyword] — Search commands",
        "/id — Show IDs",
        "/uptime — Bot uptime",
    ]),
    2: ("🟠 Admin", [
        "/promote — Promote user",
        "/demote — Demote user",
        "/adminlist — List admins",
    ]),
    3: ("🔴 Anti-Spam", [
        "/antiflood [on/off] [n]",
        "/antinsfw [on/strict/off/status] — Filter nudity",
        "/antiraid [on/off] — Alert at 5 joins in 60 seconds",
        "/dashboard — Group settings",
    ]),
    4: ("🔨 Bans", [
        "/ban — Ban user",
        "/kick — Kick user",
        "/fuck — Ban (fun)",
        "/mute — Mute user",
        "/unmute — Restore messaging",
        "/tmute 10m @user — Mute for 1m to 365d",
        "/unban — Unban user",
    ]),
    5: ("🔎 Filters", [
        "/filters — List filters",
        "/filter <kw> [resp] — Add filter",
        "/stop <kw> — Remove filter",
    ]),
    6: ("📌 Pins & Locks", [
        "/pin — Pin reply",
        "/unpin — Unpin",
        "/lockall — Lock all",
        "/unlockall — Unlock all",
        "/lock <type> — Restrict content",
        "/locks — Show current group restrictions",
    ]),
    7: ("⚠️ Warn & Tag", [
        "/warn — Warn user",
        "/unwarn — Remove warn",
        "/setwarns <n> — Set limit",
        "/tagall <text> — Tag all",
        "/cancel — Stop tagall",
    ]),
    8: ("🧹 Purge & Greet", [
        "/purge — Delete messages",
        "/setwelcome [text] — Set welcome",
        "/setgoodbye [text] — Set goodbye",
        "/off — Disable greetings",
    ]),
    9: ("🎲 Fun", [
        "/reactions — Preview reactions",
        "Consent: /hug /kiss /sex",
        "         /dance /cuddle",
        "Direct: /bite /lick /kill",
        "        /punch /spank ",
        "Nekos: /sad /angry /pat",
        "       /slap /bonk /tickle",
        "       /cry /smug /blush",
        "       /smile /wave /wink",
        "       /pout /happy /laugh",
        "       /facepalm /highfive",
        "       /murder /shy",
    ]),
    10: ("💑 Social & AFK", [
        "/couple — Random pair",
        "/waifu_reset — Reset your daily pick",
        "/couple_reset — Reset group pair (admin)",
        "/waifu — Today's waifu",
        "/love — Love bond %",
        "/crush — Crush level %",
        "/brotherhood — Bhaichara meter",
        "/sisterhood — Behen-chara meter",
        "/friendship — Dosti meter",
        "/iq — Random IQ",
        "/wish <text> — Make a wish",
        "/afk [reason] — Set AFK",
    ]),
    11: ("🎮 Games", [
        "/music — Voice chat player",
        "/auth /deauth — Enable or disable group music (owner)",
        "/play — Song or YouTube playlist link. Reply to audio or Spotify CSV/JSON with /play.",
        "/queue /pause /resume /skip /end",
        "/loop /shuffle — Repeat or mix",
        "/autoplay — Toggle related songs after the queue",
        "/games — Open the arcade",
        "/math — Quick Math",
        "/scramble — Word Scramble",
        "/rps — Rock Paper Scissors",
        "/scores — Chat scoreboard",
        "/truth — Random truth question",
        "/dare — Random dare challenge",
        "/wyr — Would You Rather",
    ]),
    12: ("🔥 Streaks", [
        "/streak — Your streak",
        "/streak @user — Their streak",
        "/topstreaks — Leaderboard",
        f"Send {STREAK_THRESHOLD}+ msgs/day to keep it",
    ]),
    13: ("👪 Family & Profile", [
        "/marry @user — Propose marriage",
        "/divorce — End marriage",
        "/adopt @user — Adopt as child",
        "/disown @user — Remove child",
        "/disownme — Leave parent",
        "/friend @user — Friend request",
        "/removefriend @user — Remove friend",
        "/brother @user — Brother bond",
        "/sister @user — Sister bond",
        "/unbrother @user",
        "/unsister @user",
        "/family — Your family",
        "/tree — Group family tree",
        "/relations @user",
        "/profile — Yourself, a reply or @username",
        "/setname <text> — Custom name",
        "/clearname — Reset name",
        "/setphoto — Reply to image",
        "/clearphoto — Reset photo",
    ]),
        14: ("📊 Statistics", [
        "/stats — Group summary (admins)",
        "/stats groups — Current group",
        "/stats users — User counts",
        "/clearwaifu — Clear all daily picks (owner)",
        "/stats active — Today's activity",
        "Global reports: configured owner in private chat only",
    ]),
}
TOTAL_HELP_PAGES = len(HELP_PAGES)


USAGE = {
    "filter": "/filter hello Welcome!",
    "stop": "/stop hello",
    "lock": "/lock media",
    "setwarns": "/setwarns 3",
    "wish": "/wish a sunny day",
    "setname": "/setname Alex",
}


@client.on(command(pattern=rf"^/({'|'.join(USAGE)})(?:@\w+)?$"))
async def cmd_usage(event):
    example = USAGE[event.pattern_match.group(1)]
    await event.reply(f"Example: `{example}`")


def help_page_text(page: int) -> str:
    heading, lines = HELP_PAGES[page]
    body = "\n".join(f"  {BULLET} {ln}" for ln in lines)
    return f"📖 **Help** {DOT} {page}/{TOTAL_HELP_PAGES}\n\n{heading}\n\n{body}"


def topic_buttons(pages):
    buttons = [Button.inline(label(HELP_PAGES[p][0]), f"help:{p}".encode()) for p in pages]
    return [buttons[i:i+2] for i in range(0, len(buttons), 2)]


SECTIONS = ((2, 3, 4, 5, 6, 7, 8, 14), (1, 9, 10, 11, 12, 13))


def directory(section=0):
    title = ("Group tools", "Play & Connect")[section]
    other = ("Play & Connect ›", "‹ Group tools")[section]
    return (
        f"📚 **Command Directory**  ·  {section+1}/2\n{RULE}\n"
        f"**{title}**\nUse / . or ! before any command. Search with `/help mute`.",
        topic_buttons(SECTIONS[section]) + [
            [tap(other, f"dir:{1-section}")],
            [Button.inline("⌂ Home", b"start_back"), tap("✕ Close", "close")],
        ],
    )


def find_commands(query):
    term = query.strip().casefold().lstrip("/.!").strip()
    if not term:
        return directory()
    matches = []
    for page, (title, lines) in HELP_PAGES.items():
        for line in lines:
            if term in line.casefold() or term in title.casefold():
                matches.append((page, line.strip()))
    matches.sort(key=lambda item: item[1].split()[0].casefold() != "/" + term)
    if not matches:
        return "No matches. Try /help games or choose a topic.", topic_buttons(HELP_PAGES)
    shown = matches[:8]
    text = f"🔎 **Commands** · {len(shown)} of {len(matches)}\n\n"
    text += "\n".join(line for _, line in shown)
    pages = dict.fromkeys(page for page, _ in matches)
    return text, topic_buttons(pages) + [[Button.inline("All topics", b"topics")]]


def help_page_buttons(page: int):
    actions = {
        3: [tap("🛡 Group settings", "admin")],
        7: [tap("⚠️ Warning limit", "warn")],
        8: [tap("👋 Greetings", "greet")],
        9: [tap("🎬 Preview reactions", "reactions")],
        11: [tap("🎮 Play now", "games")],
        12: [tap("🔥 My streak", "streak"), tap("🏆 Leaderboard", "board")],
        13: [tap("👤 My profile", "profile")],
        14: [tap("📊 Group activity", "activity")],
    }
    return ([actions[page]] if page in actions else []) + [
        [Button.inline("‹ Prev", f"help:{page-1}".encode()),
         tap("‹ Directory", f"dir:{int(page in SECTIONS[1])}"),
         Button.inline("Next ›", f"help:{page+1}".encode())],
        [Button.inline("⌂ Home", b"start_back")],
    ]


BOT_ID = 0
BOT_USERNAME = "Avikuxbot"
REPOSITORY = "https://github.com/kaihiwarati/tg_mgmt_bot"
RULE = "━━━━━━━━━━━━━━"


def label(text):
    # Keep commands and body copy in ordinary text for search and accessibility.
    return "".join(chr(0x1D468 + ord(c) - 65) if "A" <= c <= "Z"
                   else chr(0x1D482 + ord(c) - 97) if "a" <= c <= "z"
                   else c for c in text)


def start_hero(name, chat):
    name = " ".join((name or "friend").split())[:32].translate(
        str.maketrans("", "", "*_[]()" + chr(96)))
    if chat > 0:
        metrics = (f"✦  **Bot status**  ·  {humanize_uptime(time.time()-START_TIME)} online\n"
                   f"     {len(HELP_PAGES)} modules  ·  /help to search")
        intro = "I’m your group assistant. Set up moderation, start a game or see where you rank."
    else:
        users, messages = cur.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_messages),0) FROM user_stats WHERE chat_id=? AND user_id<>?",
            (chat, BOT_ID)).fetchone()
        active = cur.execute(
            "SELECT COUNT(*) FROM streaks WHERE chat_id=? AND user_id<>? AND last_counted=? AND today_count>0",
            (chat, BOT_ID, _today_str())).fetchone()[0]
        metrics = (f"⚡ **Group pulse**  ·  {active} active today\n"
                   f"     Members tracked · {users:,}  |  Messages · {messages:,}")
        intro = "Check today’s standings, start a game or open group controls."
    return (f"🌙 **{BOT_NAME}**  ✦  {label('Home')}\n{RULE}\n"
            f"Hey **{name}** ♡\n{intro}\n\n{metrics}\n{RULE}\n"
            "💡 Try /help mute to find a command.")


def tap(text, action):
    return Button.inline(text, ("ui:" + action).encode())


def home_row():
    return [Button.inline("⌂ Home", b"start_back"), Button.inline("📚 Commands", b"topics")]


def add_button():
    return Button.url("＋  " + label("Add Aviku to a group"), f"https://t.me/{BOT_USERNAME}?startgroup=true")


def start_buttons(private=True):
    rows = [
        [Button.inline("📚 " + label("Help & Commands"), b"topics"), tap("🎮 " + label("Play"), "games")],
        [tap("👤 My Profile", "profile"), tap("🏆 Rankings", "board")],
        [Button.inline("🎧 Voice Chat Music", b"vc:music")],
        [tap("🎬 Reactions", "reactions"), tap("🏅 Game scores", "scores")],
    ]
    if private:
        return [[add_button()]] + rows + [
            [tap("📊 My Stats", "mine"), tap("⚙️ Setup", "setup")],
            [tap("💡 About", "about"), Button.url("⌘ Source", REPOSITORY)],
        ]
    return [[tap("⚡ " + label("Group Settings"), "admin")]] + rows + [
        [tap("🔥 My Streak", "streak"), Button.inline("🆔 My ID", b"myid")],
    ]


def my_stats(uid):
    groups, messages = cur.execute(
        "SELECT COUNT(*),COALESCE(SUM(total_messages),0) FROM user_stats WHERE user_id=? AND chat_id<0",
        (uid,)).fetchone()
    best, today = cur.execute("""
        SELECT COALESCE(MAX(longest),0),
               COALESCE(SUM(CASE WHEN last_counted=? THEN today_count ELSE 0 END),0)
        FROM streaks WHERE user_id=? AND chat_id<0
    """, (_today_str(), uid)).fetchone()
    return (f"📊 **My Stats**  ·  All my groups\n{RULE}\n"
            f"💬 Messages · {messages:,}   |   Groups · {groups}\n"
            f"⚡ {today:,} today  ·  🔥 Best streak {best} days\n\n"
            "Open /menu in a group to see its leaderboard.")


def ranking_view(chat, mode):
    if chat > 0:
        return ("🏆 **Group rankings**\n\nOpen /menu in your group and tap Rankings. "
                "Each group has its own scores.", [[tap("📊 My Stats", "mine")], home_row()])
    if mode == "board":
        text = leaderboard(chat)
    else:
        if mode == "day":
            rows = cur.execute("""
                SELECT name, today_count FROM streaks
                WHERE chat_id=? AND user_id<>? AND last_counted=? AND today_count>0
                ORDER BY today_count DESC, user_id LIMIT 8
            """, (chat, BOT_ID, _today_str())).fetchall()
        else:
            rows = cur.execute("""
                SELECT s.name, u.total_messages FROM user_stats u
                LEFT JOIN streaks s ON s.chat_id=u.chat_id AND s.user_id=u.user_id
                WHERE u.chat_id=? AND u.user_id<>? AND u.total_messages>0
                ORDER BY u.total_messages DESC, u.user_id LIMIT 8
            """, (chat, BOT_ID)).fetchall()
        title = "Today · UTC" if mode == "day" else "All time"
        lines = [f"🏆  {title}  ·  Messages", RULE]
        for i, (name, score) in enumerate(rows):
            medal = ("🥇", "🥈", "🥉")[i] if i < 3 else f"{i+1}."
            clean = " ".join((name or "Member").split())[:22]
            lines.append(f"{medal}  {clean}  ·  {score:,}")
        if not rows:
            lines.append("Send a message in this group to get on the board.")
        text = "\n".join(lines)
    tabs = [tap(("✓ " if mode == key else "") + title, key)
            for key, title in (("day", "Today"), ("all", "All time"), ("board", "Streaks"))]
    return text, [tabs, [tap("🔥 My streak", "streak"), tap("🎮 Play", "games")], home_row()]


GAME_NAMES = {"rps": "✊ Rock Paper Scissors", "math": "⚡ Quick Math", "scramble": "🔤 Word Scramble"}
WORDS = ("planet", "ticket", "turtle", "forest", "pillow", "velvet", "pencil", "cookie",
         "rocket", "meadow", "parrot", "jungle", "silver", "tomato", "bottle", "castle",
         "rabbit", "purple", "magnet", "sunset", "basket", "cactus", "cherry", "puzzle")
HANDS = ("✊ Rock", "✋ Paper", "✌ Scissors")
rounds = {}


def game_buttons():
    return [
        [tap("✊ Rock Paper Scissors", "rps")],
        [tap("⚡ Quick Math", "math"), tap("🔤 Scramble", "scramble")],
        [tap("🤔 Truth", "truth"), tap("😈 Dare", "dare")],
        [tap("🗳 Would You Rather", "poll"), tap("🏅 Scores", "scores")],
        home_row(),
    ]


def make_round(mode):
    if mode == "rps":
        return "I’ve picked my hand. Can you beat me?", HANDS, random.randrange(3)
    if mode == "math":
        a, b = random.randint(3, 15), random.randint(2, 12)
        op, value = random.choice([("+", a+b), ("×", a*b), ("−", a-b)])
        choices = [str(value + delta) for delta in [0] + random.sample([-5,-3,-2,-1,1,2,3,5], 3)]
        prompt = f"{a}  {op}  {b}  =  ?"
        answer = str(value)
    else:
        choices = random.sample(WORDS, 4)
        answer = choices[0]
        letters = list(answer)
        while "".join(letters) == answer:
            random.shuffle(letters)
        prompt = "Unscramble   " + " ".join(letters).upper()
    random.shuffle(choices)
    return prompt, choices, choices.index(answer)


async def start_round(event, mode):
    now = time.monotonic()
    for key in list(rounds):
        if rounds[key][0] <= now:
            rounds.pop(key, None)
    if len(rounds) >= 500:
        return await event.reply("The arcade is busy. Try again in a minute.")
    token = secrets.token_hex(6)
    prompt, choices, correct = make_round(mode)
    buttons = [Button.inline(value, f"round:{token}:{i}".encode()) for i, value in enumerate(choices)]
    width = 3 if mode == "rps" else 2
    rows = [buttons[i:i+width] for i in range(0, len(buttons), width)]
    text = f"**{GAME_NAMES[mode]}**\n{RULE}\n{prompt}\n\nFirst tap plays · 60 seconds · 1 point for a win"
    sent = await event.reply(text, buttons=rows)
    rounds[(event.chat_id, sent.id)] = (time.monotonic()+60, token, mode, prompt, choices, correct)


def score_view(chat):
    rows = cur.execute("""
        SELECT name, wins, plays FROM arcade_scores WHERE chat_id=?
        ORDER BY wins DESC, plays ASC, user_id LIMIT 8
    """, (chat,)).fetchall()
    lines = ["🏅  Arcade scores  ·  This chat", RULE]
    for i, (name, wins, plays) in enumerate(rows, 1):
        lines.append(f"{i}. {name}   ·   {wins} pts / {plays} rounds")
    if not rows:
        lines.append("Play your first round to appear here.")
    return "\n".join(lines)


@client.on(events.CallbackQuery(data=re.compile(rb"^round:([0-9a-f]{12}):([0-3])$")))
async def play_round(event):
    key = (event.chat_id, event.message_id)
    record = rounds.get(key)
    if not record or record[1] != event.pattern_match.group(1).decode():
        return await event.answer("Round closed. Use /games for another.", alert=True)
    deadline, token, mode, prompt, choices, correct = record
    index = int(event.pattern_match.group(2))
    if index >= len(choices):
        return await event.answer("Choose a visible answer.")
    rounds.pop(key)
    controls = [[tap("↻ Play again", mode), tap("🏅 Scores", "scores")], [tap("🎮 All games", "games")]]
    if time.monotonic() >= deadline:
        await event.answer("Time’s up")
        return await event.edit("⏳ Round expired. Try again!", buttons=controls)
    if mode == "rps":
        result = (index - correct) % 3
        won = result == 1
        verdict = ("Draw", "Win", "Loss")[result]
        detail = f"Your hand · {choices[index]}\nAviku · {choices[correct]}"
    else:
        won = index == correct
        verdict = "Correct" if won else "Missed"
        detail = f"{prompt}\nYour pick · {choices[index]}\nAnswer · {choices[correct]}"
    sender = await event.get_sender()
    name = " ".join((getattr(sender, "first_name", None) or "Player").split())[:24]
    with conn:
        cur.execute("""
            INSERT INTO arcade_scores(chat_id,user_id,name,wins,plays) VALUES(?,?,?,?,1)
            ON CONFLICT(chat_id,user_id) DO UPDATE SET
            name=excluded.name, wins=wins+excluded.wins, plays=plays+1
        """, (event.chat_id, event.sender_id, name, int(won)))
    await event.answer("🎉 +1 point" if won else verdict)
    await event.edit(f"{GAME_NAMES[mode]}\n{RULE}\n{name} · {verdict}  +{int(won)}\n\n{detail}",
                     buttons=controls, parse_mode=None)


@client.on(command(pattern=r"^/(rps|scramble|math|games|scores)(?:@\w+)?$"))
async def cmd_arcade(event):
    mode = event.pattern_match.group(1).lower()
    if mode == "games":
        return await event.reply("🎮 **Aviku Arcade**\n\nChoose a game. Scores stay in this chat.", buttons=game_buttons())
    if mode == "scores":
        return await event.reply(score_view(event.chat_id), parse_mode=None, buttons=game_buttons())
    await start_round(event, mode)


def progress_card(chat, uid, name, profile):
    row = get_streak(chat, uid)
    today = row["today_count"] if row and row["last_counted"] == _today_str() else 0
    days = row["current"] if row and row["last_streak_day"] in (_today_str(), _yesterday_str()) else 0
    filled = min(10, today * 10 // STREAK_THRESHOLD)
    bar = "▰" * filled + "▱" * (10 - filled)
    lines = [get_display_name(uid, name)[:32]]
    if profile:
        lines += [f"💬 {get_total_messages(chat, uid)} messages here",
                  f"🤝 {len(get_friends(uid))} friends · {len(get_children(uid))} children"]
    lines += [f"🔥 {days} days · Best {row['longest'] if row else 0}",
              f"{bar}  {today}/{STREAK_THRESHOLD} today"]
    if chat > 0:
        lines.append("Open in a group to track activity.")
    return "\n".join(lines)


def leaderboard(chat):
    rows = cur.execute("""
        SELECT name, current FROM streaks WHERE chat_id=? AND user_id<>? AND current>0
        AND last_streak_day IN (?, ?) ORDER BY current DESC, longest DESC, user_id LIMIT 8
    """, (chat, BOT_ID, _today_str(), _yesterday_str())).fetchall()
    lines = ["🏆  Active streaks", ""]
    for i, row in enumerate(rows):
        medal = ("🥇", "🥈", "🥉")[i] if i < 3 else f"{i+1}."
        name = " ".join((row["name"] or "Member").split())[:24]
        lines.append(f"{medal} {name} · {row['current']} days")
    if not rows:
        lines.append(f"Send {STREAK_THRESHOLD} messages in a group in one UTC day to start a streak.")
    return "\n".join(lines)


def dashboard_view(chat):
    protection = nsfw_mode(chat)
    limit = get_setting(chat, "antiflood")
    flood = f"{limit} / 10s" if limit else "Off"
    raid = "On" if get_setting(chat, "antiraid") else "Off"
    greetings = get_setting(chat, "greetings", "on")
    text = (f"🛡 **Group settings**\n\nAnti-flood · {flood}\nJoin alerts · {raid}\n"
            f"Media protection · {protection}\nWarning limit · {warn_limit(chat)}\nGreetings · {greetings}\n\n"
            "Choose a setting to see its options. Only admins can make changes.")
    return text, [
        [tap(f"🌊 Flood · {flood}", "flood"), tap(f"🚨 Alerts · {raid}", "raid")],
        [tap(f"🛡 Anti-NSFW · {protection}", "nsfw")],
        [tap(f"⚠️ Warns · {warn_limit(chat)}", "warn"), tap(f"👋 Greet · {greetings}", "greet")],
        [tap("📊 Activity", "activity"), Button.inline("🔎 Filter guide", b"help:5")],
        home_row(),
    ]


OPTIONS = {
    "nsfw": ("antinsfw", "🛡 Media protection", "On removes likely nudity. Strict also removes media that cannot be scanned, including files over 20 MB. Videos are sampled. Requires Delete Messages.", ("on", "strict", "off")),
    "flood": ("antiflood", "🌊 Anti-flood", "Messages in 10 seconds before a 10-minute mute.", ("off", "5", "8", "12")),
    "raid": ("antiraid", "🚨 Join alerts", "Alert the group after 5 distinct joins in 60 seconds. No bans.", ("off", "on")),
    "warn": ("warn_limit", "⚠️ Warning limit", "Warnings before a member is muted.", ("2", "3", "5", "10")),
    "greet": ("greetings", "👋 Greetings", "Use saved welcome and goodbye messages.", ("off", "on")),
}


def admin_view(chat, action):
    if action == "admin":
        return dashboard_view(chat)
    back = [tap("‹ Group settings", "admin")]
    if action == "activity":
        users, messages = cur.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_messages),0) FROM user_stats WHERE chat_id=? AND user_id<>?",
            (chat, BOT_ID)).fetchone()
        return f"📊 **Group activity**\n\n{users} tracked members · {messages} messages", [back]
    key, title, hint, values = OPTIONS[action]
    choices = [tap(value.title(), f"set:{action}:{value}") for value in values]
    return f"**{title}**\n\n{hint}\n\nTap a value to apply it.", [choices, back]


def apply_option(chat, action, value):
    key, _, _, values = OPTIONS[action]
    if value not in values:
        raise ValueError("Invalid setting")
    if value == "off" and action in ("flood", "raid"):
        del_setting(chat, key)
        if action == "raid":
            _join_windows.pop(chat, None)
    else:
        set_setting(chat, key, "1" if action == "raid" else value)


@client.on(events.CallbackQuery(data=re.compile(rb"^ui:([a-z0-9:]+)$")))
async def cb_menu(event):
    action = event.pattern_match.group(1).decode()
    chat = event.chat_id
    if chat > 0 and action in ("profile", "streak"):
        sender = await event.get_sender()
        name = getattr(sender, "first_name", None) or "Member"
        text = my_stats(event.sender_id)
        title = "👤 " + get_display_name(event.sender_id, name)[:28]
        return await event.answer(title + "\n" + text.split(RULE)[1].strip(), alert=True)
    if action in ("profile", "streak"):
        sender = await event.get_sender()
        name = getattr(sender, "first_name", None) or "Member"
        card = progress_card(chat, event.sender_id, name, action == "profile")
        return await event.answer(card, alert=True)
    if action in GAME_NAMES:
        await event.answer()
        return await start_round(event, action)
    if action.startswith("preview:") and action[8:] in MOTION:
        await event.answer()
        return await preview(event, action[8:])
    if action == "poll":
        await event.answer()
        return await cmd_wyr(event)
    parse = "md"
    notice = None
    if action == "scores":
        text, buttons, parse = score_view(chat), game_buttons(), None
    elif action == "reactions":
        text = "🎬 **Reaction studio**\n\nPick a reaction below. Reply to someone with /hug or /kiss to send a request."
        buttons = reaction_buttons()
    elif action in ("board", "day", "all"):
        text, buttons = ranking_view(chat, action)
        if chat < 0:
            parse = None
    elif action in ("dir:0", "dir:1"):
        text, buttons = directory(int(action[-1]))
    elif action == "close":
        if getattr(event, "is_group", False) and not await is_admin(chat, event.sender_id):
            return await event.answer("Only admins can close a shared panel.", alert=True)
        text, buttons = "🌙 **Menu closed**  ·  Open again anytime.", [[Button.inline("↻ Open menu", b"start_back")]]
    elif action == "mine":
        if chat < 0:
            return await event.answer("Open My Stats in private chat.", alert=True)
        text, buttons = my_stats(event.sender_id), [[Button.inline("🆔 My ID", b"myid")], home_row()]
    elif action == "setup":
        text = (f"⚙️ **Group setup**\n{RULE}\n"
                "1. Choose a group below.\n2. Give Aviku only the permissions you need.\n"
                "3. Open /dashboard in that group.\n\n"
                "Pin messages for pins · Delete messages for purge · Ban users for mutes.")
        buttons = [[add_button()], [Button.inline("🛡 Admin guide", b"help:2")], home_row()]
    elif action == "about":
        text = (f"🌙 **{BOT_NAME}**  ·  About\n{RULE}\n"
                "Group moderation, conversation games and daily streaks.\n\n"
                "Scores come from messages recorded in each group. Personal totals are private.")
        buttons = [[Button.url("Privacy", REPOSITORY + "/blob/main/PRIVACY.md"),
                    Button.url("Source code", REPOSITORY)], home_row()]
    elif action in ("games", "truth", "dare"):
        text = "🎮 **Game night**\n\nWin rounds to climb the chat scoreboard. Or pick a prompt or poll."
        if action != "games":
            title, pool = ("🤔 Truth", TRUTH_POOL) if action == "truth" else ("😈 Dare", DARE_POOL)
            text = f"**{title}**\n\n{random.choice(pool)}"
        buttons = game_buttons()
    else:
        if not event.is_group:
            return await event.answer("Open /menu in a group you manage.", alert=True)
        if not await is_admin(chat, event.sender_id):
            return await event.answer("Only group admins can use these controls.", alert=True)
        if action.startswith("set:"):
            parts = action.split(":")
            if len(parts) != 3 or parts[1] not in OPTIONS or parts[2] not in OPTIONS[parts[1]][3]:
                return await event.answer("Invalid option.", alert=True)
            apply_option(chat, parts[1], parts[2])
            notice, action = "Saved", "admin"
        if action not in OPTIONS and action not in ("admin", "activity"):
            return await event.answer("Open /menu for current options.")
        text, buttons = admin_view(chat, action)
    await event.answer(notice)
    try:
        await event.edit(text, buttons=buttons, parse_mode=parse)
    except MessageNotModifiedError:
        pass


@client.on(command(pattern=r"^/menu(?:@\w+)?$"))
async def cmd_menu(event):
    sender = await event.get_sender()
    await event.reply(start_hero(getattr(sender, "first_name", None), event.chat_id), buttons=start_buttons(event.is_private))


@client.on(events.CallbackQuery(data=b"topics"))
async def cb_topics(event):
    text, buttons = directory()
    await event.answer()
    await event.edit(text, buttons=buttons)


@client.on(command(pattern=r"^/dashboard(?:@\w+)?$"))
async def cmd_dashboard(event):
    if not event.is_group:
        return await event.reply("Use /dashboard in a group you manage.")
    if not await require_admin(event):
        return
    text, buttons = dashboard_view(event.chat_id)
    await event.reply(text, buttons=buttons)


@client.on(command(pattern=r"^/start(?:@\w+)?(?:\s+true)?$"))
async def cmd_start(event):
    sender = await event.get_sender()
    name = getattr(sender, "first_name", "friend")
    await typing(event, 0.4)

    hero = start_hero(name, event.chat_id)
    media = await pick_media("start")
    if media:
        try:
            await event.reply(hero, file=media, buttons=start_buttons(event.is_private))
            return
        except Exception:
            pass
    await event.reply(hero, buttons=start_buttons(event.is_private))


@client.on(command(pattern=r"^/help(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_help(event):
    text, buttons = find_commands(event.pattern_match.group(1) or "")
    await event.reply(text, buttons=buttons)


@client.on(events.CallbackQuery(data=re.compile(rb"^help:(\d+)$")))
async def cb_help(event):
    page = int(event.pattern_match.group(1))
    if page < 1:
        page = TOTAL_HELP_PAGES
    if page > TOTAL_HELP_PAGES:
        page = 1
    try:
        await event.edit(help_page_text(page), buttons=help_page_buttons(page))
    except Exception:
        pass
    await event.answer()


@client.on(events.CallbackQuery(data=b"start_back"))
async def cb_start_back(event):
    sender = await event.get_sender()
    name = getattr(sender, "first_name", "friend")
    try:
        await event.edit(start_hero(name, event.chat_id), buttons=start_buttons(event.is_private))
    except Exception:
        pass
    await event.answer()


@client.on(events.CallbackQuery(data=b"noop"))
async def cb_noop(event):
    await event.answer()


@client.on(events.CallbackQuery(data=b"myid"))
async def cb_myid(event):
    await event.answer(f"Your ID: {event.sender_id}", alert=True)


@client.on(events.CallbackQuery(data=b"fun"))
async def cb_fun(event):
    await event.answer("Try /hug /kiss /sex /dance!", alert=True)


@client.on(events.CallbackQuery(data=b"admin"))
async def cb_admin(event):
    if await is_admin(event.chat_id, event.sender_id):
        await event.answer("You're an admin 👑", alert=True)
    else:
        await event.answer("You're not an admin here.", alert=True)


@client.on(command(pattern=r"^/id(?:@\w+)?$"))
async def cmd_id(event):
    chat = await event.get_chat()
    fields = [
        ("Chat", f"`{event.chat_id}`"),
        ("You", f"`{event.sender_id}`"),
        ("Type", type(chat).__name__),
    ]
    if event.is_reply:
        msg = await event.get_reply_message()
        if msg and msg.sender_id:
            fields.append(("Replied", f"`{msg.sender_id}`"))
    await event.reply(info("Identity", fields))


@client.on(command(pattern=r"^/uptime(?:@\w+)?$"))
async def cmd_uptime(event):
    await event.reply(info("Uptime", [
        ("Duration", humanize_uptime(time.time() - START_TIME)),
        ("Started", datetime.fromtimestamp(START_TIME).strftime("%Y-%m-%d %H:%M")),
    ]))

# ═══════════════════════════════════════════════════════════
# BOT STATISTICS — superadmin only
# ═══════════════════════════════════════════════════════════

def _is_superadmin(user_id: int) -> bool:
    return user_id in SUPERADMINS


def tracked_groups():
    # Bots cannot enumerate dialogs. Count groups with locally recorded activity.
    return cur.execute("""
        SELECT chat_id, SUM(total_messages) AS messages
        FROM user_stats WHERE chat_id < 0
        GROUP BY chat_id ORDER BY messages DESC, chat_id
    """).fetchall()


async def _group_stats(event, sub):
    chat = event.chat_id
    users, messages = cur.execute("""
        SELECT COUNT(*), COALESCE(SUM(total_messages), 0)
        FROM user_stats WHERE chat_id=?
    """, (chat,)).fetchone()
    active, today = cur.execute("""
        SELECT COUNT(*), COALESCE(SUM(today_count), 0)
        FROM streaks WHERE chat_id=? AND last_counted=?
    """, (chat, _today_str())).fetchone()
    fields = [("Tracked members", str(users)), ("Messages", str(messages))]
    if sub == "groups":
        fields.insert(0, ("This group", f"`{chat}`"))
    elif sub == "users":
        fields = [fields[0], ("Active today", str(active))]
    elif sub == "active":
        fields = [("Active today", str(active)), ("Messages today", str(today))]
    else:
        fields += [("Active today", str(active)), ("Messages today", str(today))]
    await event.reply(info("Group stats · UTC", fields))


@client.on(command(pattern=r"^/stats(?:@\w+)?(?:\s+(\w+))?$"))
async def cmd_stats(event):
    sub = (event.pattern_match.group(1) or "").lower()
    if event.is_group:
        if await require_admin(event):
            await _group_stats(event, sub)
        return
    if not event.is_private or not _is_superadmin(event.sender_id):
        return await event.reply(error("Permission denied", "Global stats require a configured bot owner."))

    if sub == "groups":
        return await _stats_groups(event)
    if sub == "users":
        return await _stats_users(event)
    if sub == "active":
        return await _stats_active(event)

    # Default: full stats panel
    await _stats_full(event)


async def _stats_full(event):
    try:
        me = await client.get_me()
        now = datetime.now(timezone.utc)
        uptime = humanize_uptime((now - datetime.fromtimestamp(START_TIME, tz=timezone.utc)).total_seconds())
        started = datetime.fromtimestamp(START_TIME).strftime("%Y-%m-%d %H:%M")

        # Groups
        groups = len(tracked_groups())

        # DB stats
        cur.execute("SELECT COALESCE(SUM(total_messages), 0) AS c FROM user_stats")
        total_msgs = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM filters")
        filters = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM warnings WHERE count > 0")
        warns = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM afk")
        afk_count = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(DISTINCT chat_id) AS c FROM locks")
        locks = cur.fetchone()["c"]

        # Family
        cur.execute("SELECT COUNT(*) AS c FROM marriages")
        marriages = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM adoptions")
        adoptions = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM friendships")
        friendships = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM siblingship WHERE kind='brother'")
        brothers = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM siblingship WHERE kind='sister'")
        sisters = cur.fetchone()["c"]

        # Engagement
        cur.execute("SELECT COUNT(*) AS c FROM streaks WHERE current > 0")
        active_streaks = cur.fetchone()["c"]

        cur.execute("SELECT COALESCE(MAX(longest), 0) AS c FROM streaks")
        longest_streak = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM waifu_daily")
        waifus_today = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(*) AS c FROM couple_daily")
        couples_today = cur.fetchone()["c"]

        ARROW = "⟶"

        lines = []
        lines.append("╭━━━━━━━━━━━━━━━━━━━━━━━━━╮")
        lines.append("┃  📊  **BOT STATISTICS**  📊  ┃")
        lines.append("╰━━━━━━━━━━━━━━━━━━━━━━━━━╯")
        lines.append("")

        lines.append(f"  {ARROW}  🤖  **NAME:** {BOT_NAME}")
        lines.append(f"  {ARROW}  🆔  **USERNAME:** @{me.username or me.id}")
        lines.append(f"  {ARROW}  ⏱  **UPTIME:** {uptime}")
        lines.append(f"  {ARROW}  📅  **STARTED:** {started}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("       💬  **ACTIVITY**")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("")

        lines.append(f"  {ARROW}  👥  **TRACKED GROUPS:** {groups}")
        lines.append(f"  {ARROW}  💬  **TOTAL MESSAGES:** {total_msgs:,}")
        lines.append(f"  {ARROW}  🎯  **FILTERS:** {filters}")
        lines.append(f"  {ARROW}  ⚠️  **WARNINGS:** {warns}")
        lines.append(f"  {ARROW}  💤  **AFK USERS:** {afk_count}")
        lines.append(f"  {ARROW}  🔒  **ACTIVE LOCKS:** {locks}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("       👪  **FAMILY**")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("")

        lines.append(f"  {ARROW}  💍  **MARRIAGES:** {marriages}")
        lines.append(f"  {ARROW}  👶  **ADOPTIONS:** {adoptions}")
        lines.append(f"  {ARROW}  🤝  **FRIENDSHIPS:** {friendships}")
        lines.append(f"  {ARROW}  🤜  **BROTHERS:** {brothers}")
        lines.append(f"  {ARROW}  🤛  **SISTERS:** {sisters}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("       📈  **ENGAGEMENT**")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("")

        lines.append(f"  {ARROW}  🔥  **ACTIVE STREAKS:** {active_streaks}")
        lines.append(f"  {ARROW}  🏆  **LONGEST STREAK:** {longest_streak} days")
        lines.append(f"  {ARROW}  💖  **WAIFUS TODAY:** {waifus_today}")
        lines.append(f"  {ARROW}  🎀  **COUPLES TODAY:** {couples_today}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"     ⚜️  _{BOT_NAME}_  ·  /help")

        await event.reply("\n".join(lines))
    except Exception as e:
        await event.reply(error("Stats failed", str(e)))


async def _stats_groups(event):
    try:
        ARROW = "⟶"
        lines = []
        groups = tracked_groups()

        lines.append("╭━━━━━━━━━━━━━━━━━━━━━━━━━╮")
        lines.append(f"┃  👥  **GROUPS**  ·  {len(groups)}  👥  ┃")
        lines.append("╰━━━━━━━━━━━━━━━━━━━━━━━━━╯")
        lines.append("")

        if not groups:
            lines.append(f"  {ARROW}  _No groups yet_")
        else:
            for gid, messages in groups[:20]:
                lines.append(f"  {ARROW}  `{gid}` · {messages} messages")
            if len(groups) > 20:
                lines.append(f"  {ARROW}  ... and {len(groups) - 20} more")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"     ⚜️  _{BOT_NAME}_  ·  /help")

        await event.reply("\n".join(lines))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


async def _stats_users(event):
    try:
        ARROW = "⟶"

        cur.execute("SELECT COUNT(DISTINCT user_id) AS c FROM user_stats")
        total_users = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(DISTINCT user_id) AS c FROM streaks WHERE current > 0")
        active_users = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(DISTINCT user_id) AS c FROM warnings WHERE count > 0")
        warned_users = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(DISTINCT user_id) AS c FROM afk")
        afk_users = cur.fetchone()["c"]

        cur.execute("SELECT COUNT(DISTINCT user1_id) AS c FROM marriages")
        married = cur.fetchone()["c"]
        # Marriages has user1_id unique per chat, so count both sides
        cur.execute("SELECT COUNT(*) AS c FROM marriages")
        married_rows = cur.fetchone()["c"]
        married_total = married_rows * 2  # each marriage has 2 spouses

        cur.execute("SELECT COUNT(DISTINCT child_id) AS c FROM adoptions")
        adopted_users = cur.fetchone()["c"]

        lines = []
        lines.append("╭━━━━━━━━━━━━━━━━━━━━━━━━━╮")
        lines.append("┃  👤  **USERS**  ·  Stats  👤  ┃")
        lines.append("╰━━━━━━━━━━━━━━━━━━━━━━━━━╯")
        lines.append("")

        lines.append(f"  {ARROW}  👥  **TOTAL TRACKED:** {total_users}")
        lines.append(f"  {ARROW}  🔥  **ACTIVE (has streak):** {active_users}")
        lines.append(f"  {ARROW}  ⚠️  **WARNED:** {warned_users}")
        lines.append(f"  {ARROW}  💤  **AFK NOW:** {afk_users}")
        lines.append(f"  {ARROW}  💍  **MARRIED:** {married_total}")
        lines.append(f"  {ARROW}  👶  **ADOPTED:** {adopted_users}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"     ⚜️  _{BOT_NAME}_  ·  /help")

        await event.reply("\n".join(lines))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


async def _stats_active(event):
    try:
        ARROW = "⟶"
        today = _today_str()

        # Streak updates today (users who hit 50 today)
        cur.execute(
            "SELECT COUNT(*) AS c FROM streaks WHERE last_streak_day = ?",
            (today,)
        )
        streak_updates = cur.fetchone()["c"]

        # Waifu picks today (rows whose set_at is today)
        cur.execute(
            "SELECT COUNT(*) AS c FROM waifu_daily WHERE date(set_at, 'unixepoch') = ?",
            (today,)
        )
        waifu_picks = cur.fetchone()["c"]

        # Couple picks today
        cur.execute(
            "SELECT COUNT(*) AS c FROM couple_daily WHERE date(set_at, 'unixepoch') = ?",
            (today,)
        )
        couple_picks = cur.fetchone()["c"]

        # Messages today — approximate using today_count sum
        cur.execute("SELECT COALESCE(SUM(today_count), 0) AS c FROM streaks WHERE last_counted = ?",
                    (today,))
        msgs_today = cur.fetchone()["c"]

        # Unique active users today
        cur.execute("SELECT COUNT(DISTINCT user_id) AS c FROM streaks WHERE last_counted = ?",
                    (today,))
        active_users = cur.fetchone()["c"]

        lines = []
        lines.append("╭━━━━━━━━━━━━━━━━━━━━━━━━━╮")
        lines.append("┃  ⚡  **ACTIVE TODAY**  ⚡  ┃")
        lines.append("╰━━━━━━━━━━━━━━━━━━━━━━━━━╯")
        lines.append("")

        lines.append(f"  {ARROW}  💬  **MESSAGES:** {msgs_today:,}")
        lines.append(f"  {ARROW}  👤  **UNIQUE USERS:** {active_users}")
        lines.append(f"  {ARROW}  🔥  **STREAK UPDATES:** {streak_updates}")
        lines.append(f"  {ARROW}  💖  **WAIFU PICKS:** {waifu_picks}")
        lines.append(f"  {ARROW}  🎀  **COUPLE PICKS:** {couple_picks}")

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"     ⚜️  _{BOT_NAME}_  ·  /help")

        await event.reply("\n".join(lines))
    except Exception as e:
        await event.reply(error("Failed", str(e)))

# ═══════════════════════════════════════════════════════════
# ADMIN — /promote and /demote
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/promote(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_promote(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/promote @username` or reply to a message"))
    try:
        rights = ChatAdminRights(
            change_info=True, delete_messages=True, ban_users=True,
            invite_users=True, pin_messages=True, add_admins=False,
            manage_call=True, other=True,
        )
        await client(EditAdminRequest(chat_id, uid, rights, "Admin"))
        await log_action("Promote", await event.get_sender(), name)
        sender = await event.get_sender()
        await event.reply(action_line("👑", sender.first_name, "promoted", name)
                          + f"\n\n*{flavor('promote')}*")
    except Exception as e:
        await event.reply(error("Failed", f"`{e}`"))


@client.on(command(pattern=r"^/demote(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_demote(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/demote @username` or reply to a message"))
    try:
        empty = ChatAdminRights(
            change_info=False, delete_messages=False, ban_users=False,
            invite_users=False, pin_messages=False, add_admins=False,
            manage_call=False, other=False,
        )
        await client(EditAdminRequest(chat_id, uid, empty, ""))
        await log_action("Demote", await event.get_sender(), name)
        sender = await event.get_sender()
        await event.reply(action_line("⬇️", sender.first_name, "demoted", name))
    except Exception as e:
        await event.reply(error("Failed", f"`{e}`"))


@client.on(command(pattern=r"^/adminlist(?:@\w+)?$"))
async def cmd_adminlist(event):
    chat_id = event.chat_id
    try:
        admins = []
        async for u in client.iter_participants(chat_id):
            try:
                p = await client.get_permissions(chat_id, u.id)
                if p.is_admin or p.is_creator:
                    rank = "Creator" if p.is_creator else "Admin"
                    admins.append(f"{mention(u.id, u.first_name or str(u.id))} — {rank}")
            except Exception:
                continue
        if not admins:
            return await event.reply(error("No admins found"))
        await event.reply(list_panel("👑", "Admins", admins))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


# ═══════════════════════════════════════════════════════════
# ANTI-SPAM
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/antiflood(?:@\w+)?(?:\s+(\w+))?(?:\s+(\d+))?$"))
async def cmd_antiflood(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    mode = (event.pattern_match.group(1) or "").lower()
    n = event.pattern_match.group(2)
    if mode == "on":
        if n and (len(n) > 4 or int(n) < 2):
            return await event.reply("Choose a limit from 2 to 9999 messages per 10 seconds.")
        limit = int(n) if n else 5
        set_setting(chat_id, "antiflood", limit)
        return await event.reply(success("Anti-flood ON", [("Limit", f"{limit} msgs / 10s")]))
    if mode == "off":
        del_setting(chat_id, "antiflood")
        return await event.reply(success("Anti-flood OFF"))
    cur_l = get_setting(chat_id, "antiflood")
    state = f"ON ({cur_l}/10s)" if cur_l else "OFF"
    await event.reply(info("Anti-flood", [("Status", state), ("Usage", "`/antiflood on 5`")]))


@client.on(command(pattern=r"^/antiraid(?:@\w+)?(?:\s+(\w+))?$"))
async def cmd_antiraid(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    mode = (event.pattern_match.group(1) or "").lower()
    if mode == "on":
        set_setting(chat_id, "antiraid", 1)
        return await event.reply(success("Anti-raid ON", [("Alert only", "5 distinct joins in 60s · no automatic bans")]))
    if mode == "off":
        del_setting(chat_id, "antiraid")
        _join_windows.pop(chat_id, None)
        return await event.reply(success("Anti-raid OFF"))
    state = "ON" if get_setting(chat_id, "antiraid") else "OFF"
    await event.reply(info("Anti-raid", [("Status", state)]))


_flood_tracker: dict[tuple, list] = {}


@client.on(events.NewMessage)
async def antiflood_watch(event):
    if not event.is_group:
        return
    limit = get_setting(event.chat_id, "antiflood")
    if not limit:
        return
    if await is_admin(event.chat_id, event.sender_id):
        return
    key = (event.chat_id, event.sender_id)
    now = time.time()
    arr = _flood_tracker.setdefault(key, [])
    arr.append(now)
    arr[:] = [t for t in arr if now - t < 10]
    if len(arr) >= int(limit):
        try:
            until = int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())
            await apply_mute(event.chat_id, event.sender_id, until=until)
            await event.reply(success("Muted", [("Reason", "Flood"), ("Duration", "10m")]))
        except Exception:
            pass
        _flood_tracker[key] = []


# ═══════════════════════════════════════════════════════════
# BAN / KICK / FUCK / MUTE / UNBAN
# ═══════════════════════════════════════════════════════════

async def _send(event, text: str, buttons=None):
    try:
        await client.send_message(event.chat_id, text, buttons=buttons)
    except Exception:
        await event.reply(text, buttons=buttons)


async def _ban_like(event, flavor_key: str, label: str, icon: str):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", f"`/{flavor_key} @username` or reply"))
    try:
        await apply_ban(chat_id, uid)
        await log_action(label, await event.get_sender(), name)
        sender = await event.get_sender()
        buttons = [[Button.inline("🌙 Unban", f"unban:{uid}".encode())]]
        await _send(event,
                    action_line(icon, sender.first_name, "banned" if label.lower() == "ban" else f"{label.lower()}ed", name)
                    + f"\n\n*{flavor(flavor_key)}*",
                    buttons=buttons)
    except Exception as e:
        await event.reply(error("Failed", str(e)))


@client.on(command(pattern=r"^/ban(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_ban(event):
    await _ban_like(event, "ban", "Ban", "🔨")


@client.on(command(pattern=r"^/fuck(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_fuck(event):
    await _ban_like(event, "fuck", "Fuck", "💀")


@client.on(command(pattern=r"^/kick(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_kick(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/kick @username` or reply"))
    try:
        await client.kick_participant(chat_id, uid)
        await log_action("Kick", await event.get_sender(), name)
        sender = await event.get_sender()
        await _send(event,
                    action_line("👢", sender.first_name, "kicked", name)
                    + f"\n\n*{flavor('kick')}*")
    except Exception as e:
        await event.reply(error("Failed", str(e)))


def mute_buttons(uid):
    return [[Button.inline("🔊 Unmute", f"restore:{uid}".encode()), tap("Settings", "admin")]]


@client.on(events.CallbackQuery(data=re.compile(rb"^restore:(\d+)$")))
async def restore_voice(event):
    if not await is_admin(event.chat_id, event.sender_id):
        return await event.answer("Only admins can unmute members.", alert=True)
    uid = int(event.pattern_match.group(1))
    from telethon.tl.functions.channels import GetParticipantRequest
    try:
        participant = (await client(GetParticipantRequest(event.chat_id, uid))).participant
        rights = getattr(participant, "banned_rights", None)
        if not rights or rights.view_messages or not rights.send_messages:
            return await event.answer("No active mute to remove.", alert=True)
        rights.send_messages = False
        if hasattr(rights, "send_plain"):
            rights.send_plain = False
        await client(EditBannedRequest(event.chat_id, uid, rights))
    except Exception:
        return await event.answer("Could not unmute. Check my permissions.", alert=True)
    await event.answer("Unmuted")
    sender = await event.get_sender()
    await event.edit(action_line("🔊", sender.first_name, "unmuted", str(uid)), buttons=None)
    await log_action("Unmute", sender, str(uid))


@client.on(command(pattern=r"^/mute(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_mute(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/mute @username` or reply"))
    try:
        await apply_mute(chat_id, uid)
        await log_action("Mute", await event.get_sender(), name)
        sender = await event.get_sender()
        await _send(event,
                    action_line("🔇", sender.first_name, "muted", name)
                    + f"\n\n__{flavor('mute')}__", buttons=mute_buttons(uid))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


@client.on(command(pattern=r"^/tmute(?:@\w+)?(?:\s+(\d+[smhd]))?(?:\s+(.+))?$"))
async def cmd_tmute(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    tstr = event.pattern_match.group(1)
    if not tstr:
        return await event.reply(error("Usage", "`/tmute 10m @user` or reply"))
    secs = parse_time(tstr) if len(tstr) <= 10 else None
    if not secs or not 60 <= secs <= 365 * 86400:
        return await event.reply(error("Bad duration", "Choose 1 minute to 365 days, e.g. /tmute 10m @user"))
    uid, name = await resolve_target(event, argument=event.pattern_match.group(2) or "")
    if not uid:
        return await event.reply(error("Usage", "`/tmute 10m @username` or reply"))
    until = int((datetime.now(timezone.utc) + timedelta(seconds=secs)).timestamp())
    try:
        await apply_mute(chat_id, uid, until=until)
        await log_action("TMute", await event.get_sender(), name, extra=f"for {tstr}")
        sender = await event.get_sender()
        await _send(event, action_line("🔇", sender.first_name, "muted", name) + f"\n• Duration: {tstr}", buttons=mute_buttons(uid))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


@client.on(command(pattern=r"^/unban(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_unban(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/unban @username` or reply"))
    try:
        await apply_unmute(chat_id, uid)
        await log_action("Unban", await event.get_sender(), name)
        sender = await event.get_sender()
        await _send(event, action_line("🌙", sender.first_name, "unbanned", name))
    except Exception as e:
        await event.reply(error("Failed", str(e)))

@client.on(command(pattern=r"^/unmute(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_unmute(event):
    """Remove mute (send_messages restriction), but keep ban restrictions intact."""
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/unmute @username` or reply"))

    try:
        # Get current banned rights and only lift send_messages
        from telethon.tl.functions.channels import GetParticipantRequest
        try:
            participant = await client(GetParticipantRequest(chat_id, uid))
            current = participant.participant
        except Exception:
            current = None

        # Simpler approach: just reset send_messages to False, keep others as-is
        # Fetch current state via get_permissions
        perms = await client.get_permissions(chat_id, uid)

        # Build new rights — remove mute only
        # Keep view_messages restriction if banned (view_messages=True means banned)
        view_banned = not perms.is_admin and not getattr(perms, "view_messages", True)

        rights = ChatBannedRights(
            until_date=0,
            view_messages=view_banned,  # keep ban if user was banned
            send_messages=False,         # unmute
            send_media=False,
            send_stickers=False,
            send_gifs=False,
            send_games=False,
            send_inline=False,
            embed_links=False,
        )
        await client(EditBannedRequest(chat_id, uid, rights))
        await log_action("Unmute", await event.get_sender(), name)
        sender = await event.get_sender()
        await event.reply(action_line("🔊", sender.first_name, "unmuted", name))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


@client.on(events.CallbackQuery(data=re.compile(rb"^unban:(\d+)$")))
async def cb_unban(event):
    if not await is_admin(event.chat_id, event.sender_id):
        return await event.answer("Only admins can unban members.", alert=True)
    uid = int(event.pattern_match.group(1))
    try:
        await apply_unmute(event.chat_id, uid)
        await event.answer("Unbanned ✅")
        try:
            await event.edit(f"🌙 User `{uid}` unbanned")
        except Exception:
            pass
    except Exception as e:
        await event.answer(f"Failed: {e}", alert=True)


# ═══════════════════════════════════════════════════════════
# FILTERS
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/filters(?:@\w+)?$"))
async def cmd_filters(event):
    chat_id = event.chat_id
    cur.execute("SELECT keyword, media_type FROM filters WHERE chat_id=?", (chat_id,))
    rows = cur.fetchall()
    if not rows:
        return await event.reply(error("No filters set"))
    items = [f"`{r['keyword']}`" for r in rows]
    await event.reply(list_panel("🔎", "Filters", items))


@client.on(command(pattern=r"^/filter(?:@\w+)?\s+(\S+)(?:\s+(.+))?$"))
async def cmd_filter(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    kw = event.pattern_match.group(1).lower()
    inline_resp = event.pattern_match.group(2)
    text = inline_resp
    media_type = None
    file_ref = None

    if event.is_reply:
        msg = await event.get_reply_message()
        if msg:
            if not text and msg.message:
                text = msg.message
            if msg.media:
                media_type = type(msg.media).__name__
                file_ref = f"msg:{chat_id}:{msg.id}"

    if not text and not file_ref:
        return await event.reply(error("Usage", "`/filter kw response` or reply to a message"))

    cur.execute(
        "INSERT OR REPLACE INTO filters(chat_id,keyword,text,media_type,file_id) VALUES(?,?,?,?,?)",
        (chat_id, kw, text, media_type, file_ref),
    )
    conn.commit()
    fields = [("Keyword", f"`{kw}`")]
    if media_type:
        fields.append(("Media", media_type))
    await event.reply(success("Filter saved", fields))


@client.on(command(pattern=r"^/stop(?:@\w+)?\s+(.+)$"))
async def cmd_stop_filter(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    kw = event.pattern_match.group(1).lower()
    cur.execute("DELETE FROM filters WHERE chat_id=? AND keyword=?", (chat_id, kw))
    conn.commit()
    if cur.rowcount:
        await event.reply(success(f"Filter removed: {kw}"))
    else:
        await event.reply(error(f"No filter `{kw}`"))


# ═══════════════════════════════════════════════════════════
# PINS
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/pin(?:@\w+)?$"))
async def cmd_pin(event):
    if not await require_admin(event):
        return
    if not event.is_reply:
        return await event.reply(error("Reply to a message to pin it"))
    msg = await event.get_reply_message()
    if not msg:
        return await event.reply(error("The original message is no longer available."))
    try:
        await client.pin_message(event.chat_id, msg.id, notify=False)
        await event.reply(success("Pinned"))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


@client.on(command(pattern=r"^/unpin(?:@\w+)?$"))
async def cmd_unpin(event):
    if not await require_admin(event):
        return
    try:
        await client.unpin_message(event.chat_id)
        await event.reply(success("Unpinned"))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


# ═══════════════════════════════════════════════════════════
# LOCKS
# ═══════════════════════════════════════════════════════════

LOCK_TYPES = {
    "links": dict(embed_links=True),
    "media": dict(send_media=True),
    "stickers": dict(send_stickers=True),
    "gifs": dict(send_gifs=True),
    "games": dict(send_games=True),
    "inline": dict(send_inline=True),
    "polls": dict(send_polls=True),
}


async def _group_rights(chat_id):
    chat = await client.get_entity(chat_id)
    return chat.default_banned_rights or ChatBannedRights(until_date=0)


@client.on(command(pattern=r"^/locks(?:@\w+)?$"))
async def cmd_locks(event):
    if not await require_admin(event):
        return
    try:
        rights = await _group_rights(event.chat_id)
    except Exception:
        return await event.reply(error("Cannot read group permissions", "Check my group access."))
    active = [name for name, flags in LOCK_TYPES.items()
              if any(getattr(rights, flag, False) for flag in flags)]
    await event.reply(success("Group locks", [
        ("Messaging", "Admins only" if rights.send_messages else "Open"),
        ("Locked types", ", ".join(active) or "None"),
        ("Available", ", ".join(LOCK_TYPES)),
    ]))


@client.on(command(pattern=r"^/lock(?:@\w+)?\s+(\w+)$"))
async def cmd_lock(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    t = event.pattern_match.group(1).lower()
    if t not in LOCK_TYPES:
        return await event.reply(error(f"Unknown lock", f"Try: {', '.join(LOCK_TYPES)}"))
    try:
        rights = await _group_rights(chat_id)
        for flag in LOCK_TYPES[t]:
            setattr(rights, flag, True)
        await client(EditChatDefaultBannedRightsRequest(chat_id, rights))
    except Exception:
        return await event.reply(error("Could not lock " + t, "Check my permission to restrict members."))
    cur.execute("INSERT OR IGNORE INTO locks VALUES(?,?)", (chat_id, t))
    conn.commit()
    await event.reply(success(f"Locked: {t}"))


@client.on(command(pattern=r"^/lockall(?:@\w+)?$"))
async def cmd_lockall(event):
    """Lock the entire chat — only admins can send messages."""
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    try:
        rights = ChatBannedRights(
            until_date=0,
            send_messages=True,
            send_media=True,
            send_stickers=True,
            send_gifs=True,
            send_games=True,
            send_inline=True,
            embed_links=True,
            send_polls=True,
        )
        await client(EditChatDefaultBannedRightsRequest(chat_id, rights))
        await event.reply(success("Chat locked", [("Note", "Only admins can send messages")]))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


@client.on(command(pattern=r"^/unlockall(?:@\w+)?$"))
async def cmd_unlockall(event):
    """Fully unlock the chat — everyone can send anything."""
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    try:
        await client(EditChatDefaultBannedRightsRequest(chat_id, ChatBannedRights(until_date=0)))
        cur.execute("DELETE FROM locks WHERE chat_id=?", (chat_id,))
        conn.commit()
        await event.reply(success("Chat unlocked"))
    except Exception as e:
        await event.reply(error("Failed", str(e)))


# ═══════════════════════════════════════════════════════════
# TAG ALL
# ═══════════════════════════════════════════════════════════

_tag_cancel: set[int] = set()


@client.on(command(pattern=r"^/tagall(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_tagall(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    text = event.pattern_match.group(1) or "📣 Attention everyone!"
    _tag_cancel.discard(chat_id)

    async def run():
        try:
            batch = []
            async for u in client.iter_participants(chat_id):
                if u.bot or u.deleted:
                    continue
                batch.append(mention(u.id, u.first_name or "user"))
                if len(batch) >= 5:
                    if chat_id in _tag_cancel:
                        return
                    await client.send_message(chat_id, f"{text}\n" + " ".join(batch))
                    batch = []
                    await asyncio.sleep(1.5)
            if batch:
                await client.send_message(chat_id, f"{text}\n" + " ".join(batch))
        except Exception as e:
            await client.send_message(chat_id, error("Tag failed", str(e)))

    asyncio.create_task(run())
    await event.reply(success("Tagging started", [("Note", "use /cancel to stop")]))


@client.on(command(pattern=r"^/cancel(?:@\w+)?$"))
async def cmd_cancel(event):
    _tag_cancel.add(event.chat_id)
    await event.reply(success("Tagging cancelled"))


# ═══════════════════════════════════════════════════════════
# WARNINGS
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/setwarns(?:@\w+)?\s+(\d+)$"))
async def cmd_setwarns(event):
    if not await require_admin(event):
        return
    n = int(event.pattern_match.group(1))
    if n < 1 or n > 20:
        return await event.reply(error("Invalid", "Choose 1–20"))
    set_setting(event.chat_id, "warn_limit", n)
    await event.reply(success(f"Warn limit set to {n}"))


def warn_limit(chat_id: int) -> int:
    return int(get_setting(chat_id, "warn_limit", 3))


@client.on(command(pattern=r"^/warn(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_warn(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/warn @username` or reply"))
    cur.execute("INSERT OR IGNORE INTO warnings VALUES(?,?,0)", (chat_id, uid))
    cur.execute("UPDATE warnings SET count=count+1 WHERE chat_id=? AND user_id=?", (chat_id, uid))
    conn.commit()
    cur.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?", (chat_id, uid))
    count = cur.fetchone()["count"]
    limit = warn_limit(chat_id)
    bar = "▰" * count + "▱" * max(0, limit - count)

    if count >= limit:
        try:
            await apply_mute(chat_id, uid)
            cur.execute("UPDATE warnings SET count=0 WHERE chat_id=? AND user_id=?", (chat_id, uid))
            conn.commit()
            await log_action("Warn-limit mute", await event.get_sender(), name)
            return await _send(event,
                f"⚠️ **{name}** muted — warn limit\n\n  {BULLET} {bar} {limit}/{limit}")
        except Exception as e:
            return await event.reply(error("Failed", str(e)))

    await event.reply(
        f"⚠️ **{name}** warned — {count}/{limit}\n\n  {BULLET} {bar}"
    )


@client.on(command(pattern=r"^/unwarn(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_unwarn(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/unwarn @username` or reply"))
    cur.execute("UPDATE warnings SET count=MAX(count-1,0) WHERE chat_id=? AND user_id=?",
                (chat_id, uid))
    conn.commit()
    cur.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?", (chat_id, uid))
    row = cur.fetchone()
    count = row["count"] if row else 0
    limit = warn_limit(chat_id)
    bar = "▰" * count + "▱" * max(0, limit - count)
    await event.reply(f"✅ **{name}** unwarned — {count}/{limit}\n\n  {BULLET} {bar}")


# ═══════════════════════════════════════════════════════════
# PURGE
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/purge(?:@\w+)?(?:\s+(\d+))?$"))
async def cmd_purge(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    n_arg = event.pattern_match.group(1)
    ids: list[int] = []

    if event.is_reply:
        # Reply-based purge — use message IDs directly (no history fetch)
        reply = await event.get_reply_message()

        if not reply:
            return await event.reply(error("The original message is no longer available."))
        # Deleted from reply to command message
        start = reply.id
        end = event.message.id

        if end <= start:
            return await event.reply(error("Can't purge — reply is newer than command"))

        # Build ID range (supergroup IDs are sequential)
        ids = list(range(start, end + 1))

    elif n_arg:
        # /purge 50 — delete last N by counting backwards from command
        n = min(int(n_arg), 100)
        end = event.message.id
        start = max(1, end - n)
        ids = list(range(start, end + 1))

    else:
        return await event.reply(error("Usage", "Reply to a message or use `/purge 50`"))

    if not ids:
        return await event.reply(error("Nothing to purge"))

    # Delete in chunks of 100
    deleted = 0
    failed = 0
    for i in range(0, len(ids), 100):
        chunk = ids[i:i+100]
        try:
            await client.delete_messages(chat_id, chunk)
            deleted += len(chunk)
        except Exception:
            for mid in chunk:
                try:
                    await client.delete_messages(chat_id, mid)
                    deleted += 1
                except Exception:
                    failed += 1

    notice = await event.reply(
        success(f"Purged {deleted} messages")
        + (f"\n\n  {BULLET} Failed: {failed} (older than 48h or not deletable)" if failed else "")
    )
    await asyncio.sleep(3)
    try:
        await notice.delete()
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════
# GREETINGS — welcome + goodbye with photo/GIF/video
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/setwelcome(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_setwelcome(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    text = event.pattern_match.group(1)
    media_ref = None
    media_kind = None

    if event.is_reply:
        msg = await event.get_reply_message()
        if msg:
            if not text and msg.message:
                text = msg.message
            if msg.photo:
                media_kind = "photo"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.video:
                media_kind = "video"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.gif:
                media_kind = "gif"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.document:
                media_kind = "document"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.sticker:
                media_kind = "sticker"
                media_ref = f"msg:{chat_id}:{msg.id}"

    if not text and not media_ref:
        return await event.reply(error("Usage",
            "`/setwelcome text` or reply to a photo/GIF/video"))

    fields = []
    if text:
        set_setting(chat_id, "welcome_text", text)
        fields.append(("Text", "set"))
    if media_ref:
        set_setting(chat_id, "welcome_media", media_ref)
        fields.append(("Media", media_kind))
    set_setting(chat_id, "greetings", "on")
    await event.reply(success("Welcome saved", fields))


@client.on(command(pattern=r"^/setgoodbye(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_setgoodbye(event):
    if not await require_admin(event):
        return
    chat_id = event.chat_id
    text = event.pattern_match.group(1)
    media_ref = None
    media_kind = None

    if event.is_reply:
        msg = await event.get_reply_message()
        if msg:
            if not text and msg.message:
                text = msg.message
            if msg.photo:
                media_kind = "photo"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.video:
                media_kind = "video"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.gif:
                media_kind = "gif"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.document:
                media_kind = "document"
                media_ref = f"msg:{chat_id}:{msg.id}"
            elif msg.sticker:
                media_kind = "sticker"
                media_ref = f"msg:{chat_id}:{msg.id}"

    if not text and not media_ref:
        return await event.reply(error("Usage",
            "`/setgoodbye text` or reply to a photo/GIF/video"))

    fields = []
    if text:
        set_setting(chat_id, "goodbye_text", text)
        fields.append(("Text", "set"))
    if media_ref:
        set_setting(chat_id, "goodbye_media", media_ref)
        fields.append(("Media", media_kind))
    set_setting(chat_id, "greetings", "on")
    await event.reply(success("Goodbye saved", fields))


@client.on(command(pattern=r"^/off(?:@\w+)?$"))
async def cmd_off(event):
    if not await require_admin(event):
        return
    set_setting(event.chat_id, "greetings", "off")
    await event.reply(success("Greetings disabled"))


def _fmt_greeting(template: str, user, chat) -> str:
    return (
        template
        .replace("{mention}", mention(user.id, user.first_name or "user"))
        .replace("{name}", user.first_name or "user")
        .replace("{id}", str(user.id))
        .replace("{chat}", getattr(chat, "title", "the group"))
    )


_join_seen: dict[tuple, float] = {}


async def _send_stored_media(chat_id: int, ref: str, caption: str) -> bool:
    """Re-send a stored msg:<chat>:<id> reference."""
    try:
        _, src_chat, src_id = ref.split(":")
        src_msg = await client.get_messages(int(src_chat), ids=int(src_id))
        if src_msg and src_msg.media:
            await client.send_file(chat_id, src_msg.media, caption=caption or None)
            return True
    except Exception as e:
        log(f"[stored media failed] {ref}: {e}")
    return False


_join_windows = {}


def join_surge(chat, ids, now):
    recent, until = _join_windows.get(chat, ({}, 0))
    if now < until:
        return False
    recent = {uid: t for uid, t in recent.items() if now - t < 60}
    recent.update({uid: now for uid in ids if uid})
    if len(recent) >= 5:
        _join_windows[chat] = ({}, now + 300)
        return True
    _join_windows[chat] = (recent, 0)
    return False


@client.on(events.ChatAction)
async def on_chat_action(event):
    if not event.is_group:
        return
    chat_id = event.chat_id
    if (event.user_joined or event.user_added) and get_setting(chat_id, "antiraid"):
        if join_surge(chat_id, event.user_ids or [], time.monotonic()):
            try:
                await event.reply("⚠️ **Join surge** · At least 5 accounts joined in 60 seconds. "
                                  "Admins, please review recent joins. No accounts were banned.")
            except Exception as exc:
                log("Join alert failed", type(exc).__name__)
    if get_setting(chat_id, "greetings", "on") != "on":
        return

    if event.user_joined:
        try:
            user = await event.get_user()
        except Exception:
            return
        if not user:
            return

        key = (chat_id, user.id)
        now = time.time()
        if now - _join_seen.get(key, 0) < 5:
            return
        _join_seen[key] = now

        template = get_setting(chat_id, "welcome_text")
        media = get_setting(chat_id, "welcome_media")
        chat = await event.get_chat()

        caption = _fmt_greeting(template, user, chat) if template else \
            f"👋 Welcome, {mention(user.id, user.first_name)}!"

        if media:
            if await _send_stored_media(chat_id, media, caption):
                return
        # Fallback to nekos or text
        if not template:
            if not await send_media_reply(event, "welcome", caption):
                await event.reply(caption)
        else:
            await event.reply(caption)

    elif event.user_left or event.user_kicked:
        try:
            user = await event.get_user()
        except Exception:
            return
        if not user:
            return

        key = (chat_id, user.id, "leave")
        now = time.time()
        if now - _join_seen.get(key, 0) < 5:
            return
        _join_seen[key] = now

        template = get_setting(chat_id, "goodbye_text")
        media = get_setting(chat_id, "goodbye_media")
        chat = await event.get_chat()

        caption = _fmt_greeting(template, user, chat) if template else \
            f"👋 Goodbye, {mention(user.id, user.first_name)}!"

        if media:
            if await _send_stored_media(chat_id, media, caption):
                return
        if not template:
            if not await send_media_reply(event, "goodbye", caption):
                await event.reply(caption)
        else:
            await event.reply(caption)


# ═══════════════════════════════════════════════════════════
# AFK
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/?afk(?:@\w+)?(?:\s+(.+))?$", func=lambda e: e.is_group))
async def cmd_afk(event):
    msg = (event.message.message or "").lower().lstrip("/.!")
    if not msg.startswith("afk"):
        return
    reason = (event.pattern_match.group(1) or "AFK").strip()
    cur.execute("INSERT OR REPLACE INTO afk VALUES(?,?,?)",
                (event.sender_id, reason, time.time()))
    conn.commit()
    sender = await event.get_sender()
    caption = (
        f"💤 **{sender.first_name}** is now away\n\n"
        f"  {BULLET} Reason: {reason}"
    )
    caption = caption_card("💤", "Away", caption.removeprefix("💤 "))
    if not await send_media_reply(event, "afk", caption):
        await styled_send(event.reply, caption)

# ═══════════════════════════════════════════════════════════
# CONSENT SYSTEM — hug / kiss / sex
# ═══════════════════════════════════════════════════════════

pending_perms: dict[tuple[int, int], dict] = {}


async def request_consent(event, action: str):
    if action == "sex" and event.is_group and nsfw_mode(event.chat_id) != "off":
        return await event.reply("🛡 This reaction is disabled by media protection.")
    sender = await event.get_sender()
    uid, name = await resolve_target(event)

    if not uid:
        return await event.reply(error("Usage",
            f"Reply to someone or use `/{action} @username`"))

    if uid == sender.id:
        return await event.reply(error("Hmm", "You can't do that to yourself"))

    sender_m = mention(sender.id, sender.first_name)
    target_m = mention(uid, name)

    icon = MOTION[action][0] if action in MOTION else "💌"
    prompt = invite_card(icon, f"{action.title()} Request", sender_m, target_m, action)
    sent = await styled_send(event.reply, prompt, buttons=[
        [Button.inline("💌 Accept", f"perm:yes:{sender.id}:{uid}:{action}".encode()),
         Button.inline("✕ Decline", f"perm:no:{sender.id}:{uid}:{action}".encode())],
    ])

    pending_perms[(event.chat_id, sent.id)] = {
        "requester_id": sender.id,
        "requester_name": sender.first_name,
        "target_id": uid,
        "target_name": name,
        "action": action,
        "chat_id": event.chat_id,
    }

    asyncio.create_task(_expire_permission(sent.id, event.chat_id))


async def _expire_permission(msg_id: int, chat_id: int):
    await asyncio.sleep(PERMISSION_TIMEOUT)
    if (chat_id, msg_id) in pending_perms:
        info_ = pending_perms.pop((chat_id, msg_id))
        try:
            await styled_send(client.edit_message, chat_id, msg_id,
                              closed_card(info_, expired=True), buttons=None)
        except Exception:
            pass


@client.on(events.CallbackQuery(data=re.compile(rb"^perm:(yes|no):(\d+):(\d+):(\w+)$")))
async def cb_permission(event):
    choice = event.pattern_match.group(1).decode()
    requester_id = int(event.pattern_match.group(2))
    target_id = int(event.pattern_match.group(3))
    action = event.pattern_match.group(4).decode()

    if event.sender_id != target_id:
        await event.answer("This request isn't for you", alert=True)
        return

    key = (event.chat_id, event.message_id)
    info_ = pending_perms.get(key)
    if not info_ or (info_["requester_id"], info_["target_id"], info_["action"]) != (requester_id, target_id, action):
        return await event.answer("This request has expired", alert=True)
    pending_perms.pop(key)
    if action == "sex" and event.is_group and nsfw_mode(event.chat_id) != "off":
        return await event.answer("Media protection is enabled.", alert=True)
    if choice == "no":
        await event.answer("Declined")
        return await styled_send(event.edit, closed_card(info_), buttons=None)
    await event.answer("Accepted 💖")
    actor = mention(requester_id, info_["requester_name"])
    target = mention(target_id, info_["target_name"])
    caption = reaction_caption(action, actor, target) if action in MOTION else caption_card("💕", "Request accepted", f"{actor} shares a moment with {target}")
    media = await pick_media(action)
    if media:
        try:
            await styled_send(client.send_file, event.chat_id, media, caption=caption, buttons=reaction_keys(action),
                                   supports_streaming=media.endswith(".mp4"))
        except Exception as exc:
            log(f"[accepted reaction] {type(exc).__name__}")
        else:
            try:
                await event.delete()
            except Exception:
                await styled_send(event.edit, caption_card("💗", "Request accepted", f"{actor}  ♡  {target}"), buttons=None)
            return
    await styled_send(event.edit, caption, buttons=reaction_keys(action))


@client.on(events.CallbackQuery(data=re.compile(rb"^fam:(\w+):(yes|no):(\d+):(\d+)$")))
async def cb_family(event):
    kind = event.pattern_match.group(1).decode()
    choice = event.pattern_match.group(2).decode()
    requester_id = int(event.pattern_match.group(3))
    target_id = int(event.pattern_match.group(4))

    if event.sender_id != target_id:
        await event.answer("This request isn't for you", alert=True)
        return

    info_ = pending_family.pop((event.chat_id, event.message_id), None)
    if not info_:
        await event.answer("This request has expired", alert=True)
        return

    target_name = info_["target_name"]
    requester_name = info_["requester_name"]
    sender_m = mention(requester_id, requester_name)
    target_m = mention(target_id, target_name)
    if choice == "no":
        await styled_send(event.edit, closed_card(info_), buttons=None)
        await event.answer("Declined")
        return

    try:
        if kind == "marry":
            a, b = _pair(requester_id, target_id)
            a_name = requester_name if a == requester_id else target_name
            b_name = target_name if b == target_id else requester_name
            cur.execute(
                "INSERT OR REPLACE INTO marriages(user1_id,user2_id,user1_name,user2_name,married_at,romance) "
                "VALUES(?,?,?,?,?,0)",
                (a, b, a_name, b_name, time.time())
            )
            conn.commit()
            await styled_send(event.edit, caption_card("💍", "Just Married", f"{sender_m} married {target_m}.\n\n__A new family begins.__", "kiss"), buttons=None)

        elif kind == "adopt":
            cur.execute(
                "INSERT OR REPLACE INTO adoptions(parent_id,child_id,parent_name,child_name,adopted_at) "
                "VALUES(?,?,?,?,?)",
                (requester_id, target_id, requester_name, target_name, time.time())
            )
            conn.commit()
            await styled_send(event.edit, caption_card("👪", "Welcome Home", f"{sender_m} adopted {target_m}."), buttons=None)

        elif kind == "friend":
            a, b = _pair(requester_id, target_id)
            a_name = requester_name if a == requester_id else target_name
            b_name = target_name if b == target_id else requester_name
            cur.execute(
                "INSERT OR REPLACE INTO friendships(user1_id,user2_id,user1_name,user2_name,friended_at) "
                "VALUES(?,?,?,?,?)",
                (a, b, a_name, b_name, time.time())
            )
            conn.commit()
            await styled_send(event.edit, caption_card("🤝", "New Friends", f"{sender_m} and {target_m} are now friends."), buttons=None)

        elif kind in ("brother", "sister"):
            a, b = _pair(requester_id, target_id)
            a_name = requester_name if a == requester_id else target_name
            b_name = target_name if b == target_id else requester_name
            cur.execute(
                "INSERT OR REPLACE INTO siblingship(user1_id,user2_id,user1_name,user2_name,kind,bonded_at) "
                "VALUES(?,?,?,?,?,?)",
                (a, b, a_name, b_name, kind, time.time())
            )
            conn.commit()
            emoji = "🤜" if kind == "brother" else "🤛"
            vibe = "Bhaichara strong" if kind == "brother" else "Behen-chara strong"
            await styled_send(event.edit, caption_card(emoji, "Sibling Bond", f"{sender_m} and {target_m} are now {kind}s.\n\n__{vibe}__"), buttons=None)

        await event.answer("Accepted ✅")
    except Exception as e:
        log(f"[family accept failed] {e}")
        await event.answer(f"Failed: {e}", alert=True)

# ═══════════════════════════════════════════════════════════
# CONSENT COMMANDS — hug / kiss / sex
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=rf"^/({'|'.join(CONSENT_ACTIONS)})(?:@\w+)?(?:\s+.*)?$"))
async def cmd_consent(event):
    action = event.pattern_match.group(1).lower()
    if action in MOTION and not event.is_reply and len((event.raw_text or "").split()) == 1:
        return await preview(event, action)
    await request_consent(event, action)


# ═══════════════════════════════════════════════════════════
# DIRECT CUSTOM — dance / bite / lick / cuddle / kill (no consent)
# ═══════════════════════════════════════════════════════════

DIRECT_CUSTOM_VERBS = {
    "bite": ("bites", "bites"),
    "lick": ("licks", "licks"),
    "kill": ("kills", "kills"),
    "punch": ("punches", "punches"),
    "spank": ("spanks","spanks")
}


@client.on(command(pattern=rf"^/({'|'.join(DIRECT_CUSTOM_VERBS)})(?:@\w+)?(?:\s+.*)?$"))
async def cmd_direct_custom(event):
    action = event.pattern_match.group(1).lower()
    with_target_verb, no_target_verb = DIRECT_CUSTOM_VERBS[action]
    sender = await event.get_sender()

    target = ""
    target_id = 0
    if event.is_reply:
        msg = await event.get_reply_message()
        try:
            u = await client.get_entity(msg.sender_id)
            target = u.first_name
            target_id = u.id
        except Exception:
            pass
    else:
        # Try parsing @username / user id from command args
        text = event.message.message or ""
        parts = text.split(maxsplit=1)
        if len(parts) > 1:
            arg = parts[1].split()[0]
            if arg.startswith("@"):
                try:
                    u = await client.get_entity(arg)
                    target = u.first_name
                    target_id = u.id
                except Exception:
                    pass
            elif arg.lstrip("-").isdigit():
                try:
                    u = await client.get_entity(int(arg))
                    target = u.first_name
                    target_id = u.id
                except Exception:
                    pass

    icon = {
        "kill": "⚔️",
        "spank": "😏",
        "bite": "✨",
        "lick": "✨",
        "punch": "✨",
    }
    icon = icon.get(action, "✨" )

    if action == "kill":
        if not target:
            return await preview(event, action)
        caption = reaction_caption(action, f"**{sender.first_name}**", f"**{target}**")
    elif target:
        caption = f"{icon} **{sender.first_name}** {with_target_verb} **{target}** {icon}"
    else:
        caption = f"{icon} **{sender.first_name}** {no_target_verb} {icon}"

    if action not in MOTION:
        caption = caption_card(icon, action.title(), caption.removeprefix(icon).removesuffix(icon).strip())
    if not await send_media_reply(event, action, caption):
        await styled_send(event.reply, caption, buttons=reaction_keys(action))


# ═══════════════════════════════════════════════════════════
# SELF-ONLY FUN — shy (custom assets)
# ═══════════════════════════════════════════════════════════

SELF_ACTIONS = {
    "shy": "is shy",
}


@client.on(command(pattern=rf"^/({'|'.join(SELF_ACTIONS)})(?:@\w+)?$"))
async def cmd_self_fun(event):
    action = event.pattern_match.group(1).lower()
    verb = SELF_ACTIONS.get(action, action)
    sender = await event.get_sender()

    target = ""
    target_id = 0
    if event.is_reply:
        msg = await event.get_reply_message()
        try:
            u = await client.get_entity(msg.sender_id)
            target = u.first_name
            target_id = u.id
        except Exception:
            pass

    if target:
        caption = f"✨ {mention(sender.id, sender.first_name)} {verb} around {mention(target_id, target)} ✨"
    else:
        caption = f"✨ {mention(sender.id, sender.first_name)} {verb} ✨"

    if action not in MOTION:
        caption = caption_card("✨", action.title(), caption.strip("✨ "))
    if not await send_media_reply(event, action, caption):
        await styled_send(event.reply, caption, buttons=reaction_keys(action))


# ═══════════════════════════════════════════════════════════
# NEKOS FUN — pat / slap / bonk / tickle / cry / smug / etc.
# ═══════════════════════════════════════════════════════════

NEKOS_FUN = {
    "angry": "is angry at",
    "pat": "pats",
    "slap": "slaps",
    "bonk": "bonks",
    "tickle": "tickles",
    "cry": "cries",
    "smug": "smugs",
    "blush": "blushes",
    "smile": "smiles",
    "wave": "waves",
    "wink": "winks",
    "pout": "pouts",
    "sad": "is sad",
    "happy": "is happy",
    "laugh": "laughs",
    "facepalm": "facepalms",
    "highfive": "high-fives",
    "murder": "murders",
}


@client.on(command(pattern=rf"^/({'|'.join(NEKOS_FUN)})(?:@\w+)?(?:\s+.*)?$"))
async def cmd_nekos_fun(event):
    action = event.pattern_match.group(1).lower()
    verb = NEKOS_FUN[action]
    sender = await event.get_sender()

    target = ""
    target_id = 0
    if event.is_reply:
        msg = await event.get_reply_message()
        try:
            u = await client.get_entity(msg.sender_id)
            target = u.first_name
            target_id = u.id
        except Exception:
            pass
    else:
        text = event.message.message or ""
        parts = text.split(maxsplit=1)
        if len(parts) > 1:
            arg = parts[1].split()[0]
            if arg.startswith("@"):
                try:
                    u = await client.get_entity(arg)
                    target = u.first_name
                    target_id = u.id
                except Exception:
                    pass
            elif arg.lstrip("-").isdigit():
                try:
                    u = await client.get_entity(int(arg))
                    target = u.first_name
                    target_id = u.id
                except Exception:
                    pass

    if target:
        caption = f"✨ **{sender.first_name}** {verb} **{target}** ✨"
    else:
        caption = f"✨ **{sender.first_name}** {verb} ✨"

    if action not in MOTION:
        caption = caption_card("✨", action.title(), caption.strip("✨ "))
    if not await send_media_reply(event, action, caption):
        await styled_send(event.reply, caption, buttons=reaction_keys(action))


# ═══════════════════════════════════════════════════════════
# SOCIAL — couple / waifu / wish
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/couple(?:@\w+)?$"))
async def cmd_couple(event):
    chat_id = event.chat_id
    now = time.time()
    day = 86400  # 24h

    # Check cached
    cur.execute("SELECT * FROM couple_daily WHERE chat_id=?", (chat_id,))
    row = cur.fetchone()
    if row and now - row["set_at"] < day:
        # Use cached — but verify both users still exist in group
        try:
            await client.get_entity(row["user1_id"])
            await client.get_entity(row["user2_id"])
            a_name = row["user1_name"]
            b_name = row["user2_name"]
            a_id = row["user1_id"]
            b_id = row["user2_id"]
            pct = row["pct"]
        except Exception:
            # One left — regenerate
            row = None

    if not row or now - row["set_at"] >= day:
        try:
            users = []
            async for u in client.iter_participants(chat_id):
                if not u.bot and not u.deleted:
                    users.append(u)
            if len(users) < 2:
                return await event.reply(error("Need at least 2 members"))
            a, b = random.sample(users, 2)
            a_id, a_name = a.id, a.first_name
            b_id, b_name = b.id, b.first_name
            pct = random.randint(50, 100)

            cur.execute(
                "INSERT OR REPLACE INTO couple_daily VALUES(?,?,?,?,?,?,?)",
                (chat_id, a_id, a_name, b_id, b_name, pct, now)
            )
            conn.commit()
        except Exception as e:
            return await event.reply(error("Failed", str(e)))

    caption = caption_card("🎀", "Couple Of The Day",
        f"  {BULLET} {mention(a_id, a_name)} + {mention(b_id, b_name)}\n"
        f"  {BULLET} Compatibility: {pct}%"
    )
    if not await send_media_reply(event, "couple", caption):
        await styled_send(event.reply, caption)

async def _pick_target_or_random(event):
    """Return (user_id, name). Uses target if given, else random member."""
    uid, name = await resolve_target(event)
    if uid:
        return uid, name
    try:
        users = []
        async for u in client.iter_participants(event.chat_id):
            if not u.bot and not u.deleted and u.id != event.sender_id:
                users.append(u)
        if users:
            u = random.choice(users)
            return u.id, getattr(u, "first_name", str(u.id))
    except Exception:
        pass
    return None, None

@client.on(command(pattern=r"^/love(?:@\w+)?(?:\s+.*)?$"))
async def cmd_love(event):
    sender = await event.get_sender()
    uid, name = await _pick_target_or_random(event)
    if not uid:
        return await event.reply(error("No target found"))
    pct = random.randint(1, 100)

    # Heart progression
    if pct >= 80:
        bar = "❤️❤️❤️❤️❤️"
    elif pct >= 60:
        bar = "❤️❤️❤️❤️"
    elif pct >= 40:
        bar = "❤️❤️❤️"
    elif pct >= 20:
        bar = "❤️❤️"
    else:
        bar = "❤️"

    caption = caption_card("💕", "Love",
        f"  {BULLET} {mention(sender.id, sender.first_name)} → {mention(uid, name)}\n"
        f"  {BULLET} Bond: {pct}%\n"
        f"  {BULLET} {bar}"
    )
    if not await send_media_reply(event, "love", caption):
        await styled_send(event.reply, caption)


@client.on(command(pattern=r"^/crush(?:@\w+)?(?:\s+.*)?$"))
async def cmd_crush(event):
    sender = await event.get_sender()
    uid, name = await _pick_target_or_random(event)
    if not uid:
        return await event.reply(error("No target found"))
    pct = random.randint(1, 100)

    if pct >= 80:
        bar = "💘💘💘💘💘"
    elif pct >= 60:
        bar = "💘💘💘💘"
    elif pct >= 40:
        bar = "💘💘💘"
    elif pct >= 20:
        bar = "💘💘"
    else:
        bar = "💘"

    caption = (
        f"💘 **{sender.first_name}'s secret crush is {name}**\n\n"
        f"  {BULLET} Bond: {pct}%\n"
        f"  {BULLET} {bar}"
    )
    caption = caption_card("💘", "Secret Crush", caption.removeprefix("💘 "))
    if not await send_media_reply(event, "crush", caption):
        await styled_send(event.reply, caption)


@client.on(command(pattern=r"^/iq(?:@\w+)?(?:\s+.*)?$"))
async def cmd_iq(event):
    uid, name = await _pick_target_or_random(event)
    if not uid:
        return await event.reply(error("No target found"))

    iq = random.randint(60, 180)

    if iq >= 150:
        verdict = "Genius level"
    elif iq >= 130:
        verdict = "Very smart"
    elif iq >= 110:
        verdict = "Above average"
    elif iq >= 90:
        verdict = "Average"
    elif iq >= 75:
        verdict = "Below average"
    else:
        verdict = "Room temperature"

    await event.reply(
        f"🧠 **IQ Test**\n\n"
        f"  {BULLET} User: {mention(uid, name)}\n"
        f"  {BULLET} IQ: **{iq}**\n"
        f"  {BULLET} Verdict: {verdict}"
    )


@client.on(command(pattern=r"^/waifu(?:@\w+)?$"))
async def cmd_waifu(event):
    chat_id = event.chat_id
    user_id = event.sender_id
    sender = await event.get_sender()
    now = time.time()
    day = 86400  # 24 hours

    # Check cache for THIS user in THIS chat
    cur.execute(
        "SELECT waifu_id, waifu_name, pct, set_at FROM waifu_daily "
        "WHERE chat_id=? AND user_id=?",
        (chat_id, user_id)
    )
    row = cur.fetchone()

    w_id = None
    w_name = None
    pct = None

    if row and (now - row["set_at"]) < day:
        # Valid cache — verify user still exists
        try:
            await client.get_entity(row["waifu_id"])
            w_id = row["waifu_id"]
            w_name = row["waifu_name"]
            pct = row["pct"]
        except Exception:
            # Waifu left the group — regenerate
            w_id = None

    if not w_id:
        # Generate new waifu for this user
        try:
            users = []
            async for u in client.iter_participants(chat_id):
                if not u.bot and not u.deleted and u.id != user_id:
                    users.append(u)
            if not users:
                return await event.reply(error("No members found"))
            w = random.choice(users)
            w_id, w_name = w.id, w.first_name
            pct = random.randint(50, 100)

            cur.execute(
                "INSERT OR REPLACE INTO waifu_daily(chat_id,user_id,waifu_id,waifu_name,pct,set_at) "
                "VALUES(?,?,?,?,?,?)",
                (chat_id, user_id, w_id, w_name, pct, now)
            )
            conn.commit()
        except Exception as e:
            return await event.reply(error("Failed", str(e)))

    caption = (
        f"✨ **{sender.first_name}'s Today's Waifu** ✨\n\n"
        f"  {BULLET} {mention(w_id, w_name)}\n"
        f"  {BULLET} Bond: {pct}%"
    )
    caption = caption_card("✨", "Daily Waifu", caption.removeprefix("✨ ").replace("** ✨", "**", 1))
    if not await send_media_reply(event, "waifu", caption):
        await styled_send(event.reply, caption)

@client.on(command(pattern=r"^/clearwaifu(?:@\w+)?$"))
async def cmd_clear_waifu(event):
    if event.sender_id not in SUPERADMINS:
        return await event.reply(error("Permission denied", "Only the bot owner can use this."))
    cur.execute("DELETE FROM waifu_daily")
    conn.commit()
    await event.reply("✅ All waifu cache cleared")


@client.on(command(pattern=r"^/wish(?:@\w+)?\s+(.+)$"))
async def cmd_wish(event):
    text = event.pattern_match.group(1)
    pct = random.randint(1, 100)
    caption = caption_card("🌠", "Make A Wish",
        f"  {BULLET} \"{text}\"\n"
        f"  {BULLET} Chance: {pct}%"
    )
    if not await send_media_reply(event, "wish", caption):
        await styled_send(event.reply, caption)

@client.on(command(pattern=r"^/couple_reset(?:@\w+)?$"))
async def cmd_couple_reset(event):
    if not await require_admin(event):
        return
    cur.execute("DELETE FROM couple_daily WHERE chat_id=?", (event.chat_id,))
    conn.commit()
    await event.reply(success("Couple reset — next /couple will pick new"))


@client.on(command(pattern=r"^/waifu_reset(?:@\w+)?$"))
async def cmd_waifu_reset(event):
    cur.execute("DELETE FROM waifu_daily WHERE chat_id=? AND user_id=?",
                (event.chat_id, event.sender_id))
    conn.commit()
    await event.reply(success("Your waifu reset — next /waifu will pick new"))

@client.on(command(pattern=r"^/brotherhood(?:@\w+)?(?:\s+.*)?$"))
async def cmd_brotherhood(event):
    sender = await event.get_sender()
    uid, name = await _pick_target_or_random(event)
    if not uid:
        return await event.reply(error("No target found"))
    pct = random.randint(1, 100)

    # Brotherhood progression — more handshakes for higher %
    if pct >= 80:
        bar = "🤝🤝🤝🤝🤝"
        vibe = "Blood brothers"
    elif pct >= 60:
        bar = "🤝🤝🤝🤝"
        vibe = "Solid homies"
    elif pct >= 40:
        bar = "🤝🤝🤝"
        vibe = "Good friends"
    elif pct >= 20:
        bar = "🤝🤝"
        vibe = "Acquaintances"
    else:
        bar = "🤝"
        vibe = "Strangers"

    caption = caption_card("🤝", "Brotherhood",
        f"  {BULLET} {mention(sender.id, sender.first_name)} + {mention(uid, name)}\n"
        f"  {BULLET} Bhaichara: {pct}%\n"
        f"  {BULLET} Vibe: {vibe}\n"
        f"  {BULLET} {bar}"
    )
    if not await send_media_reply(event, "brotherhood", caption):
        await styled_send(event.reply, caption)

@client.on(command(pattern=r"^/sisterhood(?:@\w+)?(?:\s+.*)?$"))
async def cmd_sisterhood(event):
    sender = await event.get_sender()
    uid, name = await _pick_target_or_random(event)
    if not uid:
        return await event.reply(error("No target found"))
    pct = random.randint(1, 100)

    if pct >= 80:
        bar = "💅💅💅💅💅"
        vibe = "Soul sisters"
    elif pct >= 60:
        bar = "💅💅💅💅"
        vibe = "Besties"
    elif pct >= 40:
        bar = "💅💅💅"
        vibe = "Close friends"
    elif pct >= 20:
        bar = "💅💅"
        vibe = "Friendly"
    else:
        bar = "💅"
        vibe = "Just met"

    caption = caption_card("💅", "Sisterhood",
        f"  {BULLET} {mention(sender.id, sender.first_name)} + {mention(uid, name)}\n"
        f"  {BULLET} Behen-chara: {pct}%\n"
        f"  {BULLET} Vibe: {vibe}\n"
        f"  {BULLET} {bar}"
    )
    if not await send_media_reply(event, "sisterhood", caption):
        await styled_send(event.reply, caption)

@client.on(command(pattern=r"^/friendship(?:@\w+)?(?:\s+.*)?$"))
async def cmd_friendship(event):
    sender = await event.get_sender()
    uid, name = await _pick_target_or_random(event)
    if not uid:
        return await event.reply(error("No target found"))
    pct = random.randint(1, 100)

    if pct >= 80:
        bar = "🫂🫂🫂🫂🫂"
        vibe = "Ride or die"
    elif pct >= 60:
        bar = "🫂🫂🫂🫂"
        vibe = "Best friends"
    elif pct >= 40:
        bar = "🫂🫂🫂"
        vibe = "Good friends"
    elif pct >= 20:
        bar = "🫂🫂"
        vibe = "Getting there"
    else:
        bar = "🫂"
        vibe = "Acquaintances"

    caption = caption_card("🫂", "Friendship",
        f"  {BULLET} {mention(sender.id, sender.first_name)} + {mention(uid, name)}\n"
        f"  {BULLET} Dosti: {pct}%\n"
        f"  {BULLET} Vibe: {vibe}\n"
        f"  {BULLET} {bar}"
    )
    if not await send_media_reply(event, "friendship", caption):
        await styled_send(event.reply, caption)

# ═══════════════════════════════════════════════════════════
# STREAK COMMANDS
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/streak(?:@\w+)?(?:\s+.*)?$"))
async def cmd_streak(event):
    uid, name = await resolve_target(event)
    if not uid:
        uid = event.sender_id
        sender = await event.get_sender()
        name = getattr(sender, "first_name", "you")

    row = get_streak(event.chat_id, uid)
    if not row:
        return await event.reply(info(f"Streak — {name}", [
            ("Status", "No activity yet"),
            ("Tip", f"Send {STREAK_THRESHOLD} messages to start"),
        ]))

    current = row["current"]
    longest = row["longest"]
    today_count = row["today_count"]
    last_counted = row["last_counted"]
    last_streak_day = row["last_streak_day"]

    today = _today_str()
    yesterday = _yesterday_str()

    # Status line
    if last_streak_day in (today, yesterday) and current > 0:
        progress = min(today_count, STREAK_THRESHOLD) if last_counted == today else 0
        status_line = f"{progress} / {STREAK_THRESHOLD} msgs"
    elif current == 0:
        if last_streak_day:
            status_line = f"Streak ended (last: {last_streak_day})"
        else:
            status_line = "Not started"
    else:
        status_line = f"{today_count} / {STREAK_THRESHOLD} msgs"

    rank = get_streak_rank(event.chat_id, uid)

    fields = [
        ("User", name),
        ("Current", f"{current} days"),
        ("Longest", f"{longest} days"),
        ("Today", status_line),
    ]
    if rank > 0:
        fields.append(("Rank", f"#{rank} in this group"))

    await event.reply(info("Streak", fields))


@client.on(command(pattern=r"^/topstreaks(?:@\w+)?$"))
async def cmd_topstreaks(event):
    cur.execute(
        "SELECT name, current, longest FROM streaks WHERE chat_id=? "
        "ORDER BY current DESC, longest DESC LIMIT 10",
        (event.chat_id,)
    )
    rows = cur.fetchall()
    if not rows:
        return await event.reply(error("No streaks yet"))

    items = []
    medals = ["🥇", "🥈", "🥉"]
    for i, r in enumerate(rows, 1):
        prefix = medals[i-1] if i <= 3 else f"{i}."
        n = r["name"] or "user"
        items.append(f"{prefix} {n} — {r['current']} days (best: {r['longest']})")

    await event.reply(list_panel("🏆", "Top Streaks", items, max_show=10))


# ═══════════════════════════════════════════════════════════
# GAMES — truth / dare / wyr
# ═══════════════════════════════════════════════════════════

TRUTH_POOL = [
    "What's your most embarrassing childhood memory?",
    "Who in this group would you trade lives with?",
    "What's the last lie you told?",
    "What's a secret you've never told anyone here?",
    "Who was your first crush?",
    "What's the most awkward thing you've done on a date?",
    "Have you ever ghosted someone? Why?",
    "What's the biggest mistake you've made this year?",
    "Who in this group would you swap phones with?",
    "What's the weirdest dream you remember?",
    "Have you ever cried during a movie? Which one?",
    "What's the most childish thing you still do?",
    "Who do you text the most?",
    "What's the worst gift you've ever received?",
    "What's the last thing you searched on your phone?",
    "Who in this group would you trust with a secret?",
    "What's a habit you wish you could quit?",
    "What's your biggest fear?",
    "Have you ever pretended to like someone?",
    "What's the most embarrassing thing in your camera roll?",
    "What's the biggest lie you've told a parent?",
    "Who in this group is most likely to become famous?",
    "What's a song you're embarrassed to admit you like?",
    "Have you ever stalked an ex online?",
    "What's the longest you've gone without showering?",
    "What's the most illegal thing you've ever done?",
    "What's the last time you cried and why?",
    "Who in this group would you want on your team in a zombie apocalypse?",
    "What's the worst haircut you've ever had?",
    "What's something you've never told your best friend?",
    "What's the biggest thing you've broken?",
    "Have you ever faked being sick to avoid something?",
    "What's the most embarrassing thing your parents caught you doing?",
    "What's your most irrational fear?",
    "What's the worst advice you've ever given?",
    "Who in this group would you swap places with for a day?",
    "What's a compliment you've never received but want?",
    "What's the strangest thing you've ever eaten?",
    "What's the most money you've ever spent on one thing?",
    "What's the last thing that made you cry laughing?",
    "Have you ever friend-zoned someone you actually found attractive?",
    "Have you ever led someone on?",
    "What's the biggest lie you've told to get out of a date?",
    "Have you ever checked whether your ex is still single?",
    "Who's the one person you could never say no to?",
    "Have you ever fallen for someone who was completely wrong for you?",
    "What's the most embarrassing thing you've done because you liked someone?",
    "Have you ever had feelings for someone your friend liked?",
    "If your crush texted come over right now, would you go?",
    "What's one secret about your love life nobody here knows?",
]

DARE_POOL = [
    "Send your most recent photo to the group.",
    "Send the last emoji you used as your only message for the next hour.",
    "Change your profile pic to something embarrassing for 24 hours.",
    "Send a voice note singing your favourite song.",
    "Text your crush 'hey' and screenshot the reply.",
    "Send a screenshot of your last 5 searches.",
    "Send your most unflattering selfie.",
    "Say 'I love everyone here' three times in the chat.",
    "Send a voice note saying a tongue twister five times fast.",
    "Reveal your most recent phone notification.",
    "Show your screen time for the last week.",
    "Type a full paragraph using only your non-dominant hand.",
    "Send a message to the group in all caps for the next 10 minutes.",
    "Send the 10th photo in your gallery.",
    "Voice note a dramatic reading of the last message in this chat.",
    "Compliment the last person who messaged here.",
    "Share your most embarrassing playlist name.",
    "Send a selfie with the goofiest face you can make.",
    "Voice note your best impression of someone in this group.",
    "Send a screenshot of your most recent chat with anyone.",
    "Post a status saying 'I love being roasted' for 1 hour.",
    "Say something nice about everyone in the last 5 messages.",
    "Voice note singing the alphabet but every letter is a different accent.",
    "Reveal what you're wearing right now.",
    "Send your most used emoji 20 times.",
    "Describe everyone in this chat in one word.",
    "Confess your guiltiest pleasure.",
    "Send a photo of the messiest part of your room.",
    "Text someone random 'thank you' and share their response.",
    "Give a 30-second speech in the voice notes about why you love this group.",
    "Send a selfie with a hat made out of whatever is nearest you.",
    "Type the next 5 messages with your eyes closed.",
    "Send your most recently taken screenshot.",
    "Do 10 push-ups and send proof.",
    "Voice note yourself saying a sentence that makes no sense.",
    "Tell everyone your worst habit.",
    "Share a photo from your childhood.",
    "Reveal the last thing you saved on Instagram/TikTok.",
    "Send a text to someone with 'I knew it' and screenshot their reply.",
    "Describe your day in exactly 3 emojis, no text.",
    "Give someone in the room a 10-second intense eye-contact challenge",
    "Show the group your most recent search history",
    "Admit who you'd choose for a date if you had to pick someone here",
    "Change your status to “Currently accepting applications 👀” for 30 minutes",
    "Send your last selfie to the group",
]

WYR_POOL = [
    ("Never sleep again", "Never eat again"),
    ("Always be 10 minutes late", "Always be 20 minutes early"),
    ("Have unlimited money", "Have unlimited time"),
    ("Be able to fly", "Be able to read minds"),
    ("Never use social media again", "Never watch any movie again"),
    ("Always speak in rhymes", "Always speak in third person"),
    ("Live in a mansion alone", "Live in a small apartment with 10 friends"),
    ("Only eat sweet food", "Only eat savoury food"),
    ("Never feel pain", "Never feel joy"),
    ("Be famous for something embarrassing", "Be forgotten for something great"),
    ("Have a rewind button for life", "Have a pause button for life"),
    ("Always know when someone's lying", "Always get away with lying"),
    ("Live without music", "Live without internet"),
    ("Only text in emojis", "Only text in voice notes"),
    ("Have a pet dragon", "Have a pet dinosaur"),
    ("Be able to time travel but only backwards", "Be able to time travel but only forwards"),
    ("Have unlimited free food", "Have unlimited free travel"),
    ("Be the funniest person in the room", "Be the smartest person in the room"),
    ("Never age", "Never get sick"),
    ("Always have to tell the truth", "Always have to lie"),
    ("Be able to teleport anywhere", "Be able to freeze time"),
    ("Have a photographic memory", "Be able to forget anything on command"),
    ("Have free Wi-Fi everywhere", "Have free food everywhere"),
    ("Only communicate through gifs", "Only communicate through memes"),
    ("Live 100 years in the past", "Live 100 years in the future"),
    ("Be able to talk to animals", "Be able to talk to plants"),
    ("Have a personal chef", "Have a personal trainer"),
    ("Own a private island", "Own a private jet"),
    ("Never have to work again", "Never have to sleep again"),
    ("Be a famous singer", "Be a famous actor"),
]


def _reply_target(event):
    """Return (id, name) of the target from reply or @username arg. Or (None, None)."""
    # handled inline in commands
    return None, None


@client.on(command(pattern=r"^/truth(?:@\w+)?(?:\s+.*)?$"))
async def cmd_truth(event):
    await _send_game(event, "🤔", "Truth", TRUTH_POOL)


@client.on(command(pattern=r"^/dare(?:@\w+)?(?:\s+.*)?$"))
async def cmd_dare(event):
    await _send_game(event, "😈", "Dare", DARE_POOL)


async def _send_game(event, icon: str, label: str, pool: list):
    target = ""
    if event.is_reply:
        msg = await event.get_reply_message()
        try:
            u = await client.get_entity(msg.sender_id)
            target = u.first_name
        except Exception:
            pass
    else:
        text = event.message.message or ""
        parts = text.split(maxsplit=1)
        if len(parts) > 1:
            arg = parts[1].split()[0]
            if arg.startswith("@"):
                try:
                    u = await client.get_entity(arg)
                    target = u.first_name
                except Exception:
                    pass
            elif arg.lstrip("-").isdigit():
                try:
                    u = await client.get_entity(int(arg))
                    target = u.first_name
                except Exception:
                    pass

    question = random.choice(pool)

    if target:
        out = f"{icon} **{label} for {target}**\n\n  {BULLET} {question}"
    else:
        out = f"{icon} **{label}**\n\n  {BULLET} {question}"

    await event.reply(out, buttons=game_buttons())


@client.on(command(pattern=r"^/wyr(?:@\w+)?$"))
async def cmd_wyr(event):
    a, b = random.choice(WYR_POOL)
    text = (
        f"🤷 **Would You Rather**\n\n"
        f"  {BULLET} A: {a}\n"
        f"  {BULLET} B: {b}\n\n"
        f"Vote now!"
    )
    sent = await event.reply(text, buttons=[
        [Button.inline("🅰️ A", b"wyr:A"), Button.inline("🅱️ B", b"wyr:B")]
    ])
    cur.execute(
        "INSERT OR REPLACE INTO settings(chat_id,key,value) VALUES(?,?,?)",
        (event.chat_id, f"wyr_opts_{sent.id}", f"{a}|{b}")
    )
    conn.commit()


@client.on(events.CallbackQuery(data=re.compile(rb"^wyr:([AB])$")))
async def cb_wyr(event):
    choice = event.pattern_match.group(1).decode()

    # Load options
    cur.execute(
        "SELECT value FROM settings WHERE chat_id=? AND key=?",
        (event.chat_id, f"wyr_opts_{event.message_id}")
    )
    row = cur.fetchone()
    if not row:
        await event.answer("This poll has expired")
        return

    a_text, b_text = row["value"].split("|", 1)

    # Save vote
    cur.execute(
        "INSERT OR REPLACE INTO wyr_votes(msg_id, chat_id, user_id, choice) VALUES(?,?,?,?)",
        (event.message_id, event.chat_id, event.sender_id, choice)
    )
    conn.commit()

    # Count votes
    cur.execute("SELECT choice, COUNT(*) c FROM wyr_votes WHERE chat_id=? AND msg_id=? GROUP BY choice",
                (event.chat_id, event.message_id))
    counts = {"A": 0, "B": 0}
    for r in cur.fetchall():
        counts[r["choice"]] = r["c"]

    total = counts["A"] + counts["B"]

    text = (
        f"🤷 **Would You Rather**\n\n"
        f"  {BULLET} A: {a_text} — {counts['A']} votes\n"
        f"  {BULLET} B: {b_text} — {counts['B']} votes\n\n"
        f"Voted: {total}"
    )

    try:
        await event.edit(text, buttons=[
            [Button.inline("🅰️ A", b"wyr:A"), Button.inline("🅱️ B", b"wyr:B")]
        ])
    except Exception:
        pass
    await event.answer(f"You voted {choice}")


# ═══════════════════════════════════════════════════════════
# MESSAGE HANDLER — filters + AFK clear + AFK mention
# ═══════════════════════════════════════════════════════════

@client.on(events.NewMessage)
async def message_handler(event):
    if not event.is_group:
        return
    msg = event.message.message or ""
    if not msg or re.match(r"^[/!.]\w", msg):
        return

    # ── Streak update ──
    try:
        sender = await event.get_sender()
        if event.sender_id == BOT_ID or getattr(sender, "bot", False):
            return
        sname = getattr(sender, "first_name", "user")
        increment_messages(event.chat_id, event.sender_id) # Increment total message count
        milestone = await update_streak(event.chat_id, event.sender_id, sname)
        if milestone:
            days, longest = milestone
            if days == 7:
                header = "🔥 **{name} hit a 7-day streak!** 🔥"
            elif days == 30:
                header = "🔥🔥 **{name} hit 30 days!** 🔥🔥"
            elif days == 100:
                header = "💎 **{name} hit 100 days!** 💎"
            elif days == 365:
                header = "👑 **{name} hit 365 days!** 👑"
            else:
                header = "🔥 **{name} hit {n} days!** 🔥"
            msg_text = header.format(name=sname, n=days) + f"\n\n  {BULLET} Keep it up!"
            try:
                await client.send_message(event.chat_id, msg_text)
            except Exception:
                pass
    except Exception as e:
        log(f"[streak update failed] {e}")

 # ── 1. Filters ──
    try:
        text_lower = msg.lower()
        cur.execute(
            "SELECT keyword, text, file_id FROM filters WHERE chat_id=?",
            (event.chat_id,),
        )
        rows = cur.fetchall()
        for row in rows:
            kw = row["keyword"]

            # Smart matching
            if re.search(r"[^\w\s]", kw):
                # Contains symbols (@, #, ., etc.) → substring match
                matched = kw in text_lower
            else:
                # Pure word → word-boundary match
                matched = bool(re.search(rf"\b{re.escape(kw)}\b", text_lower))

            if matched:
                caption = row["text"] or ""
                fid = row["file_id"]

                if fid and fid.startswith("msg:"):
                    try:
                        _, src_chat, src_id = fid.split(":")
                        src_msg = await client.get_messages(int(src_chat), ids=int(src_id))
                        if src_msg and src_msg.media:
                            await client.send_file(event.chat_id, src_msg.media,
                                                   caption=caption or None)
                            return
                        elif src_msg and src_msg.message:
                            await event.reply(caption or src_msg.message)
                            return
                    except Exception as e:
                        log(f"[filter media failed] {e}")

                if caption:
                    await event.reply(caption)
                return
    except Exception as e:
        log(f"[filter error] {e}")

    # ── 2. AFK clear ──
    try:
        cur.execute("SELECT reason, since FROM afk WHERE user_id=?", (event.sender_id,))
        row = cur.fetchone()
        if row:
            gone_for = humanize_duration(time.time() - row["since"])
            cur.execute("DELETE FROM afk WHERE user_id=?", (event.sender_id,))
            conn.commit()
            sender = await event.get_sender()
            await event.reply(
                f"👋 **Welcome back, {sender.first_name}**\n\n"
                f"  {BULLET} Away for: {gone_for}\n"
                f"  {BULLET} Reason was: {row['reason']}"
            )
            return
    except Exception as e:
        log(f"[afk clear error] {e}")

    # ── 3. AFK mention ──
    try:
        for m in re.finditer(r"@(\w+)", msg):
            try:
                u = await client.get_entity(m.group(1))
            except Exception:
                continue
            cur.execute("SELECT reason, since FROM afk WHERE user_id=?", (u.id,))
            row = cur.fetchone()
            if row:
                gone_for = humanize_duration(time.time() - row["since"])
                await event.reply(
                    f"💤 **{u.first_name}** is AFK\n\n"
                    f"  {BULLET} Reason: {row['reason']}\n"
                    f"  {BULLET} Gone for: {gone_for}"
                )
                break
    except Exception as e:
        log(f"[afk mention error] {e}")


# ═══════════════════════════════════════════════════════════
# STARTUP
# ═══════════════════════════════════════════════════════════

async def send_startup_message():
    if not STARTUP_NOTIFY:
        return
    me = await client.get_me()
    dest = STARTUP_NOTIFY
    if dest.lower() == "me":
        if me.bot:
            if not SUPERADMINS:
                print("⚠️ STARTUP_NOTIFY=me needs a user ID in bot mode. Skipping.")
                return
            dest = next(iter(SUPERADMINS))
        else:
            dest = "me"
    try:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        text = (
            f"🚀 **Bot Online**\n\n"
            f"  {BULLET} Name: {BOT_NAME}\n"
            f"  {BULLET} User: @{me.username or me.id}\n"
            f"  {BULLET} Mode: {'Bot' if me.bot else 'User'}\n"
            f"  {BULLET} Started: {now}"
        )
        await client.send_message(dest, text)
        print(f"📨 Startup message sent to {dest}")
    except Exception as e:
        print(f"⚠️ Could not send startup message: {e}")


# ═══════════════════════════════════════════════════════════
# ENTRYPOINT
# ═══════════════════════════════════════════════════════════

from voice_player import register as register_music
start_music = register_music(client, command, is_admin, API_ID, API_HASH, conn, SUPERADMINS)


async def main():
    global BOT_USERNAME, BOT_ID
    warmup_task = asyncio.create_task(media_guard.warm_up())
    # Clean up broken media references from before the msg: refactor
    try:
        cur.execute("DELETE FROM filters WHERE file_id IS NOT NULL AND file_id NOT LIKE 'msg:%'")
        cleaned = cur.rowcount
        conn.commit()
        if cleaned:
            print(f"🧹 Cleaned {cleaned} broken media filters")
    except Exception:
        pass

    if BOT_TOKEN:
        await client.start(bot_token=BOT_TOKEN)
    else:
        await client.start()

    me = await client.get_me()
    await load_reaction_badges()
    print("=" * 50)
    BOT_ID = me.id
    BOT_USERNAME = me.username or BOT_USERNAME
    print(f"✅ Logged in as {me.username or me.id} (bot={me.bot})")
    print(f"✨ {BOT_NAME} bot is running.")
    print(f"   Started at {datetime.now().isoformat(timespec='seconds')}")
    print(f"   DEBUG mode: {DEBUG}")
    print("=" * 50)

    music_task = asyncio.create_task(start_music())
    await send_startup_message()
    await client.run_until_disconnected()

# ═══════════════════════════════════════════════════════════
# FAMILY COMMANDS — global
# ═══════════════════════════════════════════════════════════

@client.on(command(pattern=r"^/marry(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_marry(event):
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/marry @username` or reply to a message"))
    await send_family_proposal(event, "marry", uid, name)


@client.on(command(pattern=r"^/divorce(?:@\w+)?$"))
async def cmd_divorce(event):
    sender = await event.get_sender()
    m = get_marriage(sender.id)
    if not m:
        return await event.reply(error("You're not married"))
    other_id = m["user2_id"] if m["user1_id"] == sender.id else m["user1_id"]
    other_name = m["user2_name"] if m["user1_id"] == sender.id else m["user1_name"]
    cur.execute("DELETE FROM marriages WHERE user1_id=? OR user2_id=?",
                (sender.id, sender.id))
    conn.commit()
    await event.reply(
        f"💔  **{sender.first_name} and {other_name} divorced**\n\n"
        f"   _Their paths diverge_"
    )


@client.on(command(pattern=r"^/adopt(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_adopt(event):
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/adopt @username` or reply to a message"))
    await send_family_proposal(event, "adopt", uid, name)


@client.on(command(pattern=r"^/disown(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_disown(event):
    sender = await event.get_sender()
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/disown @username` or reply"))
    cur.execute(
        "SELECT 1 FROM adoptions WHERE parent_id=? AND child_id=?",
        (sender.id, uid)
    )
    if not cur.fetchone():
        return await event.reply(error("That user isn't your child"))
    cur.execute(
        "DELETE FROM adoptions WHERE parent_id=? AND child_id=?",
        (sender.id, uid)
    )
    conn.commit()
    await event.reply(
        f"👋  **{sender.first_name} disowned {name}**\n\n"
        f"   _No longer family_"
    )


@client.on(command(pattern=r"^/disownme(?:@\w+)?$"))
async def cmd_disownme(event):
    sender = await event.get_sender()
    parent = get_parent(sender.id)
    if not parent:
        return await event.reply(error("You don't have a parent"))
    cur.execute(
        "DELETE FROM adoptions WHERE parent_id=? AND child_id=?",
        (parent["parent_id"], sender.id)
    )
    conn.commit()
    await event.reply(
        f"👋  **{sender.first_name} left {parent['parent_name']}**\n\n"
        f"   _No longer family_"
    )


@client.on(command(pattern=r"^/friend(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_friend(event):
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/friend @username` or reply"))
    await send_family_proposal(event, "friend", uid, name)


@client.on(command(pattern=r"^/removefriend(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_removefriend(event):
    sender = await event.get_sender()
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/removefriend @username` or reply"))
    a, b = _pair(sender.id, uid)
    cur.execute(
        "DELETE FROM friendships WHERE user1_id=? AND user2_id=?",
        (a, b)
    )
    conn.commit()
    if cur.rowcount:
        await event.reply(f"💔  **{sender.first_name} removed {name} as a friend**")
    else:
        await event.reply(error("You're not friends"))


@client.on(command(pattern=r"^/brother(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_brother(event):
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/brother @username` or reply"))
    await send_family_proposal(event, "brother", uid, name)


@client.on(command(pattern=r"^/sister(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_sister(event):
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/sister @username` or reply"))
    await send_family_proposal(event, "sister", uid, name)


@client.on(command(pattern=r"^/unbrother(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_unbrother(event):
    sender = await event.get_sender()
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/unbrother @username` or reply"))
    a, b = _pair(sender.id, uid)
    cur.execute(
        "DELETE FROM siblingship WHERE user1_id=? AND user2_id=? AND kind='brother'",
        (a, b)
    )
    conn.commit()
    if cur.rowcount:
        await event.reply(f"💔  **{sender.first_name} and {name} are no longer brothers**")
    else:
        await event.reply(error("Not brothers"))


@client.on(command(pattern=r"^/unsister(?:@\w+)?(?:\s+(.+))?$"))
async def cmd_unsister(event):
    sender = await event.get_sender()
    uid, name = await resolve_target(event)
    if not uid:
        return await event.reply(error("Usage", "`/unsister @username` or reply"))
    a, b = _pair(sender.id, uid)
    cur.execute(
        "DELETE FROM siblingship WHERE user1_id=? AND user2_id=? AND kind='sister'",
        (a, b)
    )
    conn.commit()
    if cur.rowcount:
        await event.reply(f"💔  **{sender.first_name} and {name} are no longer sisters**")
    else:
        await event.reply(error("Not sisters"))

@client.on(command(pattern=r"^/family(?:@\w+)?(?:\s+.*)?$"))
async def cmd_family(event):
    uid, name = await resolve_target(event)
    if not uid:
        sender = await event.get_sender()
        uid = sender.id
        name = getattr(sender, "first_name", "you")

    sections = []

    # Spouse
    m = get_marriage(uid)
    if m:
        other_id = m["user2_id"] if m["user1_id"] == uid else m["user1_id"]
        other_name = m["user2_name"] if m["user1_id"] == uid else m["user1_name"]
        romance = m["romance"] or 0
        hearts = "❤️" * min(5, romance // 10) + "🤍" * max(0, 5 - romance // 10)
        sections.append(
            f"   💍  **Spouse**\n"
            f"      └─ {mention(other_id, other_name)} · {hearts} ({romance})"
        )

    # Parent
    p = get_parent(uid)
    if p:
        sections.append(
            f"   👨  **Parent**\n"
            f"      └─ {mention(p['parent_id'], p['parent_name'])}"
        )

    # Children
    kids = get_children(uid)
    if kids:
        kid_list = ", ".join(mention(k["child_id"], k["child_name"]) for k in kids[:10])
        extra = f" (+{len(kids)-10} more)" if len(kids) > 10 else ""
        sections.append(
            f"   👶  **Children** ({len(kids)})\n"
            f"      └─ {kid_list}{extra}"
        )

    # Siblings
    sibs = get_siblings(uid)
    if sibs:
        sib_list = ", ".join(mention(s["child_id"], s["child_name"]) for s in sibs[:10])
        sections.append(
            f"   👥  **Siblings** ({len(sibs)})\n"
            f"      └─ {sib_list}"
        )

    # Friends
    friends = get_friends(uid)
    if friends:
        f_list = ", ".join(mention(fid, fname) for fid, fname in friends[:10])
        extra = f" (+{len(friends)-10} more)" if len(friends) > 10 else ""
        sections.append(
            f"   🤝  **Friends** ({len(friends)})\n"
            f"      └─ {f_list}{extra}"
        )

    # Brothers
    bros = get_bonds(uid, "brother")
    if bros:
        b_list = ", ".join(mention(bid, bname) for bid, bname in bros)
        sections.append(
            f"   🤜  **Brothers** ({len(bros)})\n"
            f"      └─ {b_list}"
        )

    # Sisters
    sis = get_bonds(uid, "sister")
    if sis:
        s_list = ", ".join(mention(sid, sname) for sid, sname in sis)
        sections.append(
            f"   🤛  **Sisters** ({len(sis)})\n"
            f"      └─ {s_list}"
        )

    if not sections:
        return await event.reply(
            f"👪  **{name}'s Family**\n\n"
            f"   _No family connections yet._\n\n"
            f"   {BULLET} `/marry @user` — propose\n"
            f"   {BULLET} `/adopt @user` — adopt\n"
            f"   {BULLET} `/friend @user` — befriend"
        )

    body = "\n\n".join(sections)
    await event.reply(f"👪  **{name}'s Family**\n\n{body}")


@client.on(command(pattern=r"^/relations(?:@\w+)?(?:\s+.*)?$"))
async def cmd_relations(event):
    uid, name = await resolve_target(event)
    if not uid:
        sender = await event.get_sender()
        uid = sender.id
        name = getattr(sender, "first_name", "you")

    fields = []

    m = get_marriage(uid)
    if m:
        other_id = m["user2_id"] if m["user1_id"] == uid else m["user1_id"]
        other_name = m["user2_name"] if m["user1_id"] == uid else m["user1_name"]
        fields.append(("💍 Spouse", mention(other_id, other_name)))
    else:
        fields.append(("💍 Spouse", "—"))

    p = get_parent(uid)
    fields.append(("👨 Parent", mention(p["parent_id"], p["parent_name"]) if p else "—"))

    kids = get_children(uid)
    kid_text = ", ".join(mention(k["child_id"], k["child_name"]) for k in kids[:5]) if kids else "—"
    if len(kids) > 5:
        kid_text += f" (+{len(kids)-5})"
    fields.append((f"👶 Children ({len(kids)})", kid_text))

    sibs = get_siblings(uid)
    sib_text = ", ".join(mention(s["child_id"], s["child_name"]) for s in sibs[:5]) if sibs else "—"
    fields.append((f"👥 Siblings ({len(sibs)})", sib_text))

    friends = get_friends(uid)
    friend_text = ", ".join(mention(fid, fname) for fid, fname in friends[:5]) if friends else "—"
    if len(friends) > 5:
        friend_text += f" (+{len(friends)-5})"
    fields.append((f"🤝 Friends ({len(friends)})", friend_text))

    bros = get_bonds(uid, "brother")
    fields.append((f"🤜 Brothers ({len(bros)})",
                   ", ".join(mention(b, n) for b, n in bros[:5]) if bros else "—"))

    sis = get_bonds(uid, "sister")
    fields.append((f"🤛 Sisters ({len(sis)})",
                   ", ".join(mention(s, n) for s, n in sis[:5]) if sis else "—"))

    total = len(kids) + len(sibs) + len(friends) + len(bros) + len(sis) + (1 if m else 0) + (1 if p else 0)
    fields.append(("👪 Total", str(total)))

    body = "\n\n".join(f"   {BULLET} {k}: {v}" for k, v in fields)
    await event.reply(f"🔗  **{name}'s Relations**\n\n{body}")


@client.on(command(pattern=r"^/tree(?:@\w+)?$"))
async def cmd_tree(event):
    cur.execute("SELECT * FROM marriages ORDER BY married_at DESC LIMIT 20")
    marriages = cur.fetchall()
    if not marriages:
        return await event.reply(
            "🌳  **Global Family Tree**\n\n"
            "   _No families yet._\n\n"
            "   Start with `/marry @user`"
        )

    lines = []
    for m in marriages[:10]:
        u1 = mention(m["user1_id"], m["user1_name"])
        u2 = mention(m["user2_id"], m["user2_name"])
        lines.append(f"   💍 **{u1}** ⚭ **{u2}**")

        # Direct children of either spouse
        cur.execute(
            "SELECT child_id, child_name FROM adoptions WHERE parent_id IN (?,?)",
            (m["user1_id"], m["user2_id"])
        )
        kids = cur.fetchall()
        for k in kids[:5]:
            lines.append(f"      👶 {mention(k['child_id'], k['child_name'])}")
        if len(kids) > 5:
            lines.append(f"      ... +{len(kids)-5} more")
        lines.append("")

    if len(marriages) > 10:
        lines.append(f"   _... and {len(marriages)-10} more families_")

    await event.reply("🌳  **Global Family Tree**\n\n" + "\n".join(lines))

def profile_name(uid, fallback):
    from html import escape
    name = " ".join((get_display_name(uid, fallback) or str(uid)).split())[:40]
    return escape(name, quote=False)


def profile_link(uid, fallback):
    return f'<a href="tg://user?id={uid}">{profile_name(uid, fallback)}</a>'


def profile_panel(chat, uid, fallback, owner, page="home"):
    name = profile_name(uid, fallback)
    tabs = {"home": "Overview", "bonds": "Bonds"}
    if chat < 0:
        tabs["today"] = "Today"
    if uid == owner:
        tabs["edit"] = "Edit"
    if page not in tabs:
        page = "home"
    lines = [f"🖤  {lettering('Aviku Profile')}  🩷", "",
             f"<b>{name}</b>  ·  <code>{uid}</code>", ""]
    if page == "edit":
        lines += ["<b>Make it yours</b>", "These changes apply in every group.", "",
                  "✎  <code>/setname Alex</code> · Pick a name",
                  "📷  /setphoto · Reply to a photo, GIF or video",
                  "↺  /clearname · Restore your Telegram name",
                  "↺  /clearphoto · Remove your custom photo", "",
                  "Open /profile again after changing your photo."]
    elif page == "bonds":
        lines.append("<b>Family &amp; friends</b>  ·  All groups")
        marriage = get_marriage(uid)
        parent = get_parent(uid)
        if marriage:
            partner = "user2" if marriage["user1_id"] == uid else "user1"
            link = profile_link(marriage[partner+"_id"], marriage[partner+"_name"])
            lines.append(f"💍  Married to {link}  ·  {marriage['romance'] or 0} romance")
        if parent:
            lines.append("🌱  Parent · " + profile_link(parent["parent_id"], parent["parent_name"]))
        kids, friends = get_children(uid), get_friends(uid)
        brothers, sisters = get_bonds(uid, "brother"), get_bonds(uid, "sister")
        lines += [f"🧸  Children · {len(kids)}     Friends · {len(friends)}",
                  f"🌸  Brothers · {len(brothers)}     Sisters · {len(sisters)}"]
        if friends:
            lines += ["", "🤝  " + "  ·  ".join(profile_link(u, n) for u, n in friends[:3])]
        if not any((marriage, parent, kids, friends, brothers, sisters)):
            lines += ["", "No bonds yet. Open /help to explore social commands."]
    elif chat > 0:
        if uid == owner:
            lines.extend(my_stats(uid).split(RULE, 1)[1].strip().splitlines())
            lines.insert(4, "<b>Your activity across groups</b>")
        else:
            lines.append("Open /profile in a shared group to see activity there.")
    else:
        row = get_streak(chat, uid)
        today = _today_str()
        active = (today, _yesterday_str())
        count = row["today_count"] if row and row["last_counted"] == today else 0
        days = row["current"] if row and row["last_streak_day"] in active else 0
        best = row["longest"] if row else 0
        if page == "home":
            rank = "Unranked"
            if days:
                place = cur.execute(
                    "SELECT 1+COUNT(*) FROM streaks WHERE chat_id=? AND current>? "
                    "AND last_streak_day IN (?,?)", (chat, days, *active)).fetchone()[0]
                rank = f"#{place}"
            lines += ["<b>In this group</b>",
                      f"💬  Messages · {get_total_messages(chat, uid):,}",
                      f"🔥  Streak · {days}d     Best · {best}d",
                      f"🏆  Streak rank · {rank}"]
        else:
            lines.append("<b>Today in this group</b>")
        filled = min(10, count * 10 // STREAK_THRESHOLD)
        left = max(0, STREAK_THRESHOLD - count)
        lines += ["", f"🩷  Daily goal   {count:,} / {STREAK_THRESHOLD}",
                  "▰" * filled + "▱" * (10 - filled) + f"   {min(100, count * 100 // STREAK_THRESHOLD)}%",
                  f"{left} more to reach today’s goal" if left else "Goal reached ✨"]
        if page == "today":
            cutoff = time.time() - 86400
            pick = cur.execute("SELECT * FROM waifu_daily WHERE chat_id=? AND user_id=? AND set_at>?",
                               (chat, uid, cutoff)).fetchone()
            pair = cur.execute("SELECT * FROM couple_daily WHERE chat_id=? AND (user1_id=? OR user2_id=?) AND set_at>?",
                               (chat, uid, uid, cutoff)).fetchone()
            lines += ["Resets at midnight UTC", "", "<b>Daily picks</b>"]
            lines.append("💖  Waifu · " + (profile_link(pick["waifu_id"], pick["waifu_name"]) if pick else "No active pick"))
            match = "No active match"
            if pair:
                partner = "user2" if pair["user1_id"] == uid else "user1"
                match = profile_link(pair[partner+"_id"], pair[partner+"_name"])
            lines.append("🎀  Couple · " + match)

    def button(label, target):
        return Button.inline(label, f"pf:{owner}:{uid}:{target}".encode())

    nav = [button(label, key) for key, label in tabs.items() if key != page]
    return "\n".join(lines), [nav, [button("Refresh", page), button("Close", "close")]]


async def send_profile(event, uid, default_name):
    card, buttons = profile_panel(event.chat_id, uid, default_name, event.sender_id)
    prof = get_profile(uid)
    ref = prof["photo_ref"] if prof else None
    if ref and ref.startswith("msg:"):
        try:
            _, src_chat, src_id = ref.split(":")
            msg = await client.get_messages(int(src_chat), ids=int(src_id))
            if msg and msg.media:
                return await client.send_file(event.chat_id, msg.media, caption=card,
                                              buttons=buttons, parse_mode="html")
        except Exception as exc:
            log(f"[profile photo failed] {type(exc).__name__}")
    return await event.reply(card, buttons=buttons, parse_mode="html", link_preview=False)


@client.on(command(pattern=r"^/profile(?:@\w+)?(?:\s+.*)?$"))
async def cmd_profile(event):
    uid, name = await resolve_target(event)
    if uid is None and not event.is_reply and len((event.message.message or "").split()) == 1:
        sender = await event.get_sender()
        uid, name = sender.id, getattr(sender, "first_name", None)
    if not isinstance(uid, int) or not 0 < uid < 2**63:
        return await event.reply("I couldn’t find that member. Reply to their message or use /profile @username.")
    return await send_profile(event, uid, name)


@client.on(events.CallbackQuery(data=re.compile(rb"^pf:(\d+):(\d+):(home|bonds|today|edit|close)$")))
async def profile_button(event):
    from telethon.errors import MessageNotModifiedError
    _, owner, uid, page = event.data.decode().split(":")
    owner, uid = int(owner), int(uid)
    if owner != event.sender_id:
        return await event.answer("Open /profile to use your own controls.", alert=True)
    if page == "close":
        await event.answer()
        return await event.delete()
    try:
        user = await event.get_sender() if uid == owner else await client.get_entity(uid)
        name = getattr(user, "first_name", None)
    except Exception:
        row = get_streak(event.chat_id, uid)
        name = row["name"] if row else str(uid)
    text, buttons = profile_panel(event.chat_id, uid, name, owner, page)
    try:
        await event.edit(text, buttons=buttons, parse_mode="html", link_preview=False)
    except MessageNotModifiedError:
        return await event.answer("Already up to date")
    await event.answer()


@client.on(command(pattern=r"^/setname(?:@\w+)?\s+(.+)$"))
async def cmd_setname(event):
    sender = await event.get_sender()
    name = event.pattern_match.group(1).strip()

    if not name:
        return await event.reply(error("Usage", "`/setname <your custom name>`"))

    if len(name) > 40:
        return await event.reply(error("Too long", "Max 40 characters"))

    if name_taken(name, exclude_user_id=sender.id):
        return await event.reply(error("Name taken", "Someone else already uses that name"))

    cur.execute(
        "INSERT OR REPLACE INTO user_profiles(user_id,custom_name,photo_ref,updated_at) "
        "VALUES(?,?,COALESCE((SELECT photo_ref FROM user_profiles WHERE user_id=?), NULL),?)",
        (sender.id, name, sender.id, time.time())
    )
    conn.commit()

    await event.reply(
        f"✅  **Custom name set globally**\n\n"
        f"   {BULLET} {name}"
    )


@client.on(command(pattern=r"^/clearname(?:@\w+)?(?:\s+.*)?$"))
async def cmd_clearname(event):
    sender = await event.get_sender()
    target_id = sender.id

    # Admin can clear others
    if await is_admin(event.chat_id, sender.id):
        uid, _ = await resolve_target(event)
        if uid:
            target_id = uid

    cur.execute("UPDATE user_profiles SET custom_name=NULL WHERE user_id=?", (target_id,))
    conn.commit()
    await event.reply("✅  Custom name removed globally")


@client.on(command(pattern=r"^/setphoto(?:@\w+)?$"))
async def cmd_setphoto(event):
    chat_id = event.chat_id
    sender = await event.get_sender()

    if not event.is_reply:
        return await event.reply(error("Usage", "Reply to a photo/GIF/video with `/setphoto`"))

    msg = await event.get_reply_message()
    if not msg or not msg.media:
        return await event.reply(error("No media", "Reply to a photo, GIF, or video"))

    ref = f"msg:{chat_id}:{msg.id}"

    cur.execute(
        "INSERT OR REPLACE INTO user_profiles(user_id,custom_name,photo_ref,updated_at) "
        "VALUES(?,COALESCE((SELECT custom_name FROM user_profiles WHERE user_id=?), NULL),?,?)",
        (sender.id, sender.id, ref, time.time())
    )
    conn.commit()

    await event.reply("✅  **Profile photo set globally**")


@client.on(command(pattern=r"^/clearphoto(?:@\w+)?(?:\s+.*)?$"))
async def cmd_clearphoto(event):
    sender = await event.get_sender()
    target_id = sender.id

    if await is_admin(event.chat_id, sender.id):
        uid, _ = await resolve_target(event)
        if uid:
            target_id = uid

    cur.execute("UPDATE user_profiles SET photo_ref=NULL WHERE user_id=?", (target_id,))
    conn.commit()
    await event.reply("✅  Profile photo removed globally")
    
# ═══════════════════════════════════════════════════════════
# USER STATS
# ═══════════════════════════════════════════════════════════

def get_total_messages(chat_id: int, user_id: int) -> int:
    cur.execute(
        "SELECT total_messages FROM user_stats WHERE chat_id=? AND user_id=?",
        (chat_id, user_id)
    )
    row = cur.fetchone()
    return row["total_messages"] if row else 0


def increment_messages(chat_id: int, user_id: int):
    cur.execute(
        "INSERT INTO user_stats(chat_id, user_id, total_messages) VALUES(?,?,1) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET total_messages = total_messages + 1",
        (chat_id, user_id)
    )
    conn.commit()



if __name__ == "__main__":
    try:
        client.loop.run_until_complete(main())
    except KeyboardInterrupt:
        print("\n👋 Shutting down cleanly…")
    finally:
        try:
            client.loop.run_until_complete(client.disconnect())
        except Exception:
            pass

