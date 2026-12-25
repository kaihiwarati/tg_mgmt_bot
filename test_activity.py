"""Exercise the reporting tool with synthetic records, never a real deployment."""

import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools.activity import main, totals


class ActivityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "bot copy #1.db"

    def seed(self, rows):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE user_stats(chat_id, user_id, total_messages)")
            db.executemany("INSERT INTO user_stats VALUES (?, ?, ?)", rows)
            db.commit()

    def test_missing_file_is_not_created(self):
        with self.assertRaises(sqlite3.OperationalError):
            totals(self.path)
        self.assertFalse(self.path.exists())

    def test_empty_database_with_schema(self):
        self.seed([])
        self.assertEqual(totals(self.path), (0, 0))

    def test_counts_chats_once_and_omits_ids_and_private_messages(self):
        self.seed([(-12345, 9876, 3), (-12345, 8765, 4), (-23456, 9876, 2),
                   (34567, 9876, 10), (-45678, 8765, 0)])
        before = self.path.read_bytes()
        with patch("sys.argv", ["activity.py", str(self.path)]), redirect_stdout(io.StringIO()) as out:
            main()
        self.assertEqual(out.getvalue().splitlines(), [
            "Group chats with recorded activity: 2", "Recorded group messages: 9"
        ])
        self.assertEqual(self.path.read_bytes(), before)
