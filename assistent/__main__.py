"""Start des Assistenten.

Ohne Angaben öffnet sich das Fenster. Für Tests und Fortgeschrittene gibt es eine Befehlszeile:
  python -m assistent plattform --ip 1.2.3.4 [--adresse …] [--warn-email …]
  python -m assistent kunde --ip 1.2.3.4 --name "Kunde" --plattform-ip 5.6.7.8
  python -m assistent einstellungen --ip 1.2.3.4 SMTP_HOST=smtp.ionos.de …
  python -m assistent test-email --ip 1.2.3.4
Passwörter kommen aus den Umgebungsvariablen PLATTFORM_PASSWORT / KUNDE_PASSWORT (oder --schluessel für SSH-Schlüssel).
"""
import argparse
import os
import sys

from . import VERSION, kern


def selbsttest(ergebnis_datei=None):
    """Prüft, ob alle Bestandteile in der EXE stecken (für den automatischen Test nach dem Bau)."""
    meldungen = []
    try:
        import paramiko
        paramiko.Ed25519Key  # noqa: B018
        from cryptography.hazmat.primitives.asymmetric import ed25519
        ed25519.Ed25519PrivateKey.generate()
        import tkinter  # noqa: F401
        import webview  # noqa: F401
        from . import fenster, oberflaeche  # noqa: F401
        assert "/*SKRIPT*/" not in fenster.seite() and "Server-Verwaltung" in fenster.seite()
        kern.daten_ordner()
        meldungen.append(f"OK {VERSION} paramiko {paramiko.__version__}")
        code = 0
    except Exception as e:  # noqa: BLE001
        meldungen.append(f"FEHLER {type(e).__name__}: {e}")
        code = 1
    if ergebnis_datei:
        with open(ergebnis_datei, "w", encoding="utf-8") as f:
            f.write("\n".join(meldungen) + "\n")
    elif sys.stdout:
        print("\n".join(meldungen))
    return code


def _verbindung(ip, benutzer, schluessel, passwort_var):
    return kern.Verbindung(ip, os.environ.get(passwort_var), benutzer, schluessel_datei=schluessel)


def _zusatz(liste):
    return dict(x.split("=", 1) for x in liste or [])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        try:
            from . import fenster
            fenster.starten()
        except Exception:  # noqa: BLE001 – z. B. WebView2 fehlt: einfaches Fenster als Ersatz
            from . import oberflaeche
            oberflaeche.starten()
        return 0
    p = argparse.ArgumentParser(prog="assistent", description="Einrichtungs-Assistent Server-Verwaltung")
    p.add_argument("--selbsttest", action="store_true")
    p.add_argument("--ergebnis", help="Ergebnis des Selbsttests in diese Datei schreiben")
    p.add_argument("--fensterpruefung", help="Fenster öffnen, prüfen, Ergebnis in diese Datei schreiben, schließen")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="befehl")

    def ziel(sp, praefix=""):
        sp.add_argument(f"--{praefix}ip", required=True)
        sp.add_argument(f"--{praefix}benutzer", default="root")
        sp.add_argument(f"--{praefix}schluessel", help="SSH-Schlüsseldatei statt Passwort")

    sp = sub.add_parser("plattform", help="Plattform einrichten/aktualisieren")
    ziel(sp)
    sp.add_argument("--adresse", default="")
    sp.add_argument("--warn-email", default="")
    sp.add_argument("--skript-pfad", help="Einrichtungsskript, das schon auf dem Server liegt")
    sp.add_argument("--zusatz", action="append", help="NAME=WERT für das Einrichtungsskript")
    sk = sub.add_parser("kunde", help="Kundenserver verbinden")
    ziel(sk)
    ziel(sk, "plattform-")
    sk.add_argument("--name", required=True)
    sk.add_argument("--zusatz", action="append", help="NAME=WERT für das Agent-Installationsskript")
    se = sub.add_parser("einstellungen", help="Werte in /opt/verwaltung/.env eintragen")
    ziel(se)
    se.add_argument("werte", nargs="+", help="NAME=WERT")
    st = sub.add_parser("test-email", help="Test-E-Mail senden")
    ziel(st)
    a = p.parse_args(argv)
    if a.selbsttest:
        return selbsttest(a.ergebnis)
    if a.fensterpruefung:
        from . import fenster
        fenster.starten(pruefen=a.fensterpruefung)
        return 0
    try:
        if a.befehl == "plattform":
            with _verbindung(a.ip, a.benutzer, a.schluessel, "PLATTFORM_PASSWORT") as v:
                z = kern.plattform_einrichten(v, a.adresse, a.warn_email, ausgabe=print, skript_pfad=a.skript_pfad,
                                              zusatz=_zusatz(a.zusatz))
            print(f"\nERGEBNIS Adresse: {z['url']}\nERGEBNIS Benutzer: {z['benutzer'] or '(unverändert)'}")
            print(f"ERGEBNIS Hauptschlüssel vorhanden: {'ja' if z['hauptschluessel'] else 'NEIN'}")
            return 0 if z["url"] and z["hauptschluessel"] else 1
        if a.befehl == "kunde":
            with _verbindung(a.plattform_ip, a.plattform_benutzer, a.plattform_schluessel, "PLATTFORM_PASSWORT") as pv, \
                    _verbindung(a.ip, a.benutzer, a.schluessel, "KUNDE_PASSWORT") as kv:
                url = kern.kunde_verbinden(pv, kv, a.name, ausgabe=print, zusatz=_zusatz(a.zusatz))
            print(f"\nERGEBNIS „{a.name}“ verbunden mit {url}")
            return 0
        if a.befehl == "einstellungen":
            with _verbindung(a.ip, a.benutzer, a.schluessel, "PLATTFORM_PASSWORT") as v:
                kern.einstellungen_eintragen(v, _zusatz(a.werte), ausgabe=print)
            return 0
        if a.befehl == "test-email":
            with _verbindung(a.ip, a.benutzer, a.schluessel, "PLATTFORM_PASSWORT") as v:
                ok, _ = kern.test_email(v, ausgabe=print)
            return 0 if ok else 1
        p.print_help()
        return 2
    except kern.Fehler as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
