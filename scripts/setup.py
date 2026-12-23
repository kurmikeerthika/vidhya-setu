"""Installs dependencies into the virtual environment that runs this script, prepares the frontend,
creates the database and reports which local models are present. It never downloads AI models."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"


def run(cmd, cwd=None):
    print("  > " + (cmd if isinstance(cmd, str) else " ".join(map(str, cmd))))
    return subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str)).returncode


def pip(*args):
    return run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *args])


def main():
    args = set(sys.argv[1:])
    if "--lite" in args:  # smallest install: no ChromaDB (SQLite vectors instead), no voice packages
        args |= {"--no-vector", "--no-voice"}
    if sys.prefix == sys.base_prefix:
        print("Run setup.bat (Windows) or setup.sh (Linux/macOS) instead of this file, so a virtual environment is used.")
        return 1

    print("\n[1/5] Installing backend dependencies")
    if pip("-r", str(ROOT / "backend" / "requirements.txt")) != 0:
        print("\nERROR: backend dependencies could not be installed. Check your internet connection and run setup again.")
        return 1

    print("\n[2/5] Installing ChromaDB (vector database for PDF search) and offline voice packages")
    if "--no-vector" in args:
        print("  ChromaDB skipped. PDF vectors are kept in SQLite.")
    elif pip("-r", str(ROOT / "backend" / "requirements-vector.txt")) != 0:
        print("  WARNING: ChromaDB failed to install. PDF search still works, with vectors kept in SQLite instead.")
    if "--no-voice" in args:
        print("  Skipped (--no-voice).")
    elif pip("-r", str(ROOT / "backend" / "requirements-voice.txt")) != 0:
        print("  WARNING: voice packages failed to install. The app still works; voice buttons will say what is missing.")

    print("\n[3/5] Frontend")
    frontend = ROOT / "frontend"
    built = (frontend / "dist" / "index.html").exists()
    npm = shutil.which("npm")
    rebuild = "--rebuild-frontend" in args or not built
    if not npm:
        print("  Node.js not found. " + ("Using the prebuilt frontend in frontend/dist (Node.js is only needed to change the UI)."
                                          if built else "ERROR: frontend/dist is missing and Node.js 18+ is needed to build it."))
        if not built:
            return 1
    elif "--skip-frontend" in args and built:
        print("  Skipped (--skip-frontend). Using the prebuilt frontend.")
    else:
        code = run("npm install --no-audit --no-fund" if WINDOWS else [npm, "install", "--no-audit", "--no-fund"], cwd=frontend)
        if code == 0 and rebuild:
            code = run("npm run build" if WINDOWS else [npm, "run", "build"], cwd=frontend)
        if code != 0:
            if (frontend / "dist" / "index.html").exists():
                print("  WARNING: npm failed. Using the prebuilt frontend in frontend/dist.")
            else:
                print("  ERROR: the frontend could not be built.")
                return 1
        elif not rebuild:
            print("  Dependencies installed. Prebuilt frontend kept (use --rebuild-frontend to rebuild it).")

    print("\n[4/5] Initialising the database")
    if run([sys.executable, str(ROOT / "scripts" / "init_db.py")]) != 0:
        return 1
    for d in ("models/vosk", "models/argos"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)

    print("\n[5/5] Checking Ollama and local models")
    run([sys.executable, str(ROOT / "scripts" / "check_env.py")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
