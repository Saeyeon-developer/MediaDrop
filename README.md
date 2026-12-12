# MediaDrop

Download public videos from **YouTube, TikTok, Instagram, and X (Twitter)**. MediaDrop also saves Instagram photos and extracts audio. Use the local web app to preview a post or the JSON CLI to save files directly into a project.

> [!TIP]
> **If MediaDrop stops working, [update yt-dlp first](#troubleshooting).** On Windows, double-click `update.cmd`, then restart MediaDrop and try the same link again.

## Quick start

Install [uv](https://docs.astral.sh/uv/) and put [FFmpeg](https://ffmpeg.org/download.html) on your PATH for video and audio downloads. Photos work without FFmpeg. The first run uses uv to set up Python 3.11 or later and the pinned version of yt-dlp.

1. Download and extract the [source ZIP](https://github.com/Saeyeon-developer/MediaDrop/archive/refs/heads/main.zip) or clone this repository.
2. On Windows, double-click `start.cmd`. On any platform, you can also run the following command from the repository folder.

   ```sh
   uv run --frozen python server.py
   ```

3. In the browser, paste a link and select **Analyze link**. Choose an item, format, and quality, then select **Download**.

The web app opens in English by default. Use the language menu in the top bar to switch between **English** and **한국어** (Korean). The browser remembers your choice for this local address.

Leave the destination blank to use your Downloads folder, or enter the full path to an existing folder. The app runs up to two downloads at once and queues the rest. Press Ctrl+C in the terminal to stop the server.

## Supported media

| Source | Output |
| --- | --- |
| YouTube videos and Shorts, TikTok videos, Instagram videos and Reels, X video posts | MP4, up to 1080p by default, with 720p and best-quality options |
| Instagram photos and carousels | Highest-resolution JPG, PNG, or WebP available, without re-encoding |
| Audio from supported videos | MP3 at 192 kbps or M4A |

MediaDrop handles one public post at a time. It does not support playlists, entire channels, live streams, Stories, DRM-protected content, or posts that require sign-in or additional verification. Only download media you have permission to save.

## Command line

Run these commands from the MediaDrop folder. Replace `URL` with the link and `../my-project` with an existing project folder. The CLI works without the web server.

```sh
# Preview the available items without downloading
uv run --frozen python cli.py inspect "URL"

# Save a video or photo in the project's default media folder
uv run --frozen python cli.py download "URL" --project "../my-project"

# Save the best available video in a specific project folder
uv run --frozen python cli.py download "URL" --project "../my-project" --output-dir "public/clips" --format mp4 --quality best

# Save every photo in an Instagram carousel
uv run --frozen python cli.py download "URL" --project "../my-project" --format image --all
```

- `--project` defaults to the current working directory. MediaDrop creates `assets/videos/`, `assets/images/`, or `assets/audio/` as needed. Use `--output-dir` to choose another folder inside the project.
- `--format` accepts `auto` (default), `mp4`, `mp3`, `m4a`, or `image`. For video, `--quality` accepts `720`, `1080`, or `best`.
- If several items match, the CLI returns `selection_required` with a list of choices. Use the item's `mediaIndex` with `--index 3`, for example, or use `--all` for every matching item in the post.

## AI agents

For Codex, place the entire repository in `~/.agents/skills/mediadrop/`. Keep [SKILL.md](SKILL.md), `cli.py`, and the other project files together. For other agents, provide the path to MediaDrop and the [agent instructions](SKILL.md).

> Download the video at this link into my project's existing clips folder at the best available quality. Return the project-relative path.

The CLI writes one JSON object to standard output. Check `ok` and use `files[].relativePath` in the project or `files[].path` for local processing. Existing files are preserved and reported with `alreadyExisted`. If a batch stops on an error, `files` still lists completed items. Exit codes are `0` for success, `1` for a processing error, and `2` for invalid arguments.

## Troubleshooting

**Try updating yt-dlp first.** Sites change how they serve media, so a newer extractor may fix a link that previously worked.

1. Close MediaDrop. On Windows, double-click `update.cmd`. Alternatively, run both commands from the MediaDrop folder.

   ```sh
   uv lock --upgrade-package yt-dlp
   uv sync --frozen
   ```

2. Restart MediaDrop and retry the same link.
3. If the problem persists, check that the post opens without signing in. For video or audio, run `ffmpeg -version` to check your installation. If the site is rate-limiting requests, wait before retrying.

## Privacy

The web server listens only on `127.0.0.1`. MediaDrop contacts the source platform to inspect and download media. The browser fetches previews directly. The queue clears when the server stops. Keep absolute paths and temporary `.mediadrop/` files out of public logs.

## Development

Tests use local fixtures. Install FFmpeg and ffprobe for the conversion tests and Node.js for the JavaScript checks.

```sh
uv run --frozen python -m unittest discover -s tests -v
node --check static/app.js
node --test tests/i18n.test.cjs
```

## License

[Apache License 2.0](LICENSE)
