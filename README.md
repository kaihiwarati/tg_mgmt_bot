# tg_mgmt_bot

## Aviku playlists

In a group with music enabled, add Miku and start a voice chat.

- Send `/play https://www.youtube.com/playlist?list=PLAYLIST_ID` with the actual public or unlisted playlist link. YouTube Music links with a list ID work too.
- Upload your own Spotify playlist export as a UTF-8 CSV with Track Name and Artist Name(s) columns, or Spotify playlist JSON. Reply to the file with `/play`. For a JSON file with several playlists, reply with `/play spotify My Playlist` using its exact name.
- Spotify exports supply titles and artists for YouTube searches. Matches can differ from the original recording. Direct Spotify links and Spotify audio streaming are unsupported. Everyone in the group can see an uploaded file, so share only the playlist you intend to make visible.

Aviku reads up to 100 YouTube entries or 100 valid Spotify rows and fills the available slots up to 100 total, including the current song. Imports preserve order. Regular requests keep the eight-track limit. Files must be at most 5 MB. Each track is limited to 15 minutes and 20 MB.

Use `/queue` to preview upcoming tracks. Admins can use `/shuffle`, `/skip`, and `/end`. With autoplay on and loop off, recommendations start after the final playable track finishes.

## Media protection

Grant Aviku Delete Messages and make sure it receives group posts. In a group, admins can use /dashboard or /antinsfw status. /nsfw and /antinudes are aliases.

- /antinsfw on (default) removes likely nudity, including in incoming admin posts. Unscannable files remain visible with a rate-limited notice.
- /antinsfw strict lowers the threshold and also removes unscannable visual media. This includes oversized files, unsupported stickers and scan timeouts.
- /antinsfw off disables scanning in that chat.

New and edited visual posts up to 20 MB are checked locally with NudeNet. Video and GIF checks sample up to 12 frames. False positives and missed content are possible. The filter acts after posting, does not scan old history or private messages, and does not classify text or linked sites. It does not ban users.
