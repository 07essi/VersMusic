#!/usr/bin/env python3
"""
Vers Music — Spotify Backend Server
Handles Spotify OAuth PKCE, Native PipeWire Audio Engine, Spotify Web API proxying,
and LRCLIB synchronized lyrics with smart throttling & caching.
"""
import os
import sys
import json
import time
import signal
import asyncio
import threading
import hashlib
import base64
import secrets
import subprocess
import urllib.parse
from typing import Optional, Dict, Any, List

import aiohttp
from aiohttp import web
import yt_dlp

PORT = 5588
CLIENT_ID = "65b708073fc0480ea92a077233ca87bd"
REDIRECT_URI = f"http://127.0.0.1:{PORT}/login"
SCOPES = (
    "user-read-playback-state "
    "user-modify-playback-state "
    "user-read-currently-playing "
    "playlist-read-private "
    "playlist-read-collaborative "
    "user-library-read "
    "user-library-modify "
    "user-read-recently-played "
    "user-top-read "
    "streaming"
)

CONFIG_DIR = os.path.expanduser("~/.config/vers")
CACHE_DIR = os.path.expanduser("~/.cache/vers")
TOKEN_PATH = os.path.join(CONFIG_DIR, "spotify_token.json")
APP_CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

def get_client_credentials():
    client_id = CLIENT_ID
    client_secret = None
    if os.path.exists(APP_CONFIG_PATH):
        try:
            with open(APP_CONFIG_PATH, "r") as f:
                cfg = json.load(f)
                if cfg.get("client_id"):
                    client_id = cfg["client_id"].strip()
                if cfg.get("client_secret"):
                    client_secret = cfg["client_secret"].strip()
        except Exception as e:
            print(f"[Vers] Error reading app config: {e}")
    return client_id, client_secret

os.makedirs(CONFIG_DIR, exist_ok=True)
os.makedirs(os.path.join(CACHE_DIR, "audio"), exist_ok=True)
os.makedirs(os.path.join(CACHE_DIR, "system"), exist_ok=True)

