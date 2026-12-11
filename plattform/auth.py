"""Anmeldung an der Plattform: Passwort + Zwei-Faktor (TOTP), Sperre nach Fehlversuchen, CSRF-Schutz."""
import functools
import io
import secrets
import time
from datetime import timedelta

import pyotp
import segno
from flask import (Blueprint, abort, flash, g, redirect, render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

bp = Blueprint("auth", __name__)

MAX_FEHLVERSUCHE = 5            # je Benutzer, danach Sperre
SPERRE_MINUTEN = 15
MAX_FEHLVERSUCHE_ADRESSE = 20   # je IP-Adresse in 15 Minuten
PASSWORT_SCHRITT_MINUTEN = 5    # Zeit zwischen Passwort und Code
MIN_PASSWORT_LAENGE = 12


def passwort_hash(pw):
    return generate_password_hash(pw)


def passwort_pruefen_regel(pw):
    if len(pw) < MIN_PASSWORT_LAENGE:
        return f"Das Passwort muss mindestens {MIN_PASSWORT_LAENGE} Zeichen lang sein."
    return None


def neues_passwort(laenge=16):
    zeichen = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    return "".join(secrets.choice(zeichen) for _ in range(laenge))


def benutzer_anlegen(con, name, passwort):
    con.execute("INSERT INTO benutzer (name, passwort_hash, erstellt) VALUES (?,?,?)",
                (name.strip().lower(), passwort_hash(passwort), db.jetzt_iso()))


# ------------------------------------------------------------------------------------------------- CSRF
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def csrf_pruefen():
    if request.method == "POST" and not request.path.startswith("/agent/"):
        token = request.form.get("csrf", "")
        if not token or not secrets.compare_digest(token, session.get("csrf", "")):
            abort(400, "Sicherheits-Token fehlt oder ist abgelaufen. Bitte die Seite neu laden.")


# ------------------------------------------------------------------------------------------------- Sitzung
def angemeldeter_benutzer():
    if "benutzer" in g:
        return g.benutzer
    g.benutzer = None
    bid = session.get("benutzer_id")
    if bid and session.get("stufe") == "fertig":
        g.benutzer = db.get_db().execute("SELECT * FROM benutzer WHERE id=?", (bid,)).fetchone()
    return g.benutzer


def anmeldung_noetig(f):
    @functools.wraps(f)
    def huelle(*args, **kwargs):
        if not angemeldeter_benutzer():
            return redirect(url_for("auth.anmelden", weiter=request.path))
        return f(*args, **kwargs)
    return huelle


def _adresse():
    return request.remote_addr or "?"


def _adresse_gesperrt(con):
    grenze = (db.jetzt() - timedelta(minutes=SPERRE_MINUTEN)).isoformat(timespec="seconds")
    n = con.execute("SELECT COUNT(*) FROM anmeldeversuche WHERE adresse=? AND zeit>? AND erfolgreich=0 "
                    "AND name<>'#agent'", (_adresse(), grenze)).fetchone()[0]
    return n >= MAX_FEHLVERSUCHE_ADRESSE


def _versuch(con, name, ok):
    con.execute("INSERT INTO anmeldeversuche (zeit, adresse, name, erfolgreich) VALUES (?,?,?,?)",
                (db.jetzt_iso(), _adresse(), name, 1 if ok else 0))


def _fehlversuch(con, benutzer, name, grund):
    with db.Transaktion(con):
        _versuch(con, name, False)
        if benutzer:
            n = benutzer["fehlversuche"] + 1
            gesperrt = (db.jetzt() + timedelta(minutes=SPERRE_MINUTEN)).isoformat(timespec="seconds") \
                if n >= MAX_FEHLVERSUCHE else None
            con.execute("UPDATE benutzer SET fehlversuche=?, gesperrt_bis=COALESCE(?, gesperrt_bis) WHERE id=?",
                        (0 if gesperrt else n, gesperrt, benutzer["id"]))
            if gesperrt:
                db.protokollieren(con, benutzer["name"], "Anmeldung gesperrt", None,
                                  {"grund": grund, "adresse": _adresse(), "minuten": SPERRE_MINUTEN}, "gesperrt")


def _gesperrt(benutzer):
    bis = db.zeit(benutzer["gesperrt_bis"]) if benutzer else None
    return bis and bis > db.jetzt()


@bp.route("/anmelden", methods=["GET", "POST"])
def anmelden():
    con = db.get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip().lower()
        pw = request.form.get("passwort", "")
        if _adresse_gesperrt(con):
            flash(f"Zu viele Fehlversuche von dieser Adresse. Bitte in {SPERRE_MINUTEN} Minuten erneut versuchen.",
                  "fehler")
            return render_template("anmelden.html"), 429
        benutzer = con.execute("SELECT * FROM benutzer WHERE name=?", (name,)).fetchone()
        if _gesperrt(benutzer):
            flash(f"Zugang nach zu vielen Fehlversuchen vorübergehend gesperrt (bis zu {SPERRE_MINUTEN} Minuten).",
                  "fehler")
            return render_template("anmelden.html"), 429
        if not benutzer or not check_password_hash(benutzer["passwort_hash"], pw):
            _fehlversuch(con, benutzer, name, "Passwort falsch")
            flash("Benutzername oder Passwort ist falsch.", "fehler")
            return render_template("anmelden.html"), 401
        session.clear()
        session.update(benutzer_id=benutzer["id"], stufe="passwort", stufe_zeit=time.time(),
                       weiter=request.args.get("weiter", ""))
        if not benutzer["totp_aktiv"]:
            return redirect(url_for("auth.zweifaktor_einrichten"))
        return redirect(url_for("auth.zweifaktor"))
    return render_template("anmelden.html")


def _benutzer_in_stufe(con):
    bid = session.get("benutzer_id")
    if not bid or session.get("stufe") != "passwort" or \
            time.time() - session.get("stufe_zeit", 0) > PASSWORT_SCHRITT_MINUTEN * 60:
        return None
    return con.execute("SELECT * FROM benutzer WHERE id=?", (bid,)).fetchone()


def _code_gueltig(con, benutzer, geheimnis, code):
    """Prüft einen TOTP-Code (±30 s) und verhindert, dass derselbe Code zweimal benutzt wird."""
    code = "".join(ch for ch in code if ch.isdigit())
    totp = pyotp.TOTP(geheimnis)
    jetzt = time.time()
    for versatz in (0, -1, 1):
        schritt = int(jetzt // 30) + versatz
        if secrets.compare_digest(totp.at(schritt * 30), code):
            if schritt <= benutzer["totp_letzter"]:
                return False
            con.execute("UPDATE benutzer SET totp_letzter=? WHERE id=?", (schritt, benutzer["id"]))
            return True
    return False


def _anmeldung_abschliessen(con, benutzer):
    with db.Transaktion(con):
        _versuch(con, benutzer["name"], True)
        con.execute("UPDATE benutzer SET fehlversuche=0, gesperrt_bis=NULL, letzte_anmeldung=? WHERE id=?",
                    (db.jetzt_iso(), benutzer["id"]))
        db.protokollieren(con, benutzer["name"], "Anmeldung", None, {"adresse": _adresse()}, "erfolgreich")
    weiter = session.get("weiter", "")
    session.clear()
    session.permanent = True
    session.update(benutzer_id=benutzer["id"], stufe="fertig", csrf=secrets.token_urlsafe(32))
    return redirect(weiter if weiter.startswith("/") and not weiter.startswith("//") else url_for("web.uebersicht"))


@bp.route("/anmelden/code", methods=["GET", "POST"])
def zweifaktor():
    con = db.get_db()
    benutzer = _benutzer_in_stufe(con)
    if not benutzer or not benutzer["totp_aktiv"]:
        return redirect(url_for("auth.anmelden"))
    if request.method == "POST":
        if _gesperrt(benutzer) or _adresse_gesperrt(con):
            session.clear()
            flash("Zugang vorübergehend gesperrt.", "fehler")
            return redirect(url_for("auth.anmelden"))
        if _code_gueltig(con, benutzer, benutzer["totp_geheimnis"], request.form.get("code", "")):
            return _anmeldung_abschliessen(con, benutzer)
        _fehlversuch(con, benutzer, benutzer["name"], "Code falsch")
        flash("Der Code ist falsch oder abgelaufen.", "fehler")
    return render_template("zweifaktor.html")


def qr_svg(text):
    puffer = io.BytesIO()
    segno.make(text, error="m").save(puffer, kind="svg", scale=5, border=2, xmldecl=False, svgns=True)
    return puffer.getvalue().decode()


@bp.route("/anmelden/zweifaktor-einrichten", methods=["GET", "POST"])
def zweifaktor_einrichten():
    """Beim ersten Anmelden: Authenticator-App verbinden (Pflicht)."""
    con = db.get_db()
    benutzer = _benutzer_in_stufe(con)
    if not benutzer or benutzer["totp_aktiv"]:
        return redirect(url_for("auth.anmelden"))
    if "totp_neu" not in session:
        session["totp_neu"] = pyotp.random_base32()
    geheimnis = session["totp_neu"]
    if request.method == "POST":
        if _code_gueltig(con, benutzer, geheimnis, request.form.get("code", "")):
            with db.Transaktion(con):
                con.execute("UPDATE benutzer SET totp_geheimnis=?, totp_aktiv=1 WHERE id=?", (geheimnis, benutzer["id"]))
                db.protokollieren(con, benutzer["name"], "Zwei-Faktor eingerichtet", None, None, "erfolgreich")
            return _anmeldung_abschliessen(con, benutzer)
        _fehlversuch(con, benutzer, benutzer["name"], "Code bei Einrichtung falsch")
        flash("Der Code passt nicht. Bitte die Uhrzeit des Handys prüfen und den aktuellen Code eingeben.", "fehler")
    uri = pyotp.TOTP(geheimnis).provisioning_uri(name=benutzer["name"], issuer_name="Server-Verwaltung")
    return render_template("zweifaktor_einrichten.html", qr=qr_svg(uri), geheimnis=geheimnis)


@bp.post("/abmelden")
def abmelden():
    benutzer = angemeldeter_benutzer()
    if benutzer:
        con = db.get_db()
        db.protokollieren(con, benutzer["name"], "Abmeldung")
    session.clear()
    return redirect(url_for("auth.anmelden"))


@bp.route("/konto", methods=["GET", "POST"])
@anmeldung_noetig
def konto():
    con = db.get_db()
    benutzer = angemeldeter_benutzer()
    if request.method == "POST":
        alt, neu, neu2 = (request.form.get(k, "") for k in ("alt", "neu", "neu2"))
        fehler = passwort_pruefen_regel(neu)
        if not check_password_hash(benutzer["passwort_hash"], alt):
            fehler = "Das bisherige Passwort ist falsch."
        elif neu != neu2:
            fehler = "Die beiden neuen Passwörter stimmen nicht überein."
        if fehler:
            flash(fehler, "fehler")
        else:
            with db.Transaktion(con):
                con.execute("UPDATE benutzer SET passwort_hash=? WHERE id=?", (passwort_hash(neu), benutzer["id"]))
                db.protokollieren(con, benutzer["name"], "Eigenes Passwort geändert", None, None, "erfolgreich")
            flash("Passwort geändert.", "ok")
            return redirect(url_for("auth.konto"))
    return render_template("konto.html")
