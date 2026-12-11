"""Ersatz für rsb.db (nur was die Sicherungs-Aktion des Agenten braucht)."""
import json
import sqlite3
from datetime import datetime


def jetzt():
    return datetime.now().isoformat(timespec="seconds")


def verbinden(pfad):
    con = sqlite3.connect(pfad)
    con.row_factory = sqlite3.Row
    return con


def einstellungen(con):
    return {"backup_behalten": 30}


def einstellungen_speichern(werte, con):
    pass


class Transaktion:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        return self.con

    def __exit__(self, *a):
        self.con.commit()


def protokollieren(aktion, objekt=None, objekt_id=None, details=None, con=None):
    con.execute("INSERT INTO protokoll (zeitpunkt, benutzer, aktion, objekt, objekt_id, details, hash_vorher, hash) "
                "VALUES (?,?,?,?,?,?,?,?)", (jetzt(), "system", aktion, objekt, objekt_id, json.dumps(details), "0", "0"))
