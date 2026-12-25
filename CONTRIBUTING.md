# Contributing to Aviku

Start with a reproducible problem. For example: "Two groups use the same
poll number; a vote in group A changes group B." Describe expected behavior,
observed behavior and the smallest steps that reproduce the problem. Include
your Python version, OS and FFmpeg version for audio issues.

Do not post Telegram tokens, session strings, real chat IDs, database files or
private messages. Use made-up IDs and small synthetic fixtures. For a sensitive
issue, contact the maintainer privately rather than posting details publicly.

## Run the tests without a Telegram account

Use Python 3.12, FFmpeg on PATH and an isolated environment with the
[project dependencies](requirements.txt) installed as in the [setup guide](README.md#run-a-bot).
No real bot token, API key, .env file or live voice chat is needed.
On Windows, replace `python` below with `.\.venv\Scripts\python.exe` if needed.

```sh
ffmpeg -version
python -m pip check
python -m unittest discover -v
```

Run from the repository root. The suite mocks Telegram. Without FFmpeg the
audio test can be skipped, so check the final summary for skips as well as failures.

| Area | Focused command |
| --- | --- |
| Menus, surge alerts and dashboard | `python -m unittest -v test_guardian` |
| Commands and group boundaries | `python -m unittest -v test_commands` |
| Playback and queues | `python -m unittest -v test_music` |
| Interactive requests and consent | `python -m unittest -v test_play` |
| Captions and buttons | `python -m unittest -v test_style` |
| Aggregate reporting | `python -m unittest -v test_activity` |

## Send a change

1. Fork the project and create a branch from the latest main.
2. For a bug, add a failing regression test first. For group features, check
   two different chat IDs and both authorized and unauthorized callers.
3. Make the smallest change that fixes the problem. Update the relevant
   command help or setup guide if the behavior changes.
4. Run the full suite and `git diff --check`. Inspect staged files with
   `git diff --cached` before committing. Keep unrelated formatting out.
5. Open a pull request with the problem, the fix, exact test commands and
   results. Note any migration, permissions change or live behavior not tested.

[GitHub Actions](.github/workflows/tests.yml) runs the suite on pull requests
to main and on pushes to main. It needs no Telegram credentials. Submit only
code you have permission to contribute under the [project license](LICENSE).
Do not bundle third-party media without documented permission.
