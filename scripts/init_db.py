"""Create the SQLite database and tables if they do not exist yet."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import config, db  # noqa: E402

db.init()
print(f"  Database ready: {config.DB_PATH}")