class SpotifyManager:
    def __init__(self):
        self.code_verifier: Optional[str] = None
        self.tokens: Optional[Dict[str, Any]] = None
        self.load_tokens()

    def load_tokens(self):
        if os.path.exists(TOKEN_PATH):
            try:
                with open(TOKEN_PATH, "r") as f:
                    self.tokens = json.load(f)
                    print("[Vers] Loaded existing Spotify token.")
            except Exception as e:
                print(f"[Vers] Error reading token file: {e}")
                self.tokens = None

    def save_tokens(self, tokens: Dict[str, Any]):
        self.tokens = tokens
        try:
            with open(TOKEN_PATH, "w") as f:
                json.dump(tokens, f, indent=2)
            print("[Vers] Saved updated Spotify tokens.")
        except Exception as e:
            print(f"[Vers] Error saving tokens: {e}")

    def create_auth_url(self) -> str:
        cid, _ = get_client_credentials()
        self.code_verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(self.code_verifier.encode("utf-8")).digest()
        code_challenge = base64.urlsafe_b64encode(digest).decode("utf-8").replace("=", "")

        params = {
            "client_id": cid,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
            "scope": SCOPES,
        }
        return "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(params)

    async def exchange_code(self, code: str) -> bool:
        if not self.code_verifier:
            print("[Vers] No code verifier found for exchange!")
            return False

        cid, csecret = get_client_credentials()
        data = {
            "client_id": cid,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": self.code_verifier,
        }

        headers = {}
        if csecret:
            auth_str = f"{cid}:{csecret}"
            b64_auth = base64.b64encode(auth_str.encode()).decode()
            headers["Authorization"] = f"Basic {b64_auth}"

        async with aiohttp.ClientSession() as session:
            async with session.post("https://accounts.spotify.com/api/token", data=data, headers=headers) as resp:
                if resp.status == 200:
                    res_json = await resp.json()
                    res_json["expires_at"] = time.time() + res_json.get("expires_in", 3600)
                    self.save_tokens(res_json)
                    return True
                else:
                    err_txt = await resp.text()
                    print(f"[Vers] Token exchange failed ({resp.status}): {err_txt}")
                    return False

    async def get_valid_token(self) -> Optional[str]:
        if not self.tokens:
            return None

        # Refresh 5 minutes before expiration
        if time.time() >= self.tokens.get("expires_at", 0) - 300:
            refresh_token = self.tokens.get("refresh_token")
            if not refresh_token:
                return None

            cid, csecret = get_client_credentials()
            print("[Vers] Access token expiring soon, refreshing...")
            data = {
                "client_id": cid,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
            headers = {}
            if csecret:
                auth_str = f"{cid}:{csecret}"
                b64_auth = base64.b64encode(auth_str.encode()).decode()
                headers["Authorization"] = f"Basic {b64_auth}"

            async with aiohttp.ClientSession() as session:
                async with session.post("https://accounts.spotify.com/api/token", data=data, headers=headers) as resp:
                    if resp.status == 200:
                        new_tokens = await resp.json()
                        self.tokens["access_token"] = new_tokens["access_token"]
                        self.tokens["expires_at"] = time.time() + new_tokens.get("expires_in", 3600)
                        if "refresh_token" in new_tokens:
                            self.tokens["refresh_token"] = new_tokens["refresh_token"]
                        self.save_tokens(self.tokens)
                        print("[Vers] Successfully refreshed access token.")
                    else:
                        print(f"[Vers] Failed to refresh token: {resp.status}")
                        return None

        return self.tokens.get("access_token")

    def logout(self):
        self.tokens = None
        if os.path.exists(TOKEN_PATH):
            try:
                os.remove(TOKEN_PATH)
            except Exception:
                pass


# -------------------------------------------------------------
# Discord Rich Presence (Spotify / BitChord RPC)
# -------------------------------------------------------------
class DiscordRPCManager:
    def __init__(self, client_id: str = "1543679166967193620"):
        self.client_id = client_id
        self.rpc = None
        self.connected = False
        self._lock = threading.Lock()

    def connect(self):
        try:
            from pypresence import Presence
            self.rpc = Presence(self.client_id)
            self.rpc.connect()
            self.connected = True
            print("[DiscordRPC] Connected to local Discord IPC.")
        except Exception as e:
            self.connected = False
            self.rpc = None

    def update_presence(self, track_info: Optional[Dict[str, Any]], is_playing: bool, progress_ms: int = 0):
        def _do_update():
            with self._lock:
                if not track_info:
                    self.clear()
                    return

                if not self.connected:
                    self.connect()

                if not self.connected or not self.rpc:
                    return

                try:
                    title = track_info.get("name", "Unknown Track")
                    artists = track_info.get("artists", [])
                    artist_str = ", ".join(a.get("name", "") for a in artists if isinstance(a, dict)) or "Unknown Artist"
                    album = track_info.get("album", {})
                    album_name = album.get("name", "Vers Music") if isinstance(album, dict) else "Vers Music"
                    images = album.get("images", []) if isinstance(album, dict) else []
                    cover_url = images[0].get("url") if images else "https://i.scdn.co/image/ab67616d0000b2738c681e9dd49d13f7d223f8bf"
                    duration_ms = track_info.get("duration_ms", 180000)

                    now = int(time.time())
                    start_ts = now - int(progress_ms / 1000) if is_playing else None
                    end_ts = start_ts + int(duration_ms / 1000) if (is_playing and start_ts) else None

                    buttons = []
                    track_id = track_info.get("id")
                    if track_id and not str(track_id).startswith("local_") and len(str(track_id)) == 22:
                        buttons.append({"label": "Listen on Spotify", "url": f"https://open.spotify.com/track/{track_id}"})
                    buttons.append({"label": "BitChord App", "url": "https://github.com/kushagrasinghx/BitChord"})

                    if is_playing:
                        self.rpc.update(
                            details=title[:128],
                            state=artist_str[:128],
                            large_image=cover_url,
                            large_text=album_name[:128],
                            small_image="spotify",
                            small_text="Spotify Hi-Fi (320kbps)",
                            start=start_ts,
                            end=end_ts,
                            buttons=buttons[:2]
                        )
                    else:
                        self.rpc.update(
                            details=title[:128],
                            state=f"{artist_str} • Paused"[:128],
                            large_image=cover_url,
                            large_text=album_name[:128],
                            small_image="spotify",
                            small_text="Spotify Hi-Fi (Paused)",
                            buttons=buttons[:2]
                        )
                except Exception as e:
                    self.connected = False
                    self.rpc = None

        threading.Thread(target=_do_update, daemon=True).start()

    def clear(self):
        def _do_clear():
            with self._lock:
                if self.connected and self.rpc:
                    try:
                        self.rpc.clear()
                    except Exception:
                        pass
        threading.Thread(target=_do_clear, daemon=True).start()


# -------------------------------------------------------------
# Native PipeWire / PulseAudio High-Fidelity Audio Engine
# -------------------------------------------------------------
class AudioEngine:
    def __init__(self):
        self.proc: Optional[subprocess.Popen] = None
        self.current_track: Optional[Dict[str, Any]] = None
        self.current_url: Optional[str] = None
        self.is_playing: bool = False
        self.start_time: float = 0.0
        self.pause_time: float = 0.0
        self.paused_duration: float = 0.0
        self.duration_ms: int = 180000
        self.volume: int = 70
        self.queue: List[Dict[str, Any]] = []
        self.queue_index: int = 0
        self.url_cache: Dict[str, str] = {}
        self.lock = asyncio.Lock()
        self._monitor_task = None
        self.discord_rpc = DiscordRPCManager()

    def start_monitor(self):
        if not self._monitor_task or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._track_monitor_loop())

    async def _track_monitor_loop(self):
        while True:
            await asyncio.sleep(1)
            if self.is_playing and self.proc:
                ret = self.proc.poll()
                if ret is not None:
                    print(f"[AudioEngine] Track finished playing naturally (code {ret}). Auto-advancing...")
                    self.is_playing = False
                    self.proc = None
                    await self.next()

    def stop(self):
        if self.proc:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=0.8)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        self.is_playing = False
        self.discord_rpc.clear()

    async def play_track(self, track_info: Dict[str, Any], seek_seconds: float = 0.0):
        async with self.lock:
            self.stop()
            self.current_track = track_info
            self.duration_ms = track_info.get("duration_ms") or 180000

            title = track_info.get("name", "Unknown")
            artists = track_info.get("artists", [])
            artist_names = " ".join(a.get("name", "") for a in artists if isinstance(a, dict))
            query = f"{title} {artist_names}".strip()

            await self._launch_playback(query, seek_seconds)

    async def play_query(self, query: str, track_info: Optional[Dict[str, Any]] = None, seek_seconds: float = 0.0):
        async with self.lock:
            self.stop()
            self.current_track = track_info or {
                "name": query,
                "artists": [{"name": "Vers Native Player"}],
                "duration_ms": 180000,
                "id": hashlib.md5(query.encode()).hexdigest(),
                "album": {"images": [{"url": "/static/logo.png"}]}
            }
            self.duration_ms = self.current_track.get("duration_ms", 180000)
            await self._launch_playback(query, seek_seconds)

    async def _resolve_url(self, query: str) -> Optional[str]:
        if query in self.url_cache:
            return self.url_cache[query]

        loop = asyncio.get_running_loop()
        def _extract():
            opts = {
                "format": "bestaudio/best",
                "quiet": True,
                "no_warnings": True,
                "default_search": "ytsearch",
                "source_address": "0.0.0.0",
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"ytsearch:{query}", download=False)
                if not info:
                    return None
                if "entries" in info and info["entries"]:
                    return info["entries"][0].get("url")
                return info.get("url")

        url = await loop.run_in_executor(None, _extract)
        if url:
            self.url_cache[query] = url
        return url

    async def _launch_playback(self, query: str, seek_seconds: float = 0.0):
        try:
            print(f"[AudioEngine] Resolving audio stream for: {query}")
            url = await self._resolve_url(query)
            if not url:
                print(f"[AudioEngine] Failed to resolve URL for: {query}")
                return

            self.current_url = url
            cmd = ["/usr/bin/ffmpeg"]
            if seek_seconds > 0:
                cmd.extend(["-ss", str(seek_seconds)])
            cmd.extend([
                "-reconnect", "1",
                "-reconnect_streamed", "1",
                "-reconnect_delay_max", "5",
                "-i", url,
                "-vn",
                "-f", "pulse",
                "default",
                "-loglevel", "error"
            ])

            self.proc = subprocess.Popen(cmd)
            self.start_time = time.time() - seek_seconds
            self.paused_duration = 0.0
            self.is_playing = True
            print(f"[AudioEngine] Now playing: {query} (PID {self.proc.pid})")
            self.discord_rpc.update_presence(self.current_track, is_playing=True, progress_ms=int(seek_seconds * 1000))
            self.start_monitor()
        except Exception as e:
            print(f"[AudioEngine] Launch playback error: {e}")
            self.is_playing = False

    def pause(self):
        if self.proc and self.is_playing:
            try:
                os.kill(self.proc.pid, signal.SIGSTOP)
                self.is_playing = False
                self.pause_time = time.time()
                self.discord_rpc.update_presence(self.current_track, is_playing=False, progress_ms=self.get_progress_ms())
                print("[AudioEngine] Playback paused.")
            except Exception as e:
                print(f"[AudioEngine] Pause error: {e}")

    def resume(self):
        if self.proc and not self.is_playing:
            try:
                os.kill(self.proc.pid, signal.SIGCONT)
                self.is_playing = True
                self.paused_duration += time.time() - self.pause_time
                self.discord_rpc.update_presence(self.current_track, is_playing=True, progress_ms=self.get_progress_ms())
                print("[AudioEngine] Playback resumed.")
            except Exception as e:
                print(f"[AudioEngine] Resume error: {e}")
        elif not self.proc and self.current_track:
            asyncio.create_task(self.play_track(self.current_track, seek_seconds=self.get_progress_ms() / 1000))

    async def seek(self, position_ms: int):
        if not self.current_track:
            return
        seek_sec = max(0, position_ms / 1000)
        await self.play_track(self.current_track, seek_seconds=seek_sec)

    def set_queue(self, tracks: List[Dict[str, Any]], start_index: int = 0):
        self.queue = tracks
        self.queue_index = max(0, min(start_index, len(tracks) - 1)) if tracks else 0

    async def next(self):
        if self.queue and len(self.queue) > 0:
            self.queue_index = (self.queue_index + 1) % len(self.queue)
            track = self.queue[self.queue_index]
            await self.play_track(track)
            return track
        return None

    async def previous(self):
        if self.queue and len(self.queue) > 0:
            self.queue_index = (self.queue_index - 1 + len(self.queue)) % len(self.queue)
            track = self.queue[self.queue_index]
            await self.play_track(track)
            return track
        return None

    def set_volume(self, percent: int):
        self.volume = max(0, min(100, percent))
        try:
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{self.volume}%"], check=False)
        except Exception as e:
            print(f"[AudioEngine] Volume set error: {e}")

    def get_progress_ms(self) -> int:
        if not self.proc:
            return 0
        if not self.is_playing:
            return max(0, min(self.duration_ms, int((self.pause_time - self.start_time - self.paused_duration) * 1000)))
        return max(0, min(self.duration_ms, int((time.time() - self.start_time - self.paused_duration) * 1000)))

    def get_player_state(self) -> Optional[Dict[str, Any]]:
        if not self.current_track:
            return None
        return {
            "is_playing": self.is_playing,
            "progress_ms": self.get_progress_ms(),
            "item": self.current_track,
            "shuffle_state": False,
            "repeat_state": "off",
            "volume_percent": self.volume,
        }


