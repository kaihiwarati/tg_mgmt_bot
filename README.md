# Aviku | Telegram group management

Aviku is a Python bot for Telegram group admins. Use it to configure moderation,
run polls, and check group activity without mixing one group's reports with
another's. It uses Telethon for Telegram and SQLite for local storage.
Voice playback is optional.

[Setup](#run-a-bot) · [Testing](CONTRIBUTING.md) · [Activity counts](docs/activity.md) · [Privacy](PRIVACY.md) · [License](#license)

| In Telegram | Try this |
| --- | --- |
| Find commands in a private chat | `/start`, then `/help mute` |
| Manage a group as an admin | `/dashboard` |
| Check activity in the current group as an admin | `/stats` or `/stats active` |
| Check historical activity as a configured owner | `/stats groups` in a private chat only |

## Run a bot

Use Python 3.12, Git and FFmpeg. The tests run without Telegram credentials.
For a live instance, start with a private test group and a separate bot.

### 1. Install

**Windows (PowerShell)**

Install FFmpeg and add it to PATH. If Python is available as `python` instead
of `py`, use `python -m venv .venv` with Python 3.12.

```powershell
git clone https://github.com/kaihiwarati/tg_mgmt_bot.git
cd tg_mgmt_bot
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ffmpeg -version
Copy-Item .env.example .env -NoClobber
```

**Ubuntu 24.04 (Bash)**

```bash
sudo apt-get update
sudo apt-get install -y git python3.12-venv ffmpeg
git clone https://github.com/kaihiwarati/tg_mgmt_bot.git
cd tg_mgmt_bot
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
ffmpeg -version
cp -n .env.example .env
```

### 2. Configure

Replace the sample values in `.env` before starting. Don't share the file or
put secrets in a screenshot. Existing environment variables take precedence.

| Setting | Value for a first run |
| --- | --- |
| `API_ID`, `API_HASH` | Your numeric app ID and API hash from [Telegram API development tools](https://my.telegram.org). |
| `BOT_TOKEN` | Your bot's token from [BotFather](https://t.me/BotFather). **Leaving it blank starts a personal account login instead.** |
| `SUPERADMINS` | Your own numeric Telegram user ID. Only list trusted bot owners, separated by commas. |
| `LOG_CHANNEL`, `STARTUP_NOTIFY` | Leave empty to disable optional notifications. |
| `DEBUG` | Leave `false` for normal logging. |
| `MUSIC_SESSION` | Leave unset for a moderation-only setup. |
| `RAILWAY_VOLUME_MOUNT_PATH` | Leave unset for local storage in `data/`. If set, use a writable persistent directory. |

### 3. Start and verify

On Windows, run `.\.venv\Scripts\python.exe bot.py`. On Ubuntu, run
`python bot.py` with the environment activated. Check the startup log for
`bot=True`. If prompted for a phone number, stop with Ctrl+C and check the
token and working directory.

Send `/start` and `/help mute` privately. Add the bot to a test group, grant
only the admin permissions needed for the features you use, then try
`/dashboard` as a group admin. Check that a non-admin cannot open it.
Review the [privacy policy](PRIVACY.md) before inviting real users.

### Persistent state and Docker

The database defaults to `data/bot.db`. The Telethon login session is separate:
`bot_session.session` is written in the working directory in bot mode.
Treat both as private. Don't share session files between bot accounts.
Back up the database before upgrades. Never commit the database or session.

To run the supplied Dockerfile instead, configure `.env` first, then run:

```sh
docker build -t aviku-local .
docker run --rm --env-file .env -v aviku-data:/app/data aviku-local
```

The named volume preserves the database, not the session file. Keep the
default data path for this example. Don't run two copies on the same bot token.

## Optional voice playback

The player needs FFmpeg, a dedicated Telegram **user** session
(`MUSIC_SESSION`, a Telethon string session), and a negative `MUSIC_CHAT_ID`
for your own home group. Set that ID explicitly before enabling playback:
the home group starts enabled. Treat the session like a password. Keep it
out of logs, Git and support requests.

Configure `SUPERADMINS` first. An owner can use `/auth` and `/deauth` inside
a group to manage access. Use only media you have permission to share.

## Aviku playlists

In a group with music enabled, add Miku and start a voice chat.

- Send `/play https://www.youtube.com/playlist?list=PLAYLIST_ID` with the actual public or unlisted playlist link. YouTube Music links with a list ID work too.
- Upload your own Spotify playlist export as a UTF-8 CSV with Track Name and Artist Name(s) columns, or Spotify playlist JSON. Reply to the file with `/play`. For a JSON file with several playlists, reply with `/play spotify My Playlist` using its exact name.
- Spotify exports supply titles and artists for YouTube searches. Matches can differ from the original recording. Direct Spotify links and Spotify audio streaming are unsupported. Everyone in the group can see an uploaded file, so share only the playlist you intend to make visible.

Aviku reads up to 100 YouTube entries or 100 valid Spotify rows and fills the available slots up to 100 total, including the current song. Imports preserve order. Regular requests keep the eight-track limit. Files must be at most 5 MB. Each track is limited to 15 minutes and 20 MB.

Use `/queue` to preview upcoming tracks. Admins can use `/shuffle`, `/skip`, and `/end`. With autoplay on and loop off, recommendations start after the final playable track finishes.

## Development

Run `python -m unittest discover -v` in your activated environment.
See [CONTRIBUTING.md](CONTRIBUTING.md) for focused tests and how to report a bug.
For deployment reporting, use the [local aggregate guide](docs/activity.md).

## License

The [MIT license](LICENSE) covers the maintainer's original source code.
It does **not** grant rights to third-party code, dependencies, or bundled
media in `assets/`. Verify permissions before reusing or distributing those
items. You can run the offline tests without the bundled media.
