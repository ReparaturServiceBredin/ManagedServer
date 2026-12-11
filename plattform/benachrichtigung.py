"""Versand von Warnungen. Umgesetzt: E-Mail (SMTP). Weitere Kanäle (z. B. Push über ntfy oder Pushover) lassen
sich als zusätzliche Klasse mit derselben Methode `senden(betreff, text)` ergänzen und in `kanaele()` eintragen."""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from . import konfig


class EmailKanal:
    name = "E-Mail"

    def __init__(self, cfg, empfaenger):
        self.cfg = cfg
        self.empfaenger = empfaenger

    def bereit(self):
        return bool(self.cfg.get("SMTP_HOST") and self.cfg.get("SMTP_ABSENDER") and self.empfaenger)

    def senden(self, betreff, text):
        nachricht = EmailMessage()
        nachricht["Subject"] = betreff
        nachricht["From"] = self.cfg["SMTP_ABSENDER"]
        nachricht["To"] = ", ".join(self.empfaenger)
        nachricht["Date"] = formatdate(localtime=True)
        nachricht["Message-ID"] = make_msgid(domain=self.cfg.get("PLATTFORM_DOMAIN") or None)
        nachricht.set_content(text)
        art = self.cfg.get("SMTP_VERSCHLUESSELUNG", "starttls")
        kontext = ssl.create_default_context()
        if art == "ssl":
            verbindung = smtplib.SMTP_SSL(self.cfg["SMTP_HOST"], self.cfg["SMTP_PORT"], timeout=30, context=kontext)
        else:
            verbindung = smtplib.SMTP(self.cfg["SMTP_HOST"], self.cfg["SMTP_PORT"], timeout=30)
        with verbindung as s:
            if art == "starttls":
                s.starttls(context=kontext)
            if self.cfg.get("SMTP_BENUTZER"):
                s.login(self.cfg["SMTP_BENUTZER"], self.cfg.get("SMTP_PASSWORT", ""))
            s.send_message(nachricht)


def kanaele(con, cfg):
    return [k for k in (EmailKanal(cfg, konfig.empfaenger(con, cfg)),) if k.bereit()]


def senden(con, cfg, betreff, text):
    """Sendet über alle eingerichteten Kanäle. Rückgabe: Liste von (Kanal, Fehler oder None)."""
    ergebnisse = []
    for kanal in kanaele(con, cfg):
        try:
            kanal.senden(betreff, text)
            ergebnisse.append((kanal.name, None))
        except Exception as e:  # noqa: BLE001
            ergebnisse.append((kanal.name, str(e)))
    return ergebnisse