audio_engine = AudioEngine()
spotify = SpotifyManager()
sockets: set = set()

# In-memory Smart Cache to prevent Spotify 429 Rate Limits
MEM_CACHE = {
    "user": None,
    "user_ts": 0,
    "devices": [],
    "devices_ts": 0,
    "player": None,
    "player_ts": 0,
    "playlists": None,
    "playlists_ts": 0,
    "tracks": None,
    "tracks_ts": 0,
    "recent": None,
    "recent_ts": 0,
    "rate_limit_until": 0,
}

# Helper for Spotify API calls
async def spotify_api(endpoint: str, method: str = "GET", json_data: Any = None, params: Dict = None) -> Any:
    now = time.time()
    if now < MEM_CACHE["rate_limit_until"]:
        wait_left = int(MEM_CACHE["rate_limit_until"] - now)
        return {"error": {"status": 429, "message": f"Rate limited. Retrying in {wait_left}s"}}, 429

    token = await spotify.get_valid_token()
    if not token:
        return None, 401

    url = f"https://api.spotify.com/v1/{endpoint.lstrip('/')}"
    headers = {"Authorization": f"Bearer {token}"}

    async with aiohttp.ClientSession() as session:
        async with session.request(method, url, headers=headers, json=json_data, params=params) as resp:
            if resp.status == 204:
                return {}, 204

            if resp.status == 429:
                retry_after = int(resp.headers.get("Retry-After", 15))
                MEM_CACHE["rate_limit_until"] = time.time() + retry_after
                print(f"[Vers] ⚠️ Spotify 429 rate limit hit! Backing off for {retry_after}s.")
                return {"error": {"status": 429, "message": f"Rate limit. Backoff {retry_after}s"}}, 429

            try:
                data = await resp.json()
            except Exception:
                data = await resp.text()
            return data, resp.status


