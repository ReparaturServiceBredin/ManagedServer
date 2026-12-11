"""Fenster des Einrichtungs-Assistenten im Design der Plattform (HTML in einem Windows-Fenster über WebView2).

Die Oberfläche (assistent/web/) ruft über `window.pywebview.api` die Methoden der Klasse `Api` auf. Lang laufende
Schritte laufen in eigenen Threads; ihre Ausgabe wird gesammelt und alle 0,25 s an die Oberfläche geschickt.
"""
import json
import ssl
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import VERSION, kern

ORDNER = Path(__file__).resolve().parent
TITEL = "Server-Verwaltung"
# Erkennungszeichen für die Plattform: Im Fenster des Assistenten zeigt sie den Menüpunkt „⚙ Einrichtung“.
BROWSER_KENNUNG = (f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   f"Chrome/130.0 Safari/537.36 Edg/130.0 Server-Verwaltung-Assistent/{VERSION}")
SEITEN = ("start", "plattform", "email", "kunden")


def erreichbar(url, timeout=5):
    """Antwortet die Plattform? (Sonst startet der Assistent mit seinen eigenen Seiten.)"""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/gesund", timeout=timeout,
                                    context=ssl.create_default_context()) as r:  # noqa: S310
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def sprungziel(url):
    """Ist `url` die Sprungmarke /assistent der Plattform? Dann Name der Einrichtungsseite, sonst None."""
    teile = urlparse(url or "")
    if teile.scheme != "https" or teile.path.rstrip("/") != "/assistent":
        return None
    name = (parse_qs(teile.query).get("seite") or ["start"])[0]
    return name if name in SEITEN else "start"


def seite(start="start"):
    """index.html mit eingebetteten Stilen (Plattform + Assistent) und Skript."""
    web = ORDNER / "web"
    stil_plattform = ORDNER.parent / "plattform" / "static" / "style.css"
    html = (web / "index.html").read_text(encoding="utf-8")
    css = (stil_plattform.read_text(encoding="utf-8") if stil_plattform.exists() else "") + "\n" + \
        (web / "assistent.css").read_text(encoding="utf-8")
    js = (web / "assistent.js").read_text(encoding="utf-8")
    js = f"window.STARTSEITE = {json.dumps(start if start in SEITEN else 'start')};\n" + js
    return html.replace("/*STIL*/", css).replace("/*SKRIPT*/", js).replace("{{VERSION}}", VERSION)


