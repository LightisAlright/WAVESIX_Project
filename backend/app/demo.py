"""Seed the local fictional database and serve the integrated V12 demo."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import uvicorn

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BUNDLED_SEED = BACKEND_ROOT / "demo-data" / "wavesix-seed.sqlite3"


def prepare_database(path: Path) -> tuple[int, int]:
    if path.exists() and BUNDLED_SEED.exists() and path.samefile(BUNDLED_SEED):
        raise ValueError("Choose a writable database path separate from the bundled seed")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".wavesix-seed-", dir=path.parent) as directory:
            seed = Path(directory) / "seed.sqlite3"
            copyfile(BUNDLED_SEED, seed)
            try:
                os.link(seed, path)
            except FileExistsError:
                # Another launcher finished seeding first.
                pass

    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        profiles = db.execute("SELECT count(*) FROM users").fetchone()[0]
        logs = db.execute("SELECT count(*) FROM daily_logs").fetchone()[0]
    if profiles == 0:
        raise ValueError("Database contains no demo profiles")
    return profiles, logs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    path = Path(os.environ.get("WAVESIX_DB_PATH", BACKEND_ROOT / "wavesix.sqlite3")).resolve()
    try:
        profiles, logs = prepare_database(path)
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        parser.exit(1, f"Could not prepare demo database at {path}: {error}\n")

    os.environ["WAVESIX_DB_PATH"] = str(path)
    print(f"Demo database {path} contains {profiles} profiles and {logs} logs.", flush=True)
    uvicorn.run("app.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
