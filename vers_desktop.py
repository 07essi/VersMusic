#!/usr/bin/env python3
"""
Vers — Standalone Native Linux Desktop Music Player
Powered by GTK3 + WebKit2 4.1, Spotify Premium Engine & LRCLIB Synced Lyrics.
"""
import os
import sys
import time
import signal
import socket
import threading
import subprocess

# Environment tweaks for clean GTK & WebKit on Arch Linux Wayland
os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"
os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
os.environ["GTK_MODULES"] = ""
os.environ["GST_DEBUG"] = "0"
os.environ["G_MESSAGES_DEBUG"] = "none"

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import Gtk, Gdk, WebKit2, GLib

DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_SCRIPT = os.path.join(DIR, "server.py")
PYTHON_EXEC = "/home/sanchit/Projects/VersBot/.venv/bin/python"
PORT = 5588
ICON_PATH = os.path.join(DIR, "static", "logo.png")

def is_port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

class ServerRunner:
    def __init__(self):
        self.proc = None

    def start(self):
        if is_port_in_use(PORT):
            print(f"[VersDesktop] Server already running on port {PORT}.")
            return

        print(f"[VersDesktop] Spawning Vers backend server on port {PORT}...")
        self.proc = subprocess.Popen(
            [PYTHON_EXEC, SERVER_SCRIPT],
            cwd=DIR,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )

        # Wait for port to open
        for _ in range(30):
            time.sleep(0.2)
            if is_port_in_use(PORT):
                print(f"[VersDesktop] Vers backend server is ready!")
                break

    def stop(self):
        if self.proc:
            print("[VersDesktop] Stopping Vers backend server...")
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

class VersWindow(Gtk.Window):
    def __init__(self, url):
        super().__init__(title="Vers — Spotify Music Player")
        self.set_default_size(1280, 820)
        self.set_position(Gtk.WindowPosition.CENTER)
        GLib.set_prgname("vers-music")
        GLib.set_application_name("Vers")

        if os.path.exists(ICON_PATH):
            try:
                self.set_icon_from_file(ICON_PATH)
            except Exception as e:
                print(f"[VersDesktop] Could not set window icon: {e}")

        # WebKit Settings (audio handled natively via PipeWire by backend server)
        web_settings = WebKit2.Settings()
        web_settings.set_enable_webgl(True)
        web_settings.set_enable_media(False)
        web_settings.set_enable_webaudio(False)
        web_settings.set_enable_media_stream(False)
        web_settings.set_enable_mediasource(False)
        web_settings.set_enable_smooth_scrolling(True)
        web_settings.set_media_playback_requires_user_gesture(False)
        web_settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        web_settings.set_enable_developer_extras(True)

        self.webview = WebKit2.WebView.new_with_settings(web_settings)

        # Handle window creation for OAuth popups (e.g. Spotify auth)
        self.webview.connect("create", self.on_create_window)
        self.webview.connect("load-failed", self.on_load_failed)

        self.webview.load_uri(url)
        self.add(self.webview)
        self.connect("destroy", Gtk.main_quit)

    def on_load_failed(self, webview, event, uri, error):
        print(f"[VersDesktop] Load failed ({uri}): {error.message}")

    def on_create_window(self, webview, navigation_action):
        request = navigation_action.get_request()
        uri = request.get_uri()
        if "accounts.spotify.com" in uri or "127.0.0.1:5588" in uri:
            try:
                subprocess.Popen(["xdg-open", uri])
            except Exception:
                pass
        return None

def main():
    server_runner = ServerRunner()
    server_runner.start()

    app_url = f"http://127.0.0.1:{PORT}"
    win = VersWindow(url=app_url)
    win.show_all()

    def handle_sigint(*_):
        Gtk.main_quit()

    signal.signal(signal.SIGINT, handle_sigint)

    try:
        Gtk.main()
    finally:
        server_runner.stop()

if __name__ == "__main__":
    main()
