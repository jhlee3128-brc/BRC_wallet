import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from typing import Optional

import uvicorn


HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def _wait_ready(timeout_sec: float = 12.0, server_thread: Optional[threading.Thread] = None) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if server_thread is not None and not server_thread.is_alive():
            return False
        try:
            with opener.open(f"{URL}/", timeout=1.0) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def _find_app_browser() -> str:
    for candidate in ("google-chrome", "brave-browser", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge", "brave"):
        found = shutil.which(candidate)
        if found:
            return found
    if os.name == "nt":
        roots = [os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")]
        rel_paths = (
            os.path.join("Google", "Chrome", "Application", "chrome.exe"),
            os.path.join("BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            os.path.join("Microsoft", "Edge", "Application", "msedge.exe"),
        )
        for root in roots:
            if not root:
                continue
            for rel in rel_paths:
                full = os.path.join(root, rel)
                if os.path.isfile(full):
                    return full
    if sys.platform == "darwin":
        mac_paths = (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        )
        for mp in mac_paths:
            if os.path.isfile(mp):
                return mp
    return ""


def main():
    # Ensure stdout/stderr exist in console=False GUI builds (prevents uvicorn logger crashes)
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    # Set explicit Windows AppUserModelID so taskbar pins & shortcuts keep the custom icon
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BRC.Wallet.App")
        except Exception:
            pass

    # Ensure working directory defaults to project root when .env exists alongside dist/ or .app bundle
    if getattr(sys, "frozen", False):
        if not os.path.exists(os.path.join(os.getcwd(), ".env")):
            cur = os.path.dirname(os.path.abspath(sys.executable))
            for _ in range(5):
                if os.path.exists(os.path.join(cur, ".env")):
                    os.chdir(cur)
                    break
                nxt = os.path.dirname(cur)
                if nxt == cur:
                    break
                cur = nxt

    from backend.main import app

    server = None
    server_thread = None
    if not _is_port_open(HOST, PORT):
        config = uvicorn.Config(app, host=HOST, port=PORT, log_level="warning", log_config=None)
        server = uvicorn.Server(config)
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        if not _wait_ready(12.0, server_thread):
            server.should_exit = True
            server_thread.join(timeout=5.0)
            return

    browser_bin = _find_app_browser()
    if browser_bin:
        profile_dir = os.path.join(os.path.expanduser("~"), ".cache", "brc-wallet-app")
        os.makedirs(profile_dir, mode=0o700, exist_ok=True)
        cmd = [
            browser_bin,
            f"--app={URL}",
            f"--user-data-dir={profile_dir}",
            "--start-maximized",
            "--no-first-run",
            "--no-default-browser-check",
            "--class=BRCWallet",
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(URL)
        if server is not None:
            try:
                while server.started:
                    time.sleep(1.0)
            except KeyboardInterrupt:
                pass

    if server is not None:
        server.should_exit = True
        if server_thread is not None:
            server_thread.join(timeout=5.0)


if __name__ == "__main__":
    main()
