"""Automatische Verbindung zu Beszel: Die Plattform meldet sich mit dem vom Einrichtungsskript erzeugten Konto an
und holt den öffentlichen Schlüssel des Hubs und einen dauerhaften Universal-Token. Damit installiert das
Agent-Skript auf jedem Kundenserver den Beszel-Agenten gleich mit – ohne Handgriff in der Beszel-Oberfläche.
"""
import json
import logging
import urllib.parse
import urllib.request

from . import db

log = logging.getLogger(__name__)


def _anfrage(url, daten=None, token=None, timeout=8):
    kopf = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        kopf["Authorization"] = token
    req = urllib.request.Request(url, data=json.dumps(daten).encode() if daten is not None else None, headers=kopf,
                                 method="POST" if daten is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as antwort:  # noqa: S310 – feste interne Adresse
        return json.loads(antwort.read().decode() or "{}")


def zugang_holen(intern, benutzer, passwort, anfrage=_anfrage):
    """Meldet sich bei Beszel an; Rückgabe (öffentlicher Schlüssel, Universal-Token)."""
    auth = anfrage(f"{intern}/api/collections/users/auth-with-password", {"identity": benutzer, "password": passwort})
    token = auth.get("token")
    if not token:
        raise RuntimeError("Anmeldung bei Beszel fehlgeschlagen")
    schluessel = anfrage(f"{intern}/api/beszel/getkey", token=token).get("key", "")
    stand = anfrage(f"{intern}/api/beszel/universal-token", token=token)
    if not (stand.get("active") and stand.get("permanent") and stand.get("token")):
        stand = anfrage(f"{intern}/api/beszel/universal-token?" + urllib.parse.urlencode({"enable": 1, "permanent": 1}),
                        token=token)
    if not schluessel.startswith("ssh-") or not stand.get("token"):
        raise RuntimeError("Beszel lieferte keinen Schlüssel oder Token")
    return schluessel, stand["token"]


def einstellungen(con, cfg, holen=True, anfrage=_anfrage):
    """(Schlüssel, Token) – aus .env (von Hand eingetragen), sonst gespeichert, sonst automatisch geholt."""
    if not cfg.get("BESZEL_URL"):
        return None
    if cfg.get("BESZEL_SCHLUESSEL") and cfg.get("BESZEL_TOKEN"):
        return cfg["BESZEL_SCHLUESSEL"], cfg["BESZEL_TOKEN"]
    schluessel, token = db.einstellung(con, "beszel_schluessel"), db.einstellung(con, "beszel_token")
    if schluessel and token:
        return schluessel, token
    if not (holen and cfg.get("BESZEL_BENUTZER") and cfg.get("BESZEL_PASSWORT")):
        return None
    try:
        schluessel, token = zugang_holen(cfg.get("BESZEL_INTERN") or "http://beszel:8090", cfg["BESZEL_BENUTZER"],
                                         cfg["BESZEL_PASSWORT"], anfrage)
    except Exception as e:  # noqa: BLE001 – Beszel startet evtl. noch; der Wächter versucht es jede Minute erneut
        log.info("Beszel noch nicht bereit: %s", e)
        return None
    with db.Transaktion(con):
        db.einstellung_setzen(con, "beszel_schluessel", schluessel)
        db.einstellung_setzen(con, "beszel_token", token)
        db.protokollieren(con, "system", "Beszel automatisch verbunden", None, {}, "erfolgreich")
    return schluessel, token