# Route Handlers
async def handle_index(request):
    static_file = os.path.join(os.path.dirname(__file__), "static", "index.html")
    return web.FileResponse(static_file)

async def handle_download_page(request):
    dl_file = os.path.join(os.path.dirname(__file__), "static", "download.html")
    return web.FileResponse(dl_file)

async def handle_auth_start(request):
    url = spotify.create_auth_url()
    return web.json_response({"url": url})

async def handle_login_callback(request):
    code = request.query.get("code")
    error = request.query.get("error")

    if error:
        return web.Response(
            text=f"<h3>Authentication Error: {error}</h3><p><a href='/'>Return to Vers</a></p>",
            content_type="text/html"
        )

    if not code:
        return web.Response(text="<h3>Missing code</h3>", content_type="text/html")

    success = await spotify.exchange_code(code)
    if success:
        raise web.HTTPFound("/")
    else:
        return web.Response(text="<h3>Failed to exchange token</h3>", content_type="text/html")

async def handle_logout(request):
    spotify.logout()
    audio_engine.stop()
    return web.json_response({"success": True})

async def handle_status(request):
    token = await spotify.get_valid_token()
    if not token:
        return web.json_response({
            "authenticated": False,
            "user": None,
            "device": None,
            "player": None
        })

    now = time.time()

    # 1. Cached User Profile (cached for 1 hour)
    if not MEM_CACHE["user"] or (now - MEM_CACHE["user_ts"] > 3600):
        user_info, status = await spotify_api("me")
        if status == 200 and isinstance(user_info, dict):
            MEM_CACHE["user"] = user_info
            MEM_CACHE["user_ts"] = now

    # Player state from native AudioEngine
    player_state = audio_engine.get_player_state()

    vers_device = {
        "id": "vers_pipewire",
        "is_active": True,
        "is_private_session": False,
        "is_restricted": False,
        "name": "Vers (PipeWire 320kbps)",
        "type": "Computer",
        "volume_percent": audio_engine.volume
    }

    return web.json_response({
        "authenticated": True,
        "user": MEM_CACHE["user"],
        "device": vers_device,
        "devices": [vers_device],
        "player": player_state,
    })

