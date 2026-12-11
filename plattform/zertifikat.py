"""Prüfung von außen: HTTPS-Zertifikat (Ablaufdatum) und Erreichbarkeit der Buchhaltung (/version)."""
import json
import socket
import ssl
import urllib.request
from datetime import datetime, timezone


def zertifikat_ablauf(adresse, port=443, timeout=10):
    """Gibt (Ablaufzeitpunkt UTC, Fehlertext) zurück."""
    kontext = ssl.create_default_context()
    try:
        with socket.create_connection((adresse, port), timeout=timeout) as roh:
            with kontext.wrap_socket(roh, server_hostname=adresse) as tls:
                zert = tls.getpeercert()
        ablauf = datetime.fromtimestamp(ssl.cert_time_to_seconds(zert["notAfter"]), timezone.utc)
        return ablauf, None
    except ssl.SSLCertVerificationError as e:
        return None, f"Zertifikat ungültig: {e.verify_message}"
    except (OSError, ssl.SSLError, KeyError, ValueError) as e:
        return None, f"Keine HTTPS-Verbindung: {e}"


def extern_erreichbar(adresse, timeout=10):
    try:
        req = urllib.request.Request(f"https://{adresse}/version", headers={"User-Agent": "Server-Verwaltung"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return "version" in json.loads(r.read().decode())
    except (OSError, ValueError):
        return False