class Api:
    """Alles, was die Oberfläche aufrufen darf. Passwörter kommen bei jedem Aufruf mit und werden nicht gespeichert."""

    def __init__(self, verbindung=kern.Verbindung):
        self._fenster = None
        self._verbindung = verbindung
        self._sperre = threading.Lock()
        self._puffer, self._puffer_sperre = [], threading.Lock()
        self._laeuft = False
        self._lokal = True      # Nur die eigenen Seiten des Assistenten dürfen SSH-Schritte auslösen

    # -------------------------------------------------------------------------------------- Hilfen
    def _senden(self, js):
        if self._fenster is not None:
            try:
                self._fenster.evaluate_js(js)
            except Exception:  # noqa: BLE001 – Fenster geschlossen
                pass

    def _ausgabe(self, zeile):
        with self._puffer_sperre:
            self._puffer.append(zeile)

    def _leeren(self):
        with self._puffer_sperre:
            zeilen, self._puffer = self._puffer, []
        if zeilen:
            self._senden(f"ablaufZeilen({json.dumps(zeilen, ensure_ascii=False)})")

    def _weitergeben(self):
        while self._laeuft:
            time.sleep(0.25)
            self._leeren()

    def _ausfuehren(self, arbeit):
        """Führt einen Schritt aus; Rückgabe immer {"ok": bool, …} für die Oberfläche."""
        if not self._lokal:
            return {"ok": False, "fehler": "Nicht erlaubt."}
        if not self._sperre.acquire(blocking=False):
            return {"ok": False, "fehler": "Es läuft schon ein Schritt. Bitte warten, bis er fertig ist."}
        self._laeuft = True
        weitergabe = threading.Thread(target=self._weitergeben, daemon=True)
        weitergabe.start()
        try:
            ergebnis = arbeit() or {}
            ergebnis["ok"] = True
            return ergebnis
        except kern.BuchhaltungGefunden as e:
            return {"ok": False, "fehler": str(e), "buchhaltung": True}
        except kern.FingerabdruckFehler as e:
            self._ausgabe(f"FEHLER: {e}")
            return {"ok": False, "fehler": str(e), "fingerabdruck": e.host}
        except kern.Fehler as e:
            self._ausgabe(f"FEHLER: {e}")
            return {"ok": False, "fehler": str(e)}
        except Exception as e:  # noqa: BLE001
            self._ausgabe(f"FEHLER: {type(e).__name__}: {e}")
            return {"ok": False, "fehler": f"Unerwarteter Fehler: {e}"}
        finally:
            self._laeuft = False
            weitergabe.join(timeout=1)
            self._leeren()
            self._sperre.release()

    def _plattform(self, d):
        ip, pw = (d.get("plattform_ip") or "").strip(), d.get("plattform_passwort") or ""
        if not ip or not pw:
            raise kern.Fehler("Bitte oben IP-Adresse und Passwort des Plattform-Servers eintragen.")
        return self._verbindung(ip, pw, (d.get("plattform_benutzer") or "root").strip())

    @staticmethod
    def _merken(**werte):
        merk = kern.merkliste_laden()
        merk.update(werte)
        kern.merkliste_speichern(merk)
        return merk

    # -------------------------------------------------------------------------------------- Aufrufe
    def zustand(self):
        return {"version": VERSION, "merk": kern.merkliste_laden()}

    def plattform_einrichten(self, d):
        def arbeit():
            with self._plattform(d) as v:
                zusatz = {"NEBEN_BUCHHALTUNG": "1"} if d.get("neben") else None
                z = kern.plattform_einrichten(v, d.get("adresse", ""), d.get("warn_email", ""), ausgabe=self._ausgabe,
                                              zusatz=zusatz)
            if d.get("neben"):
                d["adresse"] = z.get("domain") or ""
            merk = self._merken(plattform_ip=d["plattform_ip"].strip(),
                                plattform_benutzer=(d.get("plattform_benutzer") or "root").strip(),
                                adresse=d.get("adresse", "").strip(), warn_email=d.get("warn_email", "").strip(),
                                plattform_url=z.get("url"), plattform_eingerichtet=datetime.now().strftime("%d.%m.%Y"))
            return {"zugang": z, "merk": merk}
        return self._ausfuehren(arbeit)

    def kunde_verbinden(self, d):
        name, ip, pw = (d.get("name") or "").strip(), (d.get("ip") or "").strip(), d.get("passwort") or ""
        if not (name and ip and pw):
            return {"ok": False, "fehler": "Bitte Name, IP-Adresse und Passwort des Kundenservers eintragen."}

        def arbeit():
            with self._plattform(d) as p, self._verbindung(ip, pw, (d.get("benutzer") or "root").strip()) as k:
                url = kern.kunde_verbinden(p, k, name, ausgabe=self._ausgabe)
            alt = [x for x in (kern.merkliste_laden().get("kunden") or []) if x.get("ip") != ip]
            merk = self._merken(plattform_url=url, kunden=alt + [
                {"name": name, "ip": ip, "verbunden": datetime.now().strftime("%d.%m.%Y %H:%M")}])
            return {"url": url, "merk": merk}
        return self._ausfuehren(arbeit)

    def einstellungen_speichern(self, d):
        werte = {k: (d.get(k) or "").strip() for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_BENUTZER", "SMTP_PASSWORT",
                                                       "BESZEL_SCHLUESSEL", "BESZEL_TOKEN", "WARN_EMPFAENGER")}
        if werte["SMTP_PASSWORT"]:
            if werte["SMTP_BENUTZER"]:
                werte["SMTP_ABSENDER"] = f"Server-Verwaltung <{werte['SMTP_BENUTZER']}>"
            werte["SMTP_VERSCHLUESSELUNG"] = "ssl" if werte["SMTP_PORT"] == "465" else "starttls"
        else:   # ohne Passwort nichts am Postfach ändern
            for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_BENUTZER"):
                werte[k] = ""
        if not any(werte.values()):
            return {"ok": False, "fehler": "Es wurde nichts eingetragen. Für E-Mail bitte auch das Passwort des "
                                           "Postfachs angeben."}

        def arbeit():
            with self._plattform(d) as v:
                kern.einstellungen_eintragen(v, werte, ausgabe=self._ausgabe)
            neu = {}
            if werte["SMTP_PASSWORT"]:
                neu["email_eingerichtet"] = werte["SMTP_BENUTZER"] or werte["SMTP_HOST"]
            if werte["BESZEL_TOKEN"]:
                neu["beszel_eingerichtet"] = True
            return {"merk": self._merken(**neu) if neu else kern.merkliste_laden()}
        return self._ausfuehren(arbeit)

    def test_email(self, d):
        def arbeit():
            with self._plattform(d) as v:
                ok, text = kern.test_email(v, ausgabe=self._ausgabe)
            if not ok:
                raise kern.Fehler("Die Test-E-Mail konnte nicht gesendet werden:\n" + text.strip()[-400:])
            return {"text": text.strip()[-400:]}
        return self._ausfuehren(arbeit)

    def fingerabdruck_vergessen(self, host):
        kern.fingerabdruck_vergessen(host)
        return {"ok": True}

    def plattform_oeffnen(self, url=""):
        """Plattform im selben Fenster anzeigen (Beszel und andere Adressen in einem zweiten Fenster)."""
        import webview
        plattform = (kern.merkliste_laden().get("plattform_url") or "").strip()
        url = (url or plattform).strip()
        if not url.startswith("https://"):
            return {"ok": False, "fehler": "Die Adresse der Plattform ist noch nicht bekannt – zuerst einrichten."}
        if url == plattform and self._fenster is not None:
            self._fenster.load_url(url)
        else:
            webview.create_window("Server-Verwaltung", url, width=1440, height=900, min_size=(900, 600))
        return {"ok": True}

    def im_browser_oeffnen(self, url):
        import webbrowser
        if (url or "").startswith("https://"):
            webbrowser.open(url)
        return {"ok": True}

    def zugang_speichern(self, z):
        if not self._lokal:
            return {"ok": False}
        import webview
        art = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or getattr(webview, "SAVE_DIALOG")
        pfad = self._fenster.create_file_dialog(art, save_filename="Server-Verwaltung-Zugang.txt",
                                                file_types=("Textdatei (*.txt)",))
        if not pfad:
            return {"ok": False}
        pfad = pfad[0] if isinstance(pfad, (list, tuple)) else pfad
        Path(pfad).write_text(
            f"Server-Verwaltung\n\nAdresse:        {z.get('url')}\nBenutzer:       {z.get('benutzer')}\n"
            f"Erstpasswort:   {z.get('passwort')}\nHauptschlüssel: {z.get('hauptschluessel')}\n"
            f"Beszel:         {z.get('beszel_benutzer')} / {z.get('beszel_passwort')}\n\n"
            "Diese Datei sicher aufbewahren und nicht weitergeben.\n", encoding="utf-8")
        return {"ok": True, "pfad": str(pfad)}


