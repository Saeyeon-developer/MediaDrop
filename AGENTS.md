# MediaDrop

For a request to save a linked video, audio track or Instagram photo, follow [SKILL.md](SKILL.md). Run [cli.py](cli.py) directly through uv. Pass the consuming project's root to `--project` so files land with the user's work.

For code changes, keep CLI and UI behavior consistent through the shared worker. Run `uv run --frozen python -m unittest discover -s tests -v` and `node --check static/app.js`. Keep local paths, session data and downloaded media out of version control.
