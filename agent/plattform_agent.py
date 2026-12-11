#!/usr/bin/env python3
"""Plattform-Agent für einen Buchhaltungs-Kundenserver.

Läuft als systemd-Dienst „plattform-agent“ auf dem Kundenserver und meldet sich AUSGEHEND bei der
Verwaltungsplattform (HTTPS). Es gibt keinen offenen Port und keinen Zugang der Plattform zum Server.

* Alle 15 Sekunden: nachfragen, ob Aufträge vorliegen (z. B. „Container neu starten“).
* Jede Minute: Bericht mit Messwerten, Buchhaltungs-Status und Zugriffszählern.
* Aufträge werden nur ausgeführt, wenn sie (1) korrekt für DIESEN Server signiert sind, (2) noch gültig sind,
  (3) noch nie ausgeführt wurden und (4) in der fest eingebauten Liste ERLAUBTE_AKTIONEN stehen.

Übertragen werden nur Messwerte, Versionsnummern, Datumsangaben und Zählerstände – keine Kundendaten, keine
Benutzernamen, keine IP-Adressen.

Nur Python-Standardbibliothek (auf Ubuntu vorhanden). Konfiguration: /etc/plattform-agent/agent.conf (JSON).
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

AGENT_VERSION = "1.0.1"
KONFIG_DATEI = os.environ.get("PLATTFORM_AGENT_KONFIG", "/etc/plattform-agent/agent.conf")

# Feste Liste der erlaubten Aktionen. Die Plattform kann NUR diese auslösen – keine beliebigen Befehle.
ERLAUBTE_AKTIONEN = (
    "buchhaltung_update",
    "container_neustart",
    "sicherung_erstellen",
    "passwort_zuruecksetzen",
    "systemupdates",
    "server_neustart",
)

STANDARD_PFADE = {
    "buchhaltung": "/opt/buchhaltung",
    "sicherungen_update": "/opt/buchhaltung-sicherungen",
    "caddy_log": "/var/log/caddy/zugriffe.log",
    "caddyfile": "/etc/caddy/Caddyfile",
    "zustand": "/var/lib/plattform-agent/zustand.json",
    "neustart_noetig": "/var/run/reboot-required",
    "proc": "/proc",
    "wurzel": "/",
}
BUCHHALTUNG_URL = "http://127.0.0.1:5000/version"
ZUGRIFFE_TAGE = 7          # so weit zurück werden Zugriffe beim ersten Start nachgezählt
APT_PRUEFEN_ALLE_S = 6 * 3600


def log(*teile):
    print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), *teile, flush=True)


def utc_jetzt():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds") if dt else None


def aus_zeitstempel(ts):
    return iso(datetime.fromtimestamp(ts, timezone.utc)) if ts else None


# =============================================================================================== Signaturen
def sha256_hex(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def anfrage_signieren(geheimnis: str, methode: str, pfad: str, zeit: str, nonce: str, koerper: bytes) -> str:
    text = f"{methode}\n{pfad}\n{zeit}\n{nonce}\n{sha256_hex(koerper)}"
    return hmac.new(geheimnis.encode(), text.encode(), hashlib.sha256).hexdigest()


def antwort_signatur(geheimnis: str, nonce: str, koerper: bytes) -> str:
    text = f"antwort\n{nonce}\n{sha256_hex(koerper)}"
    return hmac.new(geheimnis.encode(), text.encode(), hashlib.sha256).hexdigest()


def auftrag_kanonisch(auftrag: dict) -> bytes:
    teile = {k: auftrag[k] for k in ("id", "server_id", "aktion", "erstellt", "gueltig_bis")}
    return json.dumps(teile, sort_keys=True, separators=(",", ":")).encode()


def auftrag_signatur(geheimnis: str, auftrag: dict) -> str:
    return hmac.new(geheimnis.encode(), b"auftrag\n" + auftrag_kanonisch(auftrag), hashlib.sha256).hexdigest()


def auftrag_pruefen(geheimnis: str, server_id: int, auftrag: dict, erledigt: list, jetzt=None):
    """Gibt (True, "") zurück, wenn der Auftrag ausgeführt werden darf, sonst (False, Grund)."""
    jetzt = jetzt or utc_jetzt()
    try:
        if not hmac.compare_digest(auftrag_signatur(geheimnis, auftrag), str(auftrag.get("sig", ""))):
            return False, "Signatur ungültig"
        if int(auftrag["server_id"]) != int(server_id):
            return False, "Auftrag ist für einen anderen Server"
        if auftrag["aktion"] not in ERLAUBTE_AKTIONEN:
            return False, f"Aktion „{auftrag['aktion']}“ ist nicht erlaubt"
        if datetime.fromisoformat(auftrag["gueltig_bis"]) < jetzt:
            return False, "Auftrag ist abgelaufen"
        if auftrag["id"] in erledigt:
            return False, "Auftrag wurde schon ausgeführt"
    except (KeyError, ValueError, TypeError) as e:
        return False, f"Auftrag unvollständig ({e})"
    return True, ""


# =============================================================================================== Zustand
class Zustand:
    """Kleiner, dauerhaft gespeicherter Zustand (Leseposition im Zugriffsprotokoll, erledigte Aufträge …)."""

    def __init__(self, pfad):
        self.pfad = Path(pfad)
        self.daten = {}
        try:
            self.daten = json.loads(self.pfad.read_text())
        except (OSError, ValueError):
            self.daten = {}
        self.daten.setdefault("erledigt", [])
        self.daten.setdefault("stunden", {})      # Zugriffszähler je Stunde (UTC), Gesamtstände
        self.daten.setdefault("geaendert", [])    # Stunden, deren Stand die Plattform noch nicht bestätigt hat
        self.daten.setdefault("bericht_nr", 0)
        self.sperre = threading.Lock()

    def speichern(self):
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.pfad.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.daten))
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.pfad)

    def erledigt_merken(self, auftrag_id):
        with self.sperre:
            self.daten["erledigt"] = (self.daten["erledigt"] + [auftrag_id])[-500:]
            self.speichern()


# =============================================================================================== Messwerte
def cpu_zeiten(proc):
    zeile = Path(proc, "stat").read_text().splitlines()[0].split()
    werte = [int(x) for x in zeile[1:]]
    leerlauf = werte[3] + (werte[4] if len(werte) > 4 else 0)
    return sum(werte), leerlauf


def cpu_prozent(proc, vorher, jetzt):
    gesamt = jetzt[0] - vorher[0]
    if gesamt <= 0:
        return None
    return round(100.0 * (1 - (jetzt[1] - vorher[1]) / gesamt), 1)


def arbeitsspeicher(proc):
    werte = {}
    for zeile in Path(proc, "meminfo").read_text().splitlines():
        name, _, rest = zeile.partition(":")
        werte[name] = int(rest.split()[0]) * 1024
    gesamt = werte.get("MemTotal", 0)
    frei = werte.get("MemAvailable", werte.get("MemFree", 0))
    return gesamt, gesamt - frei


def netzwerk_zaehler(proc):
    rx = tx = 0
    for zeile in Path(proc, "net/dev").read_text().splitlines()[2:]:
        name, _, rest = zeile.partition(":")
        name = name.strip()
        if name == "lo" or name.startswith(("docker", "br-", "veth")):
            continue
        felder = rest.split()
        rx += int(felder[0])
        tx += int(felder[8])
    return rx, tx


def festplatte(wurzel):
    st = os.statvfs(wurzel)
    gesamt = st.f_blocks * st.f_frsize
    frei = st.f_bavail * st.f_frsize
    return gesamt, gesamt - frei


def laufzeit(proc):
    try:
        return int(float(Path(proc, "uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        return None


def betriebssystem():
    try:
        for zeile in Path("/etc/os-release").read_text().splitlines():
            if zeile.startswith("PRETTY_NAME="):
                return zeile.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return sys.platform


# =============================================================================================== Buchhaltung
def befehl(args, timeout=60, env=None):
    """Führt einen Befehl aus (ohne Shell). Gibt (Rückgabewert, Ausgabe) zurück."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, **(env or {})})
        return r.returncode, (r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return 127, f"Befehl nicht gefunden: {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"Zeitüberschreitung nach {timeout} s"


def buchhaltung_version_abfragen(url=BUCHHALTUNG_URL):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            daten = json.loads(r.read().decode())
        return True, daten.get("version"), daten.get("gestartet")
    except (OSError, ValueError):
        return False, None, None


def neueste_datei(ordner, muster):
    try:
        dateien = [p for p in Path(ordner).glob(muster) if p.is_file()]
    except OSError:
        return None, 0
    if not dateien:
        return None, 0
    neueste = max(dateien, key=lambda p: p.stat().st_mtime)
    return neueste, len(dateien)


def update_dienst_status():
    """Letzter Lauf von buchhaltung-update.service (nächtlich per Timer oder per Aktion)."""
    code, aus = befehl(["systemctl", "show", "buchhaltung-update.service", "--timestamp=unix",
                        "-p", "Result", "-p", "ExecMainExitTimestamp", "-p", "ExecMainStatus"], timeout=10)
    if code != 0:
        return None
    werte = dict(z.split("=", 1) for z in aus.splitlines() if "=" in z)
    ts = werte.get("ExecMainExitTimestamp", "").lstrip("@")
    if not ts or not ts.isdigit() or ts == "0":
        return None
    ergebnis = "erfolgreich" if werte.get("Result") == "success" and werte.get("ExecMainStatus", "0") == "0" \
        else "fehlgeschlagen"
    meldung = ""
    if ergebnis == "fehlgeschlagen":
        _, meldung = befehl(["journalctl", "-u", "buchhaltung-update.service", "-n", "8", "-o", "cat",
                             "--no-pager"], timeout=10)
    return {"zeit": aus_zeitstempel(int(ts)), "ergebnis": ergebnis, "meldung": meldung[-600:]}


def container_status():
    code, aus = befehl(["docker", "inspect", "buchhaltung", "--format",
                        "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}"], timeout=15)
    if code != 0:
        return "fehlt", None
    teile = aus.split()
    return (teile[0] if teile else "unbekannt"), (teile[1] if len(teile) > 1 else None)


def buchhaltung_status(pfade):
    ziel = Path(pfade["buchhaltung"])
    erreichbar, version, gestartet = buchhaltung_version_abfragen()
    installiert = None
    letztes_update = None
    vf = ziel / ".installierte_version"
    if vf.is_file():
        installiert = vf.read_text().strip()
        letztes_update = aus_zeitstempel(vf.stat().st_mtime)
    sicherung, anzahl = neueste_datei(ziel / "daten" / "backups", "backup_*.zip")
    vor_update, _ = neueste_datei(pfade["sicherungen_update"], "vor_update_*.tar.gz")
    container, gesundheit = container_status()
    return {
        "installiert": installiert,
        "laeuft": version,
        "gestartet": gestartet,
        "erreichbar": erreichbar,
        "container": container,
        "gesundheit": gesundheit,
        "letztes_update": letztes_update,
        "update_dienst": update_dienst_status(),
        "letzte_sicherung": aus_zeitstempel(sicherung.stat().st_mtime) if sicherung else None,
        "sicherung_groesse": sicherung.stat().st_size if sicherung else None,
        "anzahl_sicherungen": anzahl,
        "letzte_update_sicherung": aus_zeitstempel(vor_update.stat().st_mtime) if vor_update else None,
    }


def adresse_aus_caddyfile(pfad):
    """Erste Website-Adresse aus dem Caddyfile (z. B. buchhaltung.kunde.de)."""
    try:
        for zeile in Path(pfad).read_text().splitlines():
            zeile = zeile.strip()
            if zeile.endswith("{") and not zeile.startswith(("{", "#")) and " " not in zeile[:-1].strip():
                name = zeile[:-1].strip()
                if name and not name.startswith((":", "(")):
                    return name.removeprefix("https://").removeprefix("http://")
    except OSError:
        pass
    return None


# =============================================================================================== Systemupdates
def apt_status():
    """Anzahl ausstehender Paket-Updates (davon Sicherheitsupdates)."""
    apt_check = "/usr/lib/update-notifier/apt-check"
    if os.path.exists(apt_check):
        code, aus = befehl([apt_check], timeout=120)
        treffer = re.search(r"(\d+);(\d+)", aus)
        if treffer:
            return int(treffer.group(1)), int(treffer.group(2))
    code, aus = befehl(["apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade"], timeout=180)
    if code != 0:
        return None, None
    zeilen = [z for z in aus.splitlines() if z.startswith("Inst ")]
    return len(zeilen), sum(1 for z in zeilen if "-security" in z)


# =============================================================================================== Zugriffe
SCANNER_PFADE = re.compile(
    r"(\.php|\.asp|\.env|\.git|wp-|wordpress|/cgi-bin|phpmyadmin|/boaform|/actuator|/vendor/|/\.well-known/security"
    r"|/admin|/manager/html|/HNAP1|/owa/|/autodiscover|\.sql|\.bak|/config\.|/setup\.cgi|/shell|/solr|/console)",
    re.IGNORECASE)
BOT_KENNUNGEN = re.compile(
    r"(bot|crawl|spider|scan|curl|wget|python|go-http|zgrab|masscan|nmap|nikto|libwww|httpclient|okhttp|java/"
    r"|censys|expanse|headless|fasthttp|axios|node-fetch)", re.IGNORECASE)
NEBENAUFRUFE = ("/static/", "/einstellungen/logo.png", "/einstellungen/suche.json", "/favicon", "/version")


def zugriff_einordnen(eintrag):
    """Ordnet einen Eintrag des Caddy-Zugriffsprotokolls ein: 'app', 'echt', 'bot' oder None (nicht zählen)."""
    anfrage = eintrag.get("request", {}) or {}
    uri = anfrage.get("uri", "") or ""
    status = int(eintrag.get("status") or 0)
    ua = ((anfrage.get("headers", {}) or {}).get("User-Agent") or [""])[0]
    if ua.startswith("Buchhaltung-App"):
        return "app" if status < 400 else "bot"
    if SCANNER_PFADE.search(uri) or not ua or BOT_KENNUNGEN.search(ua):
        return "bot"
    if status in (400, 404, 405, 444) or status >= 500 and status != 502:
        return "bot"
    if status == 304 or uri.startswith(NEBENAUFRUFE):
        return None
    return "echt"


def stunde_utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H")


def _zaehlen(zustand, stunde, feld, anzahl=1):
    """Zählt in den Gesamtstand der Stunde. Die Plattform ersetzt je Stunde den ganzen Stand – doppelt gesendete
    Berichte zählen also nie doppelt."""
    eintrag = zustand.setdefault("stunden", {}).setdefault(stunde, {})
    eintrag[feld] = eintrag.get(feld, 0) + anzahl
    geaendert = zustand.setdefault("geaendert", [])
    if stunde not in geaendert:
        geaendert.append(stunde)


def alte_stunden_entfernen(zustand, jetzt_ts=None):
    grenze = stunde_utc((jetzt_ts or time.time()) - (ZUGRIFFE_TAGE + 1) * 86400)
    zustand["stunden"] = {h: w for h, w in zustand.get("stunden", {}).items() if h >= grenze}
    zustand["geaendert"] = [h for h in zustand.get("geaendert", []) if h in zustand["stunden"]]


def caddy_log_lesen(pfad, zustand, jetzt_ts=None):
    """Liest neue Zeilen des Zugriffsprotokolls ab der letzten Position und zählt je Stunde."""
    jetzt_ts = jetzt_ts or time.time()
    pfad = Path(pfad)
    try:
        st = pfad.stat()
    except OSError:
        return
    pos = zustand.get("log_pos", 0)
    if zustand.get("log_inode") != st.st_ino or st.st_size < pos:
        pos = 0                                       # Datei wurde rotiert oder ist neu
    grenze = jetzt_ts - ZUGRIFFE_TAGE * 86400
    with pfad.open("rb") as f:
        f.seek(pos)
        for zeile in f:
            if not zeile.endswith(b"\n"):
                break                                 # unvollständige Zeile: beim nächsten Mal
            pos += len(zeile)
            try:
                eintrag = json.loads(zeile)
            except ValueError:
                continue
            ts = float(eintrag.get("ts") or 0)
            if ts < grenze:
                continue
            art = zugriff_einordnen(eintrag)
            if art:
                _zaehlen(zustand, stunde_utc(ts), {"app": "app_zugriffe", "echt": "seitenaufrufe",
                                                      "bot": "scanner"}[art])
    zustand["log_pos"] = pos
    zustand["log_inode"] = st.st_ino


PROTOKOLL_AKTIONEN = {"anmeldung": "anmeldungen", "anmeldung_fehlgeschlagen": "fehlanmeldungen",
                      "app_verbindung": "app_verbindungen"}


def berlin_nach_utc_stunde(zeitpunkt):
    """Protokoll-Zeitpunkte der Buchhaltung sind deutsche Zeit ohne Zeitzone."""
    try:
        from zoneinfo import ZoneInfo
        dt = datetime.fromisoformat(zeitpunkt[:19])
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo("Europe/Berlin"))
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
    except Exception:  # noqa: BLE001 – lieber grob zählen als gar nicht
        return zeitpunkt[:13].replace(" ", "T")


