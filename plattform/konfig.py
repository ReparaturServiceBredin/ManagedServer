"""Einstellungen aus Umgebungsvariablen (siehe .env.example) und änderbare Werte aus der Oberfläche."""
import os

# Schwellwerte für Warnungen: Standardwerte aus der Umgebung, in der Oberfläche (Einstellungen) änderbar
SCHWELLWERTE = {
    "offline_minuten": ("WARNUNG_OFFLINE_MINUTEN", 5, "Server gilt als nicht erreichbar nach … Minuten ohne Meldung"),
    "platte_prozent": ("WARNUNG_PLATTE_PROZENT", 80, "Warnung, wenn die Festplatte mehr als … % belegt ist"),
    "sicherung_stunden": ("WARNUNG_SICHERUNG_STUNDEN", 48, "Warnung, wenn die letzte Sicherung älter als … Stunden ist"),
    "zertifikat_tage": ("WARNUNG_ZERTIFIKAT_TAGE", 14, "Warnung, wenn das HTTPS-Zertifikat in weniger als … Tagen abläuft"),
    "fehlanmeldungen": ("WARNUNG_FEHLANMELDUNGEN", 25, "Warnung bei mehr als … fehlgeschlagenen Anmeldungen in 24 Stunden"),
    "erinnerung_stunden": ("WARNUNG_ERINNERUNG_STUNDEN", 24, "Erinnerung an weiter bestehende Warnungen alle … Stunden (0 = nie)"),
}


def umgebung(name, standard=""):
    return os.environ.get(name, standard).strip()


def laden():
    domain = umgebung("PLATTFORM_DOMAIN", "localhost")
    url = umgebung("PLATTFORM_URL") or f"https://{domain}"
    beszel_url = umgebung("BESZEL_URL") or (f"https://beszel.{domain}" if umgebung("BESZEL_AKTIV", "1") == "1" else "")
    return {
        "PLATTFORM_DOMAIN": domain,
        "PLATTFORM_URL": url.rstrip("/"),
        "HAUPTSCHLUESSEL": umgebung("PLATTFORM_SCHLUESSEL"),
        "DATEN": umgebung("PLATTFORM_DATEN", "/daten"),
        "SMTP_HOST": umgebung("SMTP_HOST"),
        "SMTP_PORT": int(umgebung("SMTP_PORT", "587") or 587),
        "SMTP_BENUTZER": umgebung("SMTP_BENUTZER"),
        "SMTP_PASSWORT": os.environ.get("SMTP_PASSWORT", ""),
        "SMTP_ABSENDER": umgebung("SMTP_ABSENDER"),
        "SMTP_VERSCHLUESSELUNG": umgebung("SMTP_VERSCHLUESSELUNG", "starttls").lower(),
        "WARN_EMPFAENGER": umgebung("WARN_EMPFAENGER"),
        "BESZEL_URL": beszel_url.rstrip("/"),
        "BESZEL_SCHLUESSEL": umgebung("BESZEL_SCHLUESSEL"),
        "BESZEL_TOKEN": umgebung("BESZEL_TOKEN"),
        "BESZEL_BENUTZER": umgebung("BESZEL_BENUTZER"),
        "BESZEL_PASSWORT": os.environ.get("BESZEL_PASSWORT", ""),
        "BESZEL_INTERN": umgebung("BESZEL_INTERN", "http://beszel:8090").rstrip("/"),
        "ZEITZONE": umgebung("ZEITZONE", "Europe/Berlin"),
    }


def schwellwert(con, name):
    """Aktueller Schwellwert: in der Oberfläche gespeichert, sonst Umgebungsvariable, sonst Standard."""
    from . import db
    env_name, standard, _ = SCHWELLWERTE[name]
    gespeichert = db.einstellung(con, f"schwelle_{name}")
    for wert in (gespeichert, os.environ.get(env_name)):
        if wert not in (None, ""):
            try:
                return int(wert)
            except ValueError:
                pass
    return standard


def empfaenger(con, app_konfig):
    gespeichert = db_einstellung(con, "warn_empfaenger")
    text = gespeichert if gespeichert is not None else app_konfig.get("WARN_EMPFAENGER", "")
    return [a.strip() for a in text.replace(";", ",").split(",") if a.strip()]


def db_einstellung(con, name):
    from . import db
    return db.einstellung(con, name)
