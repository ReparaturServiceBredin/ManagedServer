"""Ersatz für rsb.backup."""
import zipfile
from datetime import datetime
from pathlib import Path


def backup_erstellen(daten_dir, db_pfad, einst=None):
    ziel = Path(daten_dir) / "backups" / f"backup_{datetime.now():%Y-%m-%d_%H%M%S}.zip"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ziel, "w") as z:
        z.write(db_pfad, "buchhaltung.db")
    return ziel, None
