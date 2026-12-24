# MediaDrop

Download public videos from **YouTube, TikTok, Instagram, and X (Twitter)**. MediaDrop also saves Instagram photos and extracts audio. Use the local web app to preview a post or the JSON CLI to save files directly into a project.

> [!TIP]
> **MediaDrop keeps yt-dlp up to date by itself.** It checks for a new version when it starts and when a download fails, then tries that download again. [More about updates](#updates)

## Quick start

Install [uv](https://docs.astral.sh/uv/) and put [FFmpeg](https://ffmpeg.org/download.html) on your PATH for video and audio downloads. Photos work without FFmpeg. The first run uses uv to set up Python 3.11 or later and yt-dlp.

For YouTube, also install [Node.js](https://nodejs.org/) 22 or later, or [Deno](https://deno.com/). yt-dlp uses either one to solve YouTube's JavaScript challenges. Without it, some qualities may be missing, and MediaDrop tells you so.

1. Download and extract the [source ZIP](https://github.com/Saeyeon-developer/MediaDrop/archive/refs/heads/main.zip) or clone this repository.
2. On Windows, double-click `start.cmd`. On any platform, you can also run the following command from the repository folder.

   ```sh
   uv run --frozen python server.py
   ```

3. In the browser, paste a link and select **Analyze link**. Choose an item, format, and quality, then select **Download**.

The web app opens in English by default. Use the language menu in the top bar to switch between **English** and **한국어** (Korean). The browser remembers your choice for this local address.

Leave the destination blank to use your Downloads folder, or enter the full path to an existing folder. The app runs up to two downloads at once and queues the rest.

**To stop MediaDrop, close its browser tab.** Downloads in progress and in the queue finish first. If you start MediaDrop while it is still running, it opens a new tab for the same queue.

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

## Updates

Sites change how they serve media, so yt-dlp needs frequent updates. MediaDrop installs them by itself:

- The web app checks for a new version each time it starts. You can use it while it checks.
- When a link or download fails, the web app and the CLI check again. If there is a newer version, they install it and try once more.
- A new version is used only after it has started correctly. Without an internet connection, MediaDrop keeps using the version it has.

Updates go to the `.engine/` folder and leave `uv.lock` unchanged. To update by hand, double-click `update.cmd` on Windows or run `uv run --frozen python engine.py`. If a new version causes trouble, delete `.engine/` to go back to the version in `uv.lock` until the next check.

## Troubleshooting

1. Check that the post opens without signing in. If the site is limiting requests, wait before retrying.
2. For video or audio, run `ffmpeg -version` to check your installation.
3. If YouTube qualities are missing, run `node --version` or `deno --version`. Node.js must be version 22 or later.
4. If the message says yt-dlp is up to date, the site may have changed just now. A fix usually comes with a later yt-dlp release.

## Privacy

The web server listens only on `127.0.0.1`. MediaDrop contacts the source platform to inspect and download media, and PyPI to update yt-dlp. The browser fetches previews directly. The queue clears when the server stops. Keep absolute paths and temporary `.mediadrop/` files out of public logs.

## Development

Tests use local fixtures. Install FFmpeg and ffprobe for the conversion tests and Node.js for the JavaScript checks.

```sh
uv run --frozen python -m unittest discover -s tests -v
node --check static/app.js
node --test tests/i18n.test.cjs
```

## License

[Apache License 2.0](LICENSE)
