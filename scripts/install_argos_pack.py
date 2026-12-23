"""Install an Argos Translate language pack into models/argos (optional dedicated translation engine).
First:  .venv\\Scripts\\pip install -r backend\\requirements-translate.txt
Then:   python scripts/install_argos_pack.py --from en --to hi       (downloads that pack, 50-250 MB)
   or:  python scripts/install_argos_pack.py --file pack.argosmodel  (from a file, no internet needed)
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("ARGOS_PACKAGES_DIR", str(ROOT / "models" / "argos" / "packages"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src")
    ap.add_argument("--to", dest="dst")
    ap.add_argument("--file")
    a = ap.parse_args()
    try:
        import argostranslate.package as pkg
    except ImportError:
        print("Argos Translate is not installed. Run: .venv\\Scripts\\pip install -r backend\\requirements-translate.txt")
        return 1
    if a.file:
        pkg.install_from_path(a.file)
    elif a.src and a.dst:
        pkg.update_package_index()
        match = [p for p in pkg.get_available_packages() if p.from_code == a.src and p.to_code == a.dst]
        if not match:
            print(f"No Argos pack exists for {a.src}->{a.dst}. That pair will keep using the Ollama model.")
            return 1
        print("Downloading and installing...")
        pkg.install_from_path(match[0].download())
    else:
        ap.print_help()
        return 1
    print("Installed pairs:", ", ".join(f"{p.from_code}->{p.to_code}" for p in pkg.get_installed_packages()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