def starten(pruefen=None):
    """Öffnet das Fenster. `pruefen` (Dateipfad): Fenster öffnen, Oberfläche prüfen, Ergebnis schreiben, schließen."""
    import webview
    api = Api()
    plattform = (kern.merkliste_laden().get("plattform_url") or "").strip()
    inhalt = {"html": seite()}
    if not pruefen and plattform.startswith("https://") and erreichbar(plattform):
        inhalt = {"url": plattform}          # eingerichtet: gleich die Plattform zeigen
    fenster = webview.create_window(TITEL, js_api=api, width=1360, height=880, min_size=(960, 680),
                                    background_color="#f4f6f9", **inhalt)
    api._fenster = fenster

    def geladen():
        try:
            url = fenster.get_current_url() or ""
        except Exception:  # noqa: BLE001
            url = ""
        api._lokal = not url.startswith("https://")
        ziel = sprungziel(url)
        if ziel:
            fenster.load_html(seite(ziel))
    fenster.events.loaded += geladen

    def selbstpruefung():
        ergebnis = "FEHLER: Oberfläche nicht bereit"
        for _ in range(60):
            try:
                if fenster.evaluate_js("window.assistentBereit === true"):
                    titel = fenster.evaluate_js("document.querySelector('.marke').textContent")
                    ergebnis = f"OK Fenster bereit: {titel}"
                    break
            except Exception as e:  # noqa: BLE001
                ergebnis = f"FEHLER: {e}"
            time.sleep(1)
        Path(pruefen).write_text(ergebnis + "\n", encoding="utf-8")
        time.sleep(2)
        fenster.destroy()

    optionen = {"private_mode": False, "storage_path": str(kern.daten_ordner() / "browser"),
                "user_agent": BROWSER_KENNUNG}
    if sys.platform == "win32":
        optionen["gui"] = "edgechromium"
    webview.start(selbstpruefung if pruefen else None, **optionen)
