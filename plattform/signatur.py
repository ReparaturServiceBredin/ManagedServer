"""Signaturen zwischen Plattform und Agent (HMAC-SHA256, Gegenstück zu agent/plattform_agent.py).

* Jeder Server hat ein eigenes Geheimnis. Es wird aus dem Hauptschlüssel der Plattform (PLATTFORM_SCHLUESSEL) und
  einem zufälligen Salz je Server abgeleitet und steht deshalb nicht in der Datenbank.
* Anfragen des Agents: Signatur über Methode, Pfad, Zeit, Einmalwert und Prüfsumme des Inhalts.
* Antworten der Plattform und jeder einzelne Auftrag sind ebenfalls signiert; der Agent prüft das.
"""
import hashlib
import hmac
import json


def server_geheimnis(hauptschluessel: str, server_id: int, salz: str) -> str:
    return hmac.new(hauptschluessel.encode(), f"server:{server_id}:{salz}".encode(), hashlib.sha256).hexdigest()


def sha256_hex(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def anfrage_signieren(geheimnis, methode, pfad, zeit, nonce, koerper: bytes) -> str:
    text = f"{methode}\n{pfad}\n{zeit}\n{nonce}\n{sha256_hex(koerper)}"
    return hmac.new(geheimnis.encode(), text.encode(), hashlib.sha256).hexdigest()


def antwort_signatur(geheimnis, nonce, koerper: bytes) -> str:
    return hmac.new(geheimnis.encode(), f"antwort\n{nonce}\n{sha256_hex(koerper)}".encode(),
                    hashlib.sha256).hexdigest()


def auftrag_kanonisch(auftrag: dict) -> bytes:
    teile = {k: auftrag[k] for k in ("id", "server_id", "aktion", "erstellt", "gueltig_bis")}
    return json.dumps(teile, sort_keys=True, separators=(",", ":")).encode()


def auftrag_signatur(geheimnis, auftrag: dict) -> str:
    return hmac.new(geheimnis.encode(), b"auftrag\n" + auftrag_kanonisch(auftrag), hashlib.sha256).hexdigest()


def gleich(a: str, b: str) -> bool:
    return hmac.compare_digest(str(a or ""), str(b or ""))