async def handle_me(request):
    if MEM_CACHE["user"]:
        return web.json_response(MEM_CACHE["user"])
    data, status = await spotify_api("me")
    if status == 200:
        MEM_CACHE["user"] = data
        MEM_CACHE["user_ts"] = time.time()
    return web.json_response(data, status=status)

async def handle_playlists(request):
    now = time.time()
    if MEM_CACHE["playlists"] and (now - MEM_CACHE["playlists_ts"] < 60):
        return web.json_response(MEM_CACHE["playlists"])

    limit = request.query.get("limit", "50")
    data, status = await spotify_api(f"me/playlists?limit={limit}")
    if status == 200:
        MEM_CACHE["playlists"] = data
        MEM_CACHE["playlists_ts"] = now
    return web.json_response(data, status=status)

async def handle_tracks(request):
    now = time.time()
    if MEM_CACHE["tracks"] and (now - MEM_CACHE["tracks_ts"] < 60):
        return web.json_response(MEM_CACHE["tracks"])

    limit = request.query.get("limit", "50")
    offset = request.query.get("offset", "0")
    data, status = await spotify_api(f"me/tracks?limit={limit}&offset={offset}")
    if status == 200:
        MEM_CACHE["tracks"] = data
        MEM_CACHE["tracks_ts"] = now
    return web.json_response(data, status=status)

