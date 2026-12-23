"""Install an offline speech-recognition model into models/vosk.
  python scripts/get_vosk_model.py                download the small English model (about 40 MB) after asking
  python scripts/get_vosk_model.py --yes          same, without asking
  python scripts/get_vosk_model.py --url URL      another model from https://alphacephei.com/vosk/models
  python scripts/get_vosk_model.py --zip FILE     install from a zip you copied to this PC (no internet needed)
"""
import argparse
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "models" / "vosk"
DEFAULT_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--zip")
    a = ap.parse_args()
    DEST.mkdir(parents=True, exist_ok=True)
    if a.zip:
        archive = Path(a.zip)
        if not archive.exists():
            print(f"File not found: {archive}")
            return 1
    else:
        if not a.yes:
            answer = input(f"Download speech model from\n  {a.url}\ninto {DEST}? (about 40 MB for the default) [y/N] ")
            if answer.strip().lower() not in ("y", "yes"):
                print("Nothing downloaded.")
                return 0
        archive = DEST / a.url.rsplit("/", 1)[-1]
        print("Downloading...")
        try:
            urllib.request.urlretrieve(a.url, archive)
        except Exception as e:  # noqa: BLE001
            print(f"Download failed: {e}\nDownload the zip in a browser and run this script with --zip <file>.")
            return 1
    print("Unpacking...")
    with zipfile.ZipFile(archive) as z:
        z.extractall(DEST)
    if not a.zip:
        archive.unlink()
    if not any(p.is_dir() for p in DEST.rglob("am")):
        print("The archive did not contain a Vosk model (no 'am' folder found).")
        return 1
    print(f"Speech model installed in {DEST}. Restart StudyMate if it is running.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
