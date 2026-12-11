"""Schnittstelle für die Agenten auf den Kundenservern (nur ausgehende Verbindungen der Server hierher)."""
import hashlib
import json
import secrets
import time
from datetime import timedelta
from pathlib import Path

from flask import Blueprint, Response, abort, current_app, g, jsonify, request

from . import db, signatur, verlauf
from . import beszel as beszel_auto
from .aktionen import AKTIONEN

bp = Blueprint("agent", __name__, url_prefix="/agent")

AGENT_ORDNER = Path(__file__).resolve().parent.parent / "agent"
ZEIT_TOLERANZ_S = 300
MAX_BERICHT = 512 * 1024


def code_hash(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").replace(" ", "").upper().encode()).hexdigest()


def geheimnis_fuer(server):
    return signatur.server_geheimnis(current_app.config["HAUPTSCHLUESSEL"], server["id"], server["salz"])


def _antwort(daten, status=200):
    koerper = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode()
    r = Response(koerper, status=status, mimetype="application/json")
    if getattr(g, "agent_geheimnis", None):
        r.headers["X-Signatur"] = signatur.antwort_signatur(g.agent_geheimnis, g.agent_nonce, koerper)
    return r


def _fehler(text, status):
    return _antwort({"fehler": text}, status)


def _signierte_anfrage():
    """Prüft Signatur, Zeit und Einmalwert. Gibt (Server, Daten) zurück oder bricht mit 401 ab."""
    if request.content_length and request.content_length > MAX_BERICHT:
        abort(413)
    koerper = request.get_data(cache=True)
    try:
        server_id = int(request.headers.get("X-Server-Id", ""))
        zeit = int(request.headers.get("X-Zeit", ""))
    except ValueError:
        abort(_fehler("Anmeldedaten fehlen", 401))
    nonce = request.headers.get("X-Nonce", "")
    sig = request.headers.get("X-Signatur", "")
    if not (16 <= len(nonce) <= 64) or abs(time.time() - zeit) > ZEIT_TOLERANZ_S:
        abort(_fehler("Zeit oder Einmalwert ungültig (Uhrzeit des Servers prüfen)", 401))
    con = db.get_db()
    server = con.execute("SELECT * FROM server WHERE id=? AND aktiv=1", (server_id,)).fetchone()
    if not server:
        abort(_fehler("Unbekannter Server", 401))
    geheimnis = geheimnis_fuer(server)
    erwartet = signatur.anfrage_signieren(geheimnis, request.method, request.path, str(zeit), nonce, koerper)
    if not signatur.gleich(erwartet, sig):
        abort(_fehler("Signatur ungültig", 401))
    try:
        con.execute("INSERT INTO nonces (nonce, zeit) VALUES (?,?)", (f"{server_id}:{nonce}", db.jetzt_iso()))
    except Exception:  # noqa: BLE001 – Einmalwert schon benutzt → Wiederholung einer alten Anfrage
        abort(_fehler("Anfrage wurde bereits verarbeitet", 401))
    g.agent_geheimnis = geheimnis
    g.agent_nonce = nonce
    try:
        daten = json.loads(koerper or b"{}")
    except ValueError:
        abort(_fehler("Ungültige Daten", 400))
    if not isinstance(daten, dict):
        abort(_fehler("Ungültige Daten", 400))
    return server, daten


# ------------------------------------------------------------------------------------------------- Bericht
ZUGRIFF_FELDER = ("seitenaufrufe", "app_zugriffe", "scanner", "anmeldungen", "fehlanmeldungen", "app_verbindungen")
BERICHT_FELDER = ("agent_version", "hostname", "adresse", "betriebssystem", "kernel", "laufzeit_s", "cpu_prozent",
                  "cpu_kerne", "last", "ram_gesamt", "ram_belegt", "platte_gesamt", "platte_belegt", "netz_rx",
                  "netz_tx", "buchhaltung", "system", "laufende_aktion")


def bericht_speichern(con, server, daten, jetzt=None):
    jetzt = jetzt or db.jetzt()
    bericht = {k: daten.get(k) for k in BERICHT_FELDER}
    # Netzwerkverkehr: aus den Zählerständen zweier Berichte die Rate (Bytes/s) berechnen
    rx_rate = tx_rate = None
    alt = json.loads(server["bericht"]) if server["bericht"] else None
    alt_zeit = db.zeit(server["bericht_zeit"])
    if alt and alt_zeit and isinstance(bericht.get("netz_rx"), int) and isinstance(alt.get("netz_rx"), int):
        sekunden = (jetzt - alt_zeit).total_seconds()
        drx, dtx = bericht["netz_rx"] - alt["netz_rx"], (bericht.get("netz_tx") or 0) - (alt.get("netz_tx") or 0)
        if 5 < sekunden < 900 and drx >= 0 and dtx >= 0:
            rx_rate, tx_rate = drx / sekunden, dtx / sekunden
    adresse = (bericht.get("adresse") or "")[:253] or server["adresse"]
    with db.Transaktion(con):
        con.execute("UPDATE server SET bericht=?, bericht_zeit=?, zuletzt_gesehen=?, netz_rx_rate=?, netz_tx_rate=?, "
                    "adresse=?, hostname=? WHERE id=?",
                    (json.dumps(bericht, ensure_ascii=False), jetzt.isoformat(timespec="seconds"),
                     jetzt.isoformat(timespec="seconds"), rx_rate, tx_rate, adresse,
                     (bericht.get("hostname") or "")[:100], server["id"]))
        verlauf.speichern(con, server["id"], jetzt, bericht, rx_rate, tx_rate)
        zugriffe = daten.get("zugriffe") or {}
        if isinstance(zugriffe, dict):
            for stunde, werte in list(zugriffe.items())[:400]:
                if not isinstance(werte, dict) or len(stunde) != 13:
                    continue
                zahlen = [max(0, int(werte.get(f, 0) or 0)) for f in ZUGRIFF_FELDER]
                # Der Agent schickt je Stunde den Gesamtstand → ersetzen statt addieren (wiederholbar)
                con.execute(f"INSERT INTO zugriffe (server_id, stunde, {', '.join(ZUGRIFF_FELDER)}) "
                            f"VALUES (?,?,{','.join('?' * len(ZUGRIFF_FELDER))}) "
                            f"ON CONFLICT(server_id, stunde) DO UPDATE SET "
                            + ", ".join(f"{f}=excluded.{f}" for f in ZUGRIFF_FELDER),
                            (server["id"], stunde, *zahlen))


@bp.post("/api/bericht")
def bericht():
    server, daten = _signierte_anfrage()
    bericht_speichern(db.get_db(), server, daten)
    return _antwort({"ok": True})


# ------------------------------------------------------------------------------------------------- Aufträge
def auftrag_fuer_agent(auftrag, geheimnis):
    a = {"id": auftrag["id"], "server_id": auftrag["server_id"], "aktion": auftrag["aktion"],
         "erstellt": auftrag["erstellt"], "gueltig_bis": auftrag["gueltig_bis"]}
    a["sig"] = signatur.auftrag_signatur(geheimnis, a)
    return a


@bp.post("/api/auftraege")
def auftraege():
    server, _ = _signierte_anfrage()
    con = db.get_db()
    con.execute("UPDATE server SET zuletzt_gesehen=? WHERE id=?", (db.jetzt_iso(), server["id"]))
    offen = con.execute("SELECT * FROM auftraege WHERE server_id=? AND status='wartet' AND gueltig_bis>? "
                        "ORDER BY id LIMIT 5", (server["id"], db.jetzt_iso())).fetchall()
    return _antwort({"auftraege": [auftrag_fuer_agent(a, g.agent_geheimnis) for a in offen]})


@bp.post("/api/auftrag_start")
def auftrag_start():
    server, daten = _signierte_anfrage()
    con = db.get_db()
    con.execute("UPDATE auftraege SET status='laeuft', gestartet=? WHERE id=? AND server_id=? AND status='wartet'",
                (db.jetzt_iso(), int(daten.get("id") or 0), server["id"]))
    return _antwort({"ok": True})


@bp.post("/api/ergebnis")
def ergebnis():
    server, daten = _signierte_anfrage()
    con = db.get_db()
    auftrag = con.execute("SELECT * FROM auftraege WHERE id=? AND server_id=?",
                          (int(daten.get("id") or 0), server["id"])).fetchone()
    if not auftrag:
        return _antwort({"ok": False, "fehler": "Auftrag unbekannt"})
    if auftrag["status"] in ("erfolgreich", "fehlgeschlagen"):
        return _antwort({"ok": True})                       # schon gemeldet (Wiederholung)
    ok = bool(daten.get("erfolgreich"))
    meldung = str(daten.get("meldung") or "")[:8000]
    geheim = daten.get("geheim")
    geheim = str(geheim)[:200] if geheim and auftrag["aktion"] == "passwort_zuruecksetzen" else None
    status = "erfolgreich" if ok else "fehlgeschlagen"
    with db.Transaktion(con):
        con.execute("UPDATE auftraege SET status=?, beendet=?, meldung=?, geheim=?, "
                    "gestartet=COALESCE(gestartet, ?) WHERE id=?",
                    (status, db.jetzt_iso(), meldung, geheim, db.jetzt_iso(), auftrag["id"]))
        db.protokollieren(con, auftrag["benutzer"], f"Ergebnis: {AKTIONEN.get(auftrag['aktion'], {}).get('titel', auftrag['aktion'])}",
                          server["id"], {"auftrag": auftrag["id"]}, status)
    return _antwort({"ok": True})


# ------------------------------------------------------------------------------------------------- Aufnahme
@bp.post("/api/anmelden")
def anmelden():
    """Ein neuer Server meldet sich mit dem Einmal-Code an und erhält seine Kennung und sein Geheimnis."""
    con = db.get_db()
    adresse = request.remote_addr or "?"
    grenze = (db.jetzt() - timedelta(hours=1)).isoformat(timespec="seconds")
    fehl = con.execute("SELECT COUNT(*) FROM anmeldeversuche WHERE adresse=? AND zeit>? AND erfolgreich=0 "
                       "AND name='#agent'", (adresse, grenze)).fetchone()[0]
    if fehl >= 10:
        return jsonify(fehler="Zu viele falsche Codes. Bitte in einer Stunde erneut versuchen."), 429
    daten = request.get_json(silent=True) or {}
    code = str(daten.get("code") or "")
    with db.Transaktion(con):
        eintrag = con.execute("SELECT * FROM einmalcodes WHERE code_hash=? AND benutzt IS NULL AND gueltig_bis>?",
                              (code_hash(code), db.jetzt_iso())).fetchone()
        if not eintrag:
            con.execute("INSERT INTO anmeldeversuche (zeit, adresse, name, erfolgreich) VALUES (?,?,?,0)",
                        (db.jetzt_iso(), adresse, "#agent"))
            fehler = True
        else:
            fehler = False
            salz = secrets.token_hex(16)
            cur = con.execute("INSERT INTO server (name, salz, adresse, hostname, erstellt, zuletzt_gesehen) "
                              "VALUES (?,?,?,?,?,?)",
                              (eintrag["name"], salz, (str(daten.get("adresse") or ""))[:253] or None,
                               str(daten.get("hostname") or "")[:100], db.jetzt_iso(), db.jetzt_iso()))
            server_id = cur.lastrowid
            con.execute("UPDATE einmalcodes SET benutzt=?, server_id=? WHERE id=?",
                        (db.jetzt_iso(), server_id, eintrag["id"]))
            db.protokollieren(con, eintrag["benutzer"], "Server verbunden", server_id,
                              {"name": eintrag["name"], "hostname": daten.get("hostname"), "von": adresse}, "erfolgreich")
    if fehler:
        return jsonify(fehler="Code ungültig, abgelaufen oder schon benutzt."), 403
    cfg = current_app.config
    antwort = {
        **beszel_einstellungen(),
        "server_id": server_id,
        "geheimnis": signatur.server_geheimnis(cfg["HAUPTSCHLUESSEL"], server_id, salz),
        "plattform_url": cfg["PLATTFORM_URL"],
        "name": eintrag["name"],
    }
    return jsonify(antwort)


def beszel_einstellungen():
    cfg = current_app.config
    werte = beszel_auto.einstellungen(db.get_db(), cfg)
    if werte:
        return {"beszel": {"hub_url": cfg["BESZEL_URL"], "schluessel": werte[0], "token": werte[1]}}
    return {}


@bp.post("/api/beszel")
def beszel():
    """Beszel-Einstellungen für schon verbundene Server (Installationsskript ohne Code erneut ausführen)."""
    _signierte_anfrage()
    return _antwort(beszel_einstellungen())


# ------------------------------------------------------------------------------------------------- Dateien
@bp.get("/installieren.sh")
def installationsskript():
    text = (AGENT_ORDNER / "installieren.sh").read_text()
    text = text.replace("__PLATTFORM_URL__", current_app.config["PLATTFORM_URL"])
    return Response(text, mimetype="text/x-shellscript")


@bp.get("/plattform_agent.py")
def agent_datei():
    return Response((AGENT_ORDNER / "plattform_agent.py").read_text(), mimetype="text/x-python")