async def handle_recently_played(request):
    now = time.time()
    if MEM_CACHE["recent"] and (now - MEM_CACHE["recent_ts"] < 60):
        return web.json_response(MEM_CACHE["recent"])

    limit = request.query.get("limit", "30")
    data, status = await spotify_api(f"me/player/recently-played?limit={limit}")
    if status == 200:
        MEM_CACHE["recent"] = data
        MEM_CACHE["recent_ts"] = now
    return web.json_response(data, status=status)

async def handle_playlist_tracks(request):
    playlist_id = request.match_info["id"]
    data, status = await spotify_api(f"playlists/{playlist_id}")
    return web.json_response(data, status=status)

async def handle_album_tracks(request):
    album_id = request.match_info["id"]
    data, status = await spotify_api(f"albums/{album_id}")
    return web.json_response(data, status=status)

async def handle_search(request):
    q = request.query.get("q", "")
    stype = request.query.get("type", "track,artist,album,playlist")
    if not q:
        return web.json_response({"tracks": {"items": []}})
    params = {"q": q, "type": stype, "limit": "20"}
    data, status = await spotify_api("search", params=params)
    return web.json_response(data, status=status)

async def handle_play(request):
    body = await request.json() if request.can_read_body else {}

    # 1. Direct query playback
    if "query" in body and body["query"]:
        asyncio.create_task(audio_engine.play_query(body["query"], body.get("track")))
        return web.json_response({"success": True})

    # 2. Track Object directly provided
    if "track" in body and isinstance(body["track"], dict):
        asyncio.create_task(audio_engine.play_track(body["track"]))
        return web.json_response({"success": True})

    # 3. Context URI provided (e.g. Playlist or Album)
    if "context_uri" in body and body["context_uri"]:
        curi = body["context_uri"]
        parts = curi.split(":")
        ctype = parts[1] if len(parts) > 2 else "playlist"
        cid = parts[-1]

        endpoint = f"playlists/{cid}" if ctype == "playlist" else f"albums/{cid}"
        data, status = await spotify_api(endpoint)
        if status == 200 and isinstance(data, dict):
            items = data.get("tracks", {}).get("items", [])
            tracks = []
            for item in items:
                t = item.get("track") if "track" in item else item
                if t:
                    tracks.append(t)
            if tracks:
                audio_engine.set_queue(tracks, 0)
                asyncio.create_task(audio_engine.play_track(tracks[0]))
                return web.json_response({"success": True, "tracks_count": len(tracks)})

    # 4. Track URIs provided (e.g. ["spotify:track:xxx"])
    if "uris" in body and body["uris"]:
        uris = body["uris"]
        track_id = uris[0].split(":")[-1]
        track_data, status = await spotify_api(f"tracks/{track_id}")
        if status == 200 and isinstance(track_data, dict):
            asyncio.create_task(audio_engine.play_track(track_data))
            return web.json_response({"success": True})

    # 5. Empty body -> Resume if paused
    if not audio_engine.is_playing:
        audio_engine.resume()
        return web.json_response({"success": True})

    return web.json_response({"success": True})

async def handle_pause(request):
    audio_engine.pause()
    return web.json_response({"success": True})

async def handle_next(request):
    next_track = await audio_engine.next()
    return web.json_response({"success": True, "track": next_track})

async def handle_previous(request):
    prev_track = await audio_engine.previous()
    return web.json_response({"success": True, "track": prev_track})

