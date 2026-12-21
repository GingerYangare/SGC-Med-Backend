from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from app.config import settings


def main():
    prefix = "sqlite:///"
    if not settings.database_url.startswith(prefix):
        raise SystemExit("Este script es para SQLite. Para PostgreSQL utilice pg_dump.")
    source = Path(settings.database_url[len(prefix):])
    if not source.is_absolute():
        source = Path.cwd() / source
    if not source.exists():
        raise SystemExit(f"No existe la base de datos: {source}")
    folder = Path("backups")
    folder.mkdir(exist_ok=True)
    target = folder / f"sgc_med_{datetime.now():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    cutoff = datetime.now() - timedelta(days=30)
    for file in folder.glob("sgc_med_*.db"):
        if datetime.fromtimestamp(file.stat().st_mtime) < cutoff:
            file.unlink()
    print(f"Respaldo creado: {target}")


if __name__ == "__main__":
    main()
