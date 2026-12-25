# Measuring one bot instance

This project does not publish a live deployment count. A GitHub star, fork
or passing test is not evidence of a running instance. If you operate the
bot, you can check the history in your own SQLite database without uploading it.

## Read totals locally

From the project root, use Python 3.12. No Telegram login or third-party
Python packages are needed for this report.

```sh
python tools/activity.py data/bot.db
```

For a custom data volume, pass the actual path to its `bot.db` instead.
Use a consistent database backup if the running bot holds a lock. The
[script](../tools/activity.py) opens an existing database in read-only mode.
A missing file or incompatible schema is an error, not zero usage.
It prints only two totals, with no usernames, chat IDs or message bodies.

## What the numbers mean

- **Group chats with recorded activity:** distinct negative chat IDs with at
  least one recorded message. A chat migration can produce a new ID; test
  groups and groups the bot has left can still be present.
- **Recorded group messages:** sum of positive counters for those chats.
  The bot's group handler excludes commands, blank messages and known bots.
  This is historical data, not a count for the past month.

These totals are not active users, verified independent deployments or
projects that depend on this repository. Don't add overlapping backups or
extrapolate beyond the database you checked. The owner's private Telegram
command `/stats groups` also displays group identifiers; don't post its output.

## Reporting responsibly

Record the date, deployment scope and known limitations. Don't publish
small-group totals if they could expose private activity. If test activity
cannot be distinguished from real usage, say so. Never share the database.
For claims about external adoption, use separate evidence such as a public
deployment guide from another operator or a statement they agreed to share.