async def handle_seek(request):
    pos = int(request.query.get("position_ms", "0"))
    await audio_engine.seek(pos)
    return web.json_response({"success": True, "position_ms": pos})

async def handle_volume(request):
    vol = int(request.query.get("volume_percent", "70"))
    audio_engine.set_volume(vol)
    return web.json_response({"success": True, "volume_percent": vol})

async def handle_shuffle(request):
    state = request.query.get("state", "true") == "true"
    return web.json_response({"success": True, "shuffle": state})

async def handle_repeat(request):
    state = request.query.get("state", "context")
    return web.json_response({"success": True, "repeat": state})

async def handle_like(request):
    track_id = request.query.get("id")
    if not track_id:
        return web.json_response({"error": "Missing id"}, status=400)
    data, status = await spotify_api(f"me/tracks?ids={track_id}", method="PUT")
    return web.json_response(data, status=status)

async def handle_unlike(request):
    track_id = request.query.get("id")
    if not track_id:
        return web.json_response({"error": "Missing id"}, status=400)
    data, status = await spotify_api(f"me/tracks?ids={track_id}", method="DELETE")
    return web.json_response(data, status=status)

async def handle_lyrics(request):
    track = request.query.get("track", "")
    artist = request.query.get("artist", "")
    duration = request.query.get("duration", "")

    if not track:
        return web.json_response({"synced": False, "lines": []})

    params = {"track_name": track, "artist_name": artist}
    if duration:
        try:
            params["duration"] = int(float(duration))
        except ValueError:
            pass

    async with aiohttp.ClientSession() as session:
        try:
            async with session.get("https://lrclib.net/api/get", params=params, timeout=4) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    synced_raw = data.get("syncedLyrics")
                    if synced_raw:
                        lines = []
                        for line in synced_raw.splitlines():
                            line = line.strip()
                            if line.startswith("[") and "]" in line:
                                time_part, text = line[1:].split("]", 1)
                                try:
                                    min_sec = time_part.split(":")
                                    mins = float(min_sec[0])
                                    secs = float(min_sec[1])
                                    total_seconds = mins * 60 + secs
                                    lines.append({"time": total_seconds, "text": text.strip()})
                                except Exception:
                                    continue
                        return web.json_response({"synced": True, "lines": lines, "plain": data.get("plainLyrics")})
                    elif data.get("plainLyrics"):
                        return web.json_response({"synced": False, "plain": data.get("plainLyrics")})
        except Exception as e:
            print(f"[Vers] Lyrics fetch error: {e}")

    return web.json_response({"synced": False, "lines": []})