def protokoll_lesen(db_pfad, zustand):
    """Zählt Anmeldungen, Fehlanmeldungen und App-Verbindungen aus dem Protokoll der Buchhaltung (nur lesend,
    nur Spalten id, zeitpunkt, aktion – keine Benutzernamen oder Adressen)."""
    if not Path(db_pfad).is_file():
        return
    try:
        con = sqlite3.connect(f"file:{db_pfad}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return
    try:
        letzte = zustand.get("protokoll_id")
        if letzte is None:
            grenze = (datetime.now() - timedelta(days=ZUGRIFFE_TAGE)).isoformat(timespec="seconds")
            zeilen = con.execute("SELECT id, zeitpunkt, aktion FROM protokoll WHERE zeitpunkt >= ? "
                                 "AND aktion IN (?,?,?) ORDER BY id", (grenze, *PROTOKOLL_AKTIONEN)).fetchall()
            hoechste = con.execute("SELECT COALESCE(MAX(id), 0) FROM protokoll").fetchone()[0]
        else:
            zeilen = con.execute("SELECT id, zeitpunkt, aktion FROM protokoll WHERE id > ? AND aktion IN (?,?,?) "
                                 "ORDER BY id", (letzte, *PROTOKOLL_AKTIONEN)).fetchall()
            hoechste = con.execute("SELECT COALESCE(MAX(id), 0) FROM protokoll").fetchone()[0]
        for _id, zeitpunkt, aktion in zeilen:
            _zaehlen(zustand, berlin_nach_utc_stunde(zeitpunkt), PROTOKOLL_AKTIONEN[aktion])
        zustand["protokoll_id"] = max(hoechste, letzte or 0)
    except sqlite3.Error as e:
        log("Protokoll der Buchhaltung nicht lesbar:", e)
    finally:
        con.close()


# =============================================================================================== Aktionen
def _compose(pfade, *args):
    return ["docker", "compose", "-f", str(Path(pfade["buchhaltung"]) / "docker-compose.yml"), *args]


def warten_auf_buchhaltung(sekunden=180):
    ende = time.time() + sekunden
    while time.time() < ende:
        ok, version, _ = buchhaltung_version_abfragen()
        if ok:
            return True, version
        time.sleep(3)
    return False, None


SICHERUNG_PYTHON = (
    "import os\n"
    "from rsb import backup, db as dbm\n"
    "daten = os.environ.get('RSB_DATEN', '/daten')\n"
    "pfad = os.path.join(daten, 'buchhaltung.db')\n"
    "con = dbm.verbinden(pfad)\n"
    "try:\n"
    "    einst = dbm.einstellungen(con)\n"
    "    ziel, extern = backup.backup_erstellen(daten, pfad, einst)\n"
    "    with dbm.Transaktion(con):\n"
    "        dbm.einstellungen_speichern({'letztes_backup': dbm.jetzt()}, con)\n"
    "        dbm.protokollieren('backup_manuell', 'system', None, {'datei': ziel.name, 'quelle': 'Verwaltung'},"
    " con=con)\n"
    "finally:\n"
    "    con.close()\n"
    "print('Sicherung erstellt:', ziel.name, os.path.getsize(ziel), 'Bytes')\n"
)


APT_SKRIPT = (
    "(set -e; apt-get -o DPkg::Lock::Timeout=600 update -q; "
    "apt-get -o DPkg::Lock::Timeout=600 -yq -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "
    "upgrade)"
)


def _einheit(auftrag_id):
    return f"plattform-systemupdates-{auftrag_id or 0}"


def systemupdates(pfade, auftrag_id=None):
    """apt update + upgrade in einer EIGENEN systemd-Einheit: Startet Ubuntu währenddessen Dienste neu (needrestart),
    auch den Agenten selbst, läuft apt ungestört weiter. Ausgabe und Ergebnis landen in Dateien, die der Agent
    (auch nach einem eigenen Neustart) auswertet."""
    ordner = Path(pfade["zustand"]).parent
    ordner.mkdir(parents=True, exist_ok=True)
    log_datei, rc_datei = ordner / f"systemupdates-{auftrag_id or 0}.log", ordner / f"systemupdates-{auftrag_id or 0}.rc"
    if not rc_datei.exists() and not _einheit_aktiv(_einheit(auftrag_id)):
        log_datei.unlink(missing_ok=True)
        code, aus = befehl(["systemd-run", f"--unit={_einheit(auftrag_id)}", "--collect", "--quiet",
                            "--setenv=DEBIAN_FRONTEND=noninteractive", "-p", f"StandardOutput=file:{log_datei}",
                            "-p", f"StandardError=file:{log_datei}", "/bin/sh", "-c",
                            f"{APT_SKRIPT}; echo $? > {rc_datei}"], timeout=60)
        if code != 0:
            return False, f"Systemupdates konnten nicht gestartet werden: {aus[-1000:]}", None
    return systemupdates_abwarten(pfade, auftrag_id)


def _einheit_aktiv(name):
    code, aus = befehl(["systemctl", "is-active", name], timeout=10)
    return aus.strip() in ("active", "activating")


def systemupdates_abwarten(pfade, auftrag_id, max_sekunden=3600):
    ordner = Path(pfade["zustand"]).parent
    log_datei, rc_datei = ordner / f"systemupdates-{auftrag_id or 0}.log", ordner / f"systemupdates-{auftrag_id or 0}.rc"
    ende = time.time() + max_sekunden
    while time.time() < ende and not rc_datei.exists() and _einheit_aktiv(_einheit(auftrag_id)):
        time.sleep(5)
    if not rc_datei.exists() and not _einheit_aktiv(_einheit(auftrag_id)):
        time.sleep(2)
    try:
        ausgabe = log_datei.read_text(errors="replace")
    except OSError:
        ausgabe = ""
    try:
        code = int(rc_datei.read_text().strip())
    except (OSError, ValueError):
        return False, ("Systemupdates laufen noch oder wurden unterbrochen.\n" + ausgabe[-2000:]).strip(), None
    for datei in (log_datei, rc_datei):
        datei.unlink(missing_ok=True)
    neustart = Path(pfade["neustart_noetig"]).exists()
    meldung = ausgabe[-2500:] + ("\n\nHinweis: Ein Neustart des Servers ist nötig." if neustart else "")
    return code == 0, meldung.strip() or "Keine Ausgabe.", None


def aktion_ausfuehren(aktion, pfade, auftrag_id=None):
    """Führt eine der erlaubten Aktionen aus. Rückgabe: (erfolgreich, Meldung, geheimes Ergebnis oder None)."""
    if aktion not in ERLAUBTE_AKTIONEN:
        return False, "Aktion nicht erlaubt", None

    if aktion == "buchhaltung_update":
        start = f"@{int(time.time()) - 1}"
        code, aus = befehl(["systemctl", "start", "buchhaltung-update.service"], timeout=1800)
        _, protokoll = befehl(["journalctl", "-u", "buchhaltung-update.service", "--since", start,
                               "-o", "cat", "--no-pager"], timeout=30)
        meldung = (protokoll or aus or "").strip()
        return code == 0, meldung[-3000:] or ("Update fertig." if code == 0 else "Update fehlgeschlagen."), None

    if aktion == "container_neustart":
        code, aus = befehl(_compose(pfade, "restart"), timeout=300)
        if code != 0:
            return False, aus[-2000:], None
        ok, version = warten_auf_buchhaltung()
        return ok, (f"Neu gestartet, Version {version} antwortet." if ok
                    else "Neu gestartet, antwortet aber nicht innerhalb von 3 Minuten."), None

    if aktion == "sicherung_erstellen":
        code, aus = befehl(_compose(pfade, "exec", "-T", "rsb", "python", "-c", SICHERUNG_PYTHON), timeout=1800)
        return code == 0, aus[-2000:], None

    if aktion == "passwort_zuruecksetzen":
        code, aus = befehl(["/usr/local/bin/buchhaltung-passwort"], timeout=120)
        passwort = None
        for zeile in aus.splitlines():
            if zeile.startswith("    ") and zeile.strip() and " " not in zeile.strip():
                passwort = zeile.strip()
                break
        if code != 0 or not passwort:
            # Ausgabe nicht weitergeben – sie könnte das Passwort enthalten
            return False, f"Passwort konnte nicht zurückgesetzt werden (Rückgabewert {code}).", None
        return True, "Neues Inhaber-Passwort gesetzt (Benutzername bei der Anmeldung leer lassen).", passwort

    if aktion == "systemupdates":
        return systemupdates(pfade, auftrag_id)

    if aktion == "server_neustart":
        code, aus = befehl(["shutdown", "-r", "+1", "Neustart über die Verwaltungsplattform"], timeout=30)
        return code == 0, ("Neustart in 1 Minute eingeleitet." if code == 0 else aus[-1000:]), None

    return False, "Unbekannte Aktion", None


# =============================================================================================== Verbindung
class Plattform:
    def __init__(self, url, server_id, geheimnis, ca_datei=None):
        self.url = url.rstrip("/")
        self.server_id = int(server_id)
        self.geheimnis = geheimnis
        self.kontext = ssl.create_default_context(cafile=ca_datei) if ca_datei else ssl.create_default_context()

    def anfrage(self, pfad, daten=None):
        koerper = json.dumps(daten or {}, separators=(",", ":")).encode()
        zeit = str(int(time.time()))
        nonce = secrets.token_hex(16)
        kopf = {
            "Content-Type": "application/json",
            "User-Agent": f"plattform-agent/{AGENT_VERSION}",
            "X-Server-Id": str(self.server_id),
            "X-Zeit": zeit,
            "X-Nonce": nonce,
            "X-Signatur": anfrage_signieren(self.geheimnis, "POST", pfad, zeit, nonce, koerper),
        }
        req = urllib.request.Request(self.url + pfad, data=koerper, headers=kopf, method="POST")
        with urllib.request.urlopen(req, timeout=30, context=self.kontext) as r:
            antwort = r.read()
            sig = r.headers.get("X-Signatur", "")
        if not hmac.compare_digest(antwort_signatur(self.geheimnis, nonce, antwort), sig):
            raise ValueError("Antwort der Plattform ist nicht korrekt signiert – verworfen.")
        return json.loads(antwort.decode())


class Agent:
    def __init__(self, konfig):
        self.konfig = konfig
        self.pfade = {**STANDARD_PFADE, **konfig.get("pfade", {})}
        self.plattform = Plattform(konfig["plattform_url"], konfig["server_id"], konfig["geheimnis"],
                                   konfig.get("ca_datei"))
        self.zustand = Zustand(self.pfade["zustand"])
        try:
            self.cpu_vorher = cpu_zeiten(self.pfade["proc"])
        except (OSError, ValueError, IndexError):
            self.cpu_vorher = None
        self.apt_zeit = 0
        self.apt = (None, None)
        self.apt_geprueft = None
        self.laufende_aktion = None
        self.sperre = threading.Lock()

    # ---------------------------------------------------------------------------------------- Bericht
    def bericht(self, mit_zugriffen=True):
        proc, wurzel = self.pfade["proc"], self.pfade["wurzel"]
        cpu_jetzt = cpu_zeiten(proc)
        cpu = cpu_prozent(proc, self.cpu_vorher, cpu_jetzt) if self.cpu_vorher else None
        self.cpu_vorher = cpu_jetzt
        ram_gesamt, ram_belegt = arbeitsspeicher(proc)
        platte_gesamt, platte_belegt = festplatte(wurzel)
        rx, tx = netzwerk_zaehler(proc)
        if time.time() - self.apt_zeit > APT_PRUEFEN_ALLE_S:
            self.apt = apt_status()
            self.apt_zeit = time.time()
            self.apt_geprueft = iso(utc_jetzt())
        zugriffe, nr = {}, 0
        with self.zustand.sperre:
            z = self.zustand.daten
            if mit_zugriffen:
                caddy_log_lesen(self.pfade["caddy_log"], z)
                protokoll_lesen(str(Path(self.pfade["buchhaltung"]) / "daten" / "buchhaltung.db"), z)
                alte_stunden_entfernen(z)
                z["bericht_nr"] += 1
                self.zustand.speichern()
                nr = z["bericht_nr"]
                zugriffe = {h: dict(z["stunden"][h]) for h in z["geaendert"]}
        return {
            "bericht_nr": nr,
            "agent_version": AGENT_VERSION,
            "hostname": socket.gethostname(),
            "adresse": adresse_aus_caddyfile(self.pfade["caddyfile"]),
            "betriebssystem": betriebssystem(),
            "kernel": os.uname().release,
            "laufzeit_s": laufzeit(proc),
            "cpu_prozent": cpu,
            "cpu_kerne": os.cpu_count(),
            "last": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
            "ram_gesamt": ram_gesamt,
            "ram_belegt": ram_belegt,
            "platte_gesamt": platte_gesamt,
            "platte_belegt": platte_belegt,
            "netz_rx": rx,
            "netz_tx": tx,
            "buchhaltung": buchhaltung_status(self.pfade),
            "system": {
                "updates_ausstehend": self.apt[0],
                "sicherheitsupdates": self.apt[1],
                "neustart_noetig": Path(self.pfade["neustart_noetig"]).exists(),
                "updates_geprueft": self.apt_geprueft,
            },
            "zugriffe": zugriffe,
            "laufende_aktion": self.laufende_aktion,
        }

    def bericht_senden(self, mit_zugriffen=True):
        daten = self.bericht(mit_zugriffen)
        antwort = self.plattform.anfrage("/agent/api/bericht", daten)
        if not mit_zugriffen:
            return antwort
        # Bestätigte Stunden abhaken (nur wenn sich ihr Stand seitdem nicht weiter verändert hat)
        with self.zustand.sperre:
            z = self.zustand.daten
            z["geaendert"] = [h for h in z["geaendert"] if z["stunden"].get(h) != daten["zugriffe"].get(h)]
            self.zustand.speichern()
        return antwort

    # ---------------------------------------------------------------------------------------- Aufträge
    def auftraege_abholen(self):
        antwort = self.plattform.anfrage("/agent/api/auftraege", {"laufend": self.laufende_aktion})
        for auftrag in antwort.get("auftraege", []):
            self.auftrag_annehmen(auftrag)

    def auftrag_annehmen(self, auftrag):
        ok, grund = auftrag_pruefen(self.konfig["geheimnis"], self.plattform.server_id, auftrag,
                                    self.zustand.daten["erledigt"])
        if not ok:
            log("Auftrag abgelehnt:", auftrag.get("id"), grund)
            if auftrag.get("id") is not None and grund != "Auftrag wurde schon ausgeführt":
                self.ergebnis_melden(auftrag, False, f"Vom Agenten abgelehnt: {grund}", None)
            return
        with self.sperre:
            if self.laufende_aktion:
                return              # eine Aktion nach der anderen; der Auftrag kommt beim nächsten Abholen wieder
            self.laufende_aktion = auftrag["id"]
        self.zustand.erledigt_merken(auftrag["id"])
        with self.zustand.sperre:
            self.zustand.daten["laufend"] = {"id": auftrag["id"], "aktion": auftrag["aktion"]}
            self.zustand.speichern()
        try:
            self.plattform.anfrage("/agent/api/auftrag_start", {"id": auftrag["id"]})
        except Exception as e:  # noqa: BLE001
            log("Start nicht gemeldet:", e)
        threading.Thread(target=self._ausfuehren, args=(auftrag,), daemon=True).start()

    def _ausfuehren(self, auftrag):
        log("Führe aus:", auftrag["aktion"], "(Auftrag", auftrag["id"], ")")
        try:
            ok, meldung, geheim = aktion_ausfuehren(auftrag["aktion"], self.pfade, auftrag["id"])
        except Exception as e:  # noqa: BLE001
            ok, meldung, geheim = False, f"Interner Fehler: {e}", None
        self._abschliessen(auftrag, ok, meldung, geheim)

    def _abschliessen(self, auftrag, ok, meldung, geheim):
        self.ergebnis_melden(auftrag, ok, meldung, geheim)
        with self.zustand.sperre:
            self.zustand.daten.pop("laufend", None)
            self.zustand.speichern()
        with self.sperre:
            self.laufende_aktion = None

    def unterbrochenen_auftrag_melden(self):
        """Wurde der Agent während einer Aktion neu gestartet (z. B. durch Systemupdates), das Ergebnis nachmelden."""
        laufend = self.zustand.daten.get("laufend")
        if not laufend:
            return
        auftrag = {"id": laufend["id"], "aktion": laufend["aktion"]}
        self.laufende_aktion = auftrag["id"]
        if auftrag["aktion"] == "systemupdates":
            def nachholen():
                ok, meldung, _ = systemupdates_abwarten(self.pfade, auftrag["id"])
                self._abschliessen(auftrag, ok, "(Agent wurde währenddessen neu gestartet)\n" + meldung, None)
            threading.Thread(target=nachholen, daemon=True).start()
            return
        if auftrag["aktion"] == "server_neustart":
            self._abschliessen(auftrag, True, "Server wurde neu gestartet.", None)
            return
        self._abschliessen(auftrag, False, "Der Agent wurde während der Aktion neu gestartet – Ergebnis unbekannt. "
                                           "Bitte den Status des Servers prüfen.", None)

    def ergebnis_melden(self, auftrag, ok, meldung, geheim):
        for versuch in range(10):
            try:
                self.plattform.anfrage("/agent/api/ergebnis", {"id": auftrag.get("id"), "erfolgreich": ok,
                                                               "meldung": meldung, "geheim": geheim})
                return
            except Exception as e:  # noqa: BLE001
                log("Ergebnis nicht übertragen, neuer Versuch:", e)
                time.sleep(min(60, 5 * (versuch + 1)))

    # ---------------------------------------------------------------------------------------- Schleife
    def laufen(self):
        intervall = int(self.konfig.get("intervall", 15))
        bericht_alle = int(self.konfig.get("bericht_alle", 60))
        letzter_bericht = 0
        log(f"Plattform-Agent {AGENT_VERSION} gestartet, Server {self.plattform.server_id}, "
            f"Plattform {self.plattform.url}")
        self.unterbrochenen_auftrag_melden()
        while True:
            try:
                if time.time() - letzter_bericht >= bericht_alle:
                    self.bericht_senden()
                    letzter_bericht = time.time()
                self.auftraege_abholen()
            except urllib.error.HTTPError as e:
                log("Plattform meldet Fehler:", e.code, e.read()[:200].decode(errors="replace"))
            except Exception as e:  # noqa: BLE001 – Agent darf nie abstürzen
                log("Plattform nicht erreichbar:", e)
            time.sleep(intervall)


def konfig_laden(pfad=KONFIG_DATEI):
    return json.loads(Path(pfad).read_text())


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if argv and argv[0] == "--version":
        print(AGENT_VERSION)
        return 0
    konfig = konfig_laden()
    agent = Agent(konfig)
    if argv and argv[0] == "--beszel-holen":
        # Beszel-Einstellungen von der Plattform holen (für schon verbundene Server)
        b = agent.plattform.anfrage("/agent/api/beszel", {}).get("beszel")
        if not b:
            print("Auf der Plattform ist Beszel nicht eingerichtet (BESZEL_SCHLUESSEL/BESZEL_TOKEN).")
            return 1
        ziel = Path(KONFIG_DATEI).parent / "beszel.env"
        ziel.write_text(f"HUB_URL={b['hub_url']}\nTOKEN={b['token']}\nKEY=\"{b['schluessel']}\"\n")
        os.chmod(ziel, 0o600)
        print("Beszel-Einstellungen gespeichert.")
        return 0
    if argv and argv[0] == "--test":
        # Probelauf neben dem laufenden Dienst: Zugriffszähler und apt-Prüfung überlassen wir dem Dienst
        agent.apt_zeit = time.time()
        print(json.dumps(agent.bericht(mit_zugriffen=False), indent=2, ensure_ascii=False))
        agent.bericht_senden(mit_zugriffen=False)
        print("Verbindung zur Plattform: in Ordnung.")
        return 0
    if shutil.which("docker") is None:
        log("Hinweis: docker nicht gefunden – Buchhaltungs-Werte bleiben leer.")
    agent.laufen()
    return 0


if __name__ == "__main__":
    sys.exit(main())
