"""Start StudyMate Offline: make sure Ollama is up, start the local server, open the browser."""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import check_env  # noqa: E402


def ensure_ollama():
    if check_env.ollama_models() is not None:
        return
    exe = shutil.which("ollama")
    if not exe:
        return
    print("Starting Ollama in the background...")
    flags = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
    try:
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, **flags)
    except OSError as e:
        print(f"  Could not start Ollama automatically: {e}")
        return
    for _ in range(30):
        if check_env.ollama_models() is not None:
            return
        time.sleep(0.5)


def port_free(host, port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) != 0


def open_when_ready(url, host, port):
    for _ in range(120):
        if not port_free(host, port):
            webbrowser.open(url)
            return
        time.sleep(0.25)


def main():
    try:
        import uvicorn
        from app import config
    except ImportError as e:
        print(f"Dependencies are missing ({e}). Run setup.bat first.")
        return 1
    ensure_ollama()
    check_env.main()
    if not port_free(config.HOST, config.PORT):
        print(f"Port {config.PORT} is already in use. StudyMate may already be running at "
              f"http://{config.HOST}:{config.PORT} . Otherwise set STUDYMATE_PORT to another port and start again.")
        return 1
    url = f"http://{config.HOST}:{config.PORT}"
    print(f"StudyMate Offline is starting at {url}\nKeep this window open. Press Ctrl+C to stop.\n")
    if "--no-browser" not in sys.argv:
        threading.Thread(target=open_when_ready, args=(url, config.HOST, config.PORT), daemon=True).start()
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, log_level="warning", app_dir=str(ROOT / "backend"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
