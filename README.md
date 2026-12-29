# VersMusic

Spotify OAuth PKCE desktop & web player with a native PipeWire audio backend and LRCLIB synchronized lyrics.

## Structure
- `server.py` — aiohttp backend handling Spotify OAuth PKCE, API proxying, playback, and LRCLIB lyrics caching.
- `vers_desktop.py` — Desktop wrapper launcher.
- `vers.sh` — Quick start script.
- `static/` — Web player UI (`index.html`, `app.js`, `style.css`, `download.html`, logos).

## Quick Start
```bash
pip install aiohttp yt-dlp
./vers.sh
```

## License
MIT — Sanchit Sharma (@07essi).
