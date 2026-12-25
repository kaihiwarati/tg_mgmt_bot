"""Print historical group totals only. No Telegram connection or network calls."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def totals(path: Path) -> tuple[int, int]:
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return db.execute(
            """SELECT COUNT(DISTINCT chat_id), COALESCE(SUM(total_messages), 0)
               FROM user_stats WHERE chat_id < 0 AND total_messages > 0"""
        ).fetchone()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Path to a bot.db you administer")
    args = parser.parse_args()
    try:
        groups, messages = totals(args.database)
    except (sqlite3.Error, OSError) as exc:
        parser.error(f"Cannot read user_stats. Check the database path and schema: {exc}")
    print(f"Group chats with recorded activity: {groups}")
    print(f"Recorded group messages: {messages}")


if __name__ == "__main__":
    main()
