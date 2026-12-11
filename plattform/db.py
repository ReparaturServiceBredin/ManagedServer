"""Datenbank der Plattform (SQLite). Alle Zeitangaben in UTC als ISO-Text."""
import json
import sqlite3
from datetime import datetime, timezone

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS benutzer (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    passwort_hash    TEXT NOT NULL,
    totp_geheimnis   TEXT,
    totp_aktiv       INTEGER NOT NULL DEFAULT 0,
    totp_letzter     INTEGER NOT NULL DEFAULT 0,
    fehlversuche     INTEGER NOT NULL DEFAULT 0,
    gesperrt_bis     TEXT,
    letzte_anmeldung TEXT,
    erstellt         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS anmeldeversuche (
    id          INTEGER PRIMARY KEY,
    zeit        TEXT NOT NULL,
    adresse     TEXT,
    name        TEXT,
    erfolgreich INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_versuche_zeit ON anmeldeversuche(zeit);
CREATE TABLE IF NOT EXISTS server (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    anbieter         TEXT NOT NULL DEFAULT 'ionos',
    salz             TEXT NOT NULL,
    adresse          TEXT,
    hostname         TEXT,
    notiz            TEXT,
    erstellt         TEXT NOT NULL,
    zuletzt_gesehen  TEXT,
    bericht          TEXT,
    bericht_zeit     TEXT,
    netz_rx_rate     REAL,
    netz_tx_rate     REAL,
    stumm_bis        TEXT,
    zert_ablauf      TEXT,
    zert_fehler      TEXT,
    zert_geprueft    TEXT,
    extern_ok        INTEGER,
    extern_geprueft  TEXT,
    aktiv            INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS messwerte (
    server_id        INTEGER NOT NULL,
    minute           TEXT NOT NULL,          -- UTC, "YYYY-MM-DDTHH:MM"
    cpu              REAL,                   -- Prozent
    ram              REAL,                   -- Prozent
    platte           REAL,                   -- Prozent
    rx               REAL,                   -- Bytes/s
    tx               REAL,                   -- Bytes/s
    last             REAL,
    PRIMARY KEY (server_id, minute)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS messwerte_stunde (
    server_id        INTEGER NOT NULL,
    stunde           TEXT NOT NULL,          -- UTC, "YYYY-MM-DDTHH"
    anzahl           INTEGER NOT NULL DEFAULT 0,
    cpu_summe        REAL NOT NULL DEFAULT 0,
    cpu_max          REAL,
    ram_summe        REAL NOT NULL DEFAULT 0,
    ram_max          REAL,
    platte_max       REAL,
    rx_summe         REAL NOT NULL DEFAULT 0,
    tx_summe         REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (server_id, stunde)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS zugriffe (
    server_id        INTEGER NOT NULL,
    stunde           TEXT NOT NULL,
    seitenaufrufe    INTEGER NOT NULL DEFAULT 0,
    app_zugriffe     INTEGER NOT NULL DEFAULT 0,
    scanner          INTEGER NOT NULL DEFAULT 0,
    anmeldungen      INTEGER NOT NULL DEFAULT 0,
    fehlanmeldungen  INTEGER NOT NULL DEFAULT 0,
    app_verbindungen INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (server_id, stunde)
);
CREATE TABLE IF NOT EXISTS auftraege (
    id               INTEGER PRIMARY KEY,
    server_id        INTEGER NOT NULL,
    aktion           TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'wartet',
    benutzer         TEXT,
    erstellt         TEXT NOT NULL,
    gueltig_bis      TEXT NOT NULL,
    gestartet        TEXT,
    beendet          TEXT,
    meldung          TEXT,
    geheim           TEXT,
    geheim_angezeigt TEXT
);
CREATE INDEX IF NOT EXISTS ix_auftraege_server ON auftraege(server_id, status);
CREATE TABLE IF NOT EXISTS protokoll (
    id        INTEGER PRIMARY KEY,
    zeit      TEXT NOT NULL,
    benutzer  TEXT,
    server_id INTEGER,
    aktion    TEXT NOT NULL,
    details   TEXT,
    ergebnis  TEXT
);
CREATE TABLE IF NOT EXISTS warnungen (
    id          INTEGER PRIMARY KEY,
    server_id   INTEGER,
    typ         TEXT NOT NULL,
    schluessel  TEXT,
    text        TEXT NOT NULL,
    seit        TEXT NOT NULL,
    behoben     TEXT,
    letzte_mail TEXT
);
CREATE INDEX IF NOT EXISTS ix_warnungen_offen ON warnungen(server_id, typ, behoben);
CREATE TABLE IF NOT EXISTS einmalcodes (
    id          INTEGER PRIMARY KEY,
    code_hash   TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    benutzer    TEXT,
    erstellt    TEXT NOT NULL,
    gueltig_bis TEXT NOT NULL,
    benutzt     TEXT,
    server_id   INTEGER
);
CREATE TABLE IF NOT EXISTS nonces (
    nonce TEXT PRIMARY KEY,
    zeit  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS einstellungen (
    schluessel TEXT PRIMARY KEY,
    wert       TEXT
);
"""


def jetzt():
    return datetime.now(timezone.utc)


def jetzt_iso():
    return jetzt().isoformat(timespec="seconds")


def zeit(text):
    """ISO-Text → datetime (UTC) oder None."""
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def verbinden(pfad):
    con = sqlite3.connect(pfad, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    return con


def initialisieren(pfad):
    con = verbinden(pfad)
    try:
        con.executescript(SCHEMA)
    finally:
        con.close()


def get_db():
    if "db" not in g:
        g.db = verbinden(current_app.config["DB_PFAD"])
    return g.db


def schliessen(_fehler=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


class Transaktion:
    """with Transaktion(con): … – schreibt alles oder nichts (BEGIN IMMEDIATE gegen Schreibkonflikte)."""

    def __init__(self, con):
        self.con = con

    def __enter__(self):
        self.con.execute("BEGIN IMMEDIATE")
        return self.con

    def __exit__(self, typ, wert, tb):
        self.con.execute("COMMIT" if typ is None else "ROLLBACK")
        return False


def protokollieren(con, benutzer, aktion, server_id=None, details=None, ergebnis=None):
    if details is not None and not isinstance(details, str):
        details = json.dumps(details, ensure_ascii=False)
    con.execute("INSERT INTO protokoll (zeit, benutzer, server_id, aktion, details, ergebnis) VALUES (?,?,?,?,?,?)",
                (jetzt_iso(), benutzer, server_id, aktion, details, ergebnis))


# ---------------------------------------------------------------------------------------------- Einstellungen
def einstellung(con, schluessel, standard=None):
    r = con.execute("SELECT wert FROM einstellungen WHERE schluessel=?", (schluessel,)).fetchone()
    return r["wert"] if r and r["wert"] is not None else standard


def einstellung_setzen(con, schluessel, wert):
    con.execute("INSERT INTO einstellungen (schluessel, wert) VALUES (?,?) "
                "ON CONFLICT(schluessel) DO UPDATE SET wert=excluded.wert", (schluessel, wert))