async def handle_ws(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    sockets.add(ws)
    try:
        async for msg in ws:
            pass
    finally:
        sockets.discard(ws)
    return ws

async def handle_get_config(request):
    cid, csecret = get_client_credentials()
    is_custom = os.path.exists(APP_CONFIG_PATH)
    return web.json_response({
        "client_id": cid if is_custom else "",
        "has_secret": bool(csecret),
        "is_custom": is_custom
    })

async def handle_save_config(request):
    body = await request.json() if request.can_read_body else {}
    cid = body.get("client_id", "").strip()
    csec = body.get("client_secret", "").strip()

    cfg = {"client_id": cid, "client_secret": csec}
    with open(APP_CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)

    MEM_CACHE["rate_limit_until"] = 0
    MEM_CACHE["user"] = None
    MEM_CACHE["tracks"] = None
    MEM_CACHE["playlists"] = None

    return web.json_response({"success": True})

RELEASES_DIR = "/home/sanchit/Projects/BitChord/releases"

async def handle_download_apk(request):
    apk_path = os.path.join(RELEASES_DIR, "BitChord-Spotify-v1.10_universal.apk")
    if not os.path.exists(apk_path):
        apk_path = os.path.join(RELEASES_DIR, "BitChord-v1.10.apk")
    if os.path.exists(apk_path):
        return web.FileResponse(apk_path, headers={
            "Content-Disposition": 'attachment; filename="BitChord-Spotify-v1.10_universal.apk"',
            "Content-Type": "application/vnd.android.package-archive"
        })
    return web.Response(text="APK not found", status=404)

async def handle_download_apk_arm64(request):
    apk_path = os.path.join(RELEASES_DIR, "BitChord-Spotify-v1.10_arm64-v8a.apk")
    if not os.path.exists(apk_path):
        apk_path = os.path.join(RELEASES_DIR, "BitChord-v1.10_arm64-v8a.apk")
    if os.path.exists(apk_path):
        return web.FileResponse(apk_path, headers={
            "Content-Disposition": 'attachment; filename="BitChord-Spotify-v1.10_arm64-v8a.apk"',
            "Content-Type": "application/vnd.android.package-archive"
        })
    return web.Response(text="APK not found", status=404)

async def handle_download_backup(request):
    backup_path = os.path.join(RELEASES_DIR, "bitchord-desktop-backup.json")
    if os.path.exists(backup_path):
        return web.FileResponse(backup_path, headers={
            "Content-Disposition": 'attachment; filename="bitchord-desktop-backup.json"',
            "Content-Type": "application/json"
        })
    return web.Response(text="Backup not found", status=404)

async def handle_player_stream(request):
    if audio_engine.current_url:
        raise web.HTTPFound(audio_engine.current_url)
    return web.json_response({"error": "No audio stream available"}, status=404)

def create_app():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/download", handle_download_page)
    app.router.add_get("/login", handle_login_callback)
    app.router.add_get("/api/status", handle_status)
    app.router.add_get("/api/auth/start", handle_auth_start)
    app.router.add_post("/api/auth/logout", handle_logout)
    app.router.add_get("/api/me", handle_me)
    app.router.add_get("/api/me/playlists", handle_playlists)
    app.router.add_get("/api/me/tracks", handle_tracks)
    app.router.add_get("/api/me/recently-played", handle_recently_played)
    app.router.add_get("/api/playlist/{id}", handle_playlist_tracks)
    app.router.add_get("/api/album/{id}", handle_album_tracks)
    app.router.add_get("/api/search", handle_search)
    app.router.add_post("/api/player/play", handle_play)
    app.router.add_post("/api/player/pause", handle_pause)
    app.router.add_post("/api/player/next", handle_next)
    app.router.add_post("/api/player/previous", handle_previous)
    app.router.add_post("/api/player/seek", handle_seek)
    app.router.add_post("/api/player/volume", handle_volume)
    app.router.add_post("/api/player/shuffle", handle_shuffle)
    app.router.add_post("/api/player/repeat", handle_repeat)
    app.router.add_post("/api/player/like", handle_like)
    app.router.add_delete("/api/player/like", handle_unlike)
    app.router.add_get("/api/player/stream", handle_player_stream)
    app.router.add_get("/api/config", handle_get_config)
    app.router.add_post("/api/config", handle_save_config)
    app.router.add_get("/api/download/apk", handle_download_apk)
    app.router.add_get("/api/download/apk-arm64", handle_download_apk_arm64)
    app.router.add_get("/download/apk", handle_download_apk)
    app.router.add_get("/download/apk-arm64", handle_download_apk_arm64)
    app.router.add_get("/download/apk/arm64", handle_download_apk_arm64)
    app.router.add_get("/BitChord-v1.10_arm64-v8a.apk", handle_download_apk_arm64)
    app.router.add_get("/BitChord-Spotify-v1.10_arm64-v8a.apk", handle_download_apk_arm64)
    app.router.add_get("/BitChord-v1.10_universal.apk", handle_download_apk)
    app.router.add_get("/BitChord-Spotify-v1.10_universal.apk", handle_download_apk)
    app.router.add_get("/api/download/backup", handle_download_backup)
    app.router.add_get("/api/lyrics", handle_lyrics)
    app.router.add_get("/ws", handle_ws)

    static_dir = os.path.join(os.path.dirname(__file__), "static")
    app.router.add_static("/static", static_dir)
    return app

if __name__ == "__main__":
    app = create_app()
    print(f"=================================================")
    print(f"  ✨ Vers Music Player Server running on port {PORT}")
    print(f"  URL: http://127.0.0.1:{PORT}")
    print(f"=================================================")
    web.run_app(app, host="0.0.0.0", port=PORT)
