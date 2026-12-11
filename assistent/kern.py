"""Einrichtungs-Assistent – Logik ohne Oberfläche (auch per Befehlszeile und in Tests nutzbar).

Der Assistent läuft auf dem PC des Betreibers und verbindet sich per SSH mit den Servern:
* Plattform-Server: Einrichtungsskript ausführen, Zugang anzeigen, E-Mail-/Beszel-Einstellungen eintragen.
* Kundenserver: Einmal-Code auf der Plattform erzeugen und den Agenten auf dem Kundenserver installieren.

Passwörter werden nur für die Dauer der Verbindung benutzt und nirgends gespeichert. Gespeichert werden nur die
Adressen der Server und ihre SSH-Fingerabdrücke (Schutz gegen vertauschte/untergeschobene Server).
"""
import json
import os
import re
import shlex
from pathlib import Path

REPO = "ReparaturServiceBredin/ManagedServer"
try:        # beim Bau der EXE eingetragen: genau der Programmstand, aus dem die EXE gebaut wurde
    from .stand import STAND
except ImportError:
    STAND = ""
REPO_ROH = f"https://raw.githubusercontent.com/{REPO}/{STAND or 'main'}"
ZIEL = "/opt/verwaltung"
DC = f"docker compose -f {ZIEL}/docker-compose.yml"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def daten_ordner():
    basis = os.environ.get("APPDATA") or str(Path.home() / ".config")
    ordner = Path(basis) / "Server-Verwaltung"
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


class Fehler(Exception):
    """Fehler mit verständlicher Meldung für die Oberfläche."""


class BuchhaltungGefunden(Fehler):
    """Auf dem Server läuft eine Buchhaltung – die Plattform kann daneben laufen (nach Rückfrage)."""


class FingerabdruckFehler(Fehler):
    """Der Server meldet sich mit einem anderen SSH-Fingerabdruck als beim letzten Mal."""

    def __init__(self, text, host, known_hosts):
        super().__init__(text)
        self.host, self.known_hosts = host, known_hosts


def fingerabdruck_vergessen(host, known_hosts=None):
    """Entfernt den gemerkten Fingerabdruck eines Servers (nach einer Neuinstallation)."""
    datei = Path(known_hosts) if known_hosts else daten_ordner() / "known_hosts"
    if not datei.exists():
        return
    namen = {host, f"[{host}]"}
    behalten = [z for z in datei.read_text(encoding="utf-8").splitlines()
                if not ({n.split("]:")[0] + ("]" if n.startswith("[") else "") for n in z.split(" ", 1)[0].split(",")}
                        & namen)]
    datei.write_text("\n".join(behalten) + ("\n" if behalten else ""), encoding="utf-8")


# ================================================================================================ SSH
class Verbindung:
    """SSH-Verbindung zu einem Server (paramiko). Mit `with` benutzen."""

    def __init__(self, host, passwort=None, benutzer="root", schluessel_datei=None, port=22, known_hosts=None):
        self.host, self.passwort, self.benutzer = host.strip(), passwort, (benutzer or "root").strip()
        self.schluessel_datei, self.port = schluessel_datei, int(port or 22)
        self.known_hosts = Path(known_hosts) if known_hosts else daten_ordner() / "known_hosts"
        self.client = None

    def __enter__(self):
        import paramiko

        class Merken(paramiko.MissingHostKeyPolicy):
            """Neuer Server: Fingerabdruck merken. Geänderter Fingerabdruck: paramiko bricht selbst ab."""

            def missing_host_key(self, client, hostname, key):
                client.get_host_keys().add(hostname, key.get_name(), key)

        self.client = paramiko.SSHClient()
        self.known_hosts.parent.mkdir(parents=True, exist_ok=True)
        self.known_hosts.touch(exist_ok=True)
        self.client.load_host_keys(str(self.known_hosts))
        self.client.set_missing_host_key_policy(Merken())
        try:
            self.client.connect(self.host, port=self.port, username=self.benutzer, password=self.passwort or None,
                                key_filename=self.schluessel_datei or None, timeout=20, banner_timeout=30,
                                auth_timeout=30, look_for_keys=not self.passwort, allow_agent=not self.passwort)
        except paramiko.BadHostKeyException as e:
            raise FingerabdruckFehler(
                f"ACHTUNG: Der Server {self.host} meldet sich mit einem anderen Fingerabdruck als beim letzten Mal.\n\n"
                f"Das ist normal, wenn Sie den Server neu installiert haben (z. B. im IONOS-Kundenbereich). "
                f"Andernfalls nicht fortfahren – dann könnte sich jemand dazwischengeschaltet haben.",
                self.host, self.known_hosts) from e
        except paramiko.AuthenticationException as e:
            raise Fehler(f"Anmeldung an {self.host} abgelehnt – Benutzer oder Passwort falsch.") from e
        except (OSError, paramiko.SSHException) as e:
            raise Fehler(f"Keine Verbindung zu {self.host}: {e}. IP-Adresse richtig? Server eingeschaltet? "
                         f"Port 22 in der IONOS-Firewall offen?") from e
        self.client.save_host_keys(str(self.known_hosts))
        return self

    def __exit__(self, *a):
        if self.client:
            self.client.close()

    def ausfuehren(self, befehl, ausgabe=None, eingabe=None, timeout=3600, pruefen=True):
        """Führt einen Befehl als root aus und liefert die Ausgabe Zeile für Zeile an `ausgabe` (Funktion)."""
        if self.benutzer != "root":
            befehl = f"sudo -S -p '' bash -c {shlex.quote(befehl)}"
            eingabe = (self.passwort or "") + "\n" + (eingabe or "")
        kanal = self.client.get_transport().open_session(timeout=30)
        kanal.settimeout(timeout)
        kanal.set_combine_stderr(True)
        kanal.exec_command(befehl)
        if eingabe:
            kanal.sendall(eingabe.encode())
        kanal.shutdown_write()
        puffer, gesamt = b"", []
        while True:
            stueck = kanal.recv(4096)
            if not stueck:
                break
            puffer += stueck
            *zeilen, puffer = puffer.split(b"\n")
            for z in zeilen:
                text = ANSI.sub("", z.decode("utf-8", "replace")).rstrip("\r")
                gesamt.append(text)
                if ausgabe:
                    ausgabe(text)
        if puffer:
            text = ANSI.sub("", puffer.decode("utf-8", "replace"))
            gesamt.append(text)
            if ausgabe:
                ausgabe(text)
        code = kanal.recv_exit_status()
        if pruefen and code != 0:
            letzte = [z.strip() for z in gesamt if z.strip() and not set(z.strip()) <= set(".=-")][-6:]
            raise Fehler(f"Auf {self.host} ist ein Schritt fehlgeschlagen (Rückgabewert {code}). Letzte Meldungen:\n\n"
                         + "\n".join(letzte))
        return code, "\n".join(gesamt)

    def datei_lesen(self, pfad):
        return self.ausfuehren(f"cat {shlex.quote(pfad)}")[1]

    def datei_schreiben(self, pfad, inhalt, rechte="600"):
        ziel = shlex.quote(pfad)
        self.ausfuehren(f"umask 077; cat > {ziel}.neu && chmod {rechte} {ziel}.neu && mv {ziel}.neu {ziel}",
                        eingabe=inhalt)


# ================================================================================================ .env
def env_setzen(text, werte):
    """Setzt Werte in einer .env-Datei (vorhandene Zeilen ersetzen, neue anhängen)."""
    zeilen = text.splitlines()
    for name, wert in werte.items():
        if wert is None:
            continue
        wert = str(wert).replace("\n", " ").strip()
        neu = f"{name}={wert}"
        for i, z in enumerate(zeilen):
            if z.startswith(f"{name}="):
                zeilen[i] = neu
                break
        else:
            zeilen.append(neu)
    return "\n".join(zeilen) + "\n"


def env_lesen(text, name):
    for z in text.splitlines():
        if z.startswith(f"{name}="):
            return z.split("=", 1)[1].strip()
    return ""


# ================================================================================================ Plattform
def zugang_auslesen(ausgabe):
    """Adresse, Benutzer und Erstpasswort aus der Ausgabe des Einrichtungsskripts."""
    url = re.search(r"Plattform:\s+(https://\S+)", ausgabe)
    benutzer = re.search(r"^\s*Benutzer:\s*(\S+)", ausgabe, re.M)
    passwort = re.search(r"^\s*Passwort:\s*(\S+)", ausgabe, re.M)
    return {"url": url.group(1) if url else None, "benutzer": benutzer.group(1) if benutzer else None,
            "passwort": passwort.group(1) if passwort else None}


def plattform_einrichten(v, adresse="", warn_email="", ausgabe=None, skript_pfad=None, zusatz=None):
    """Richtet die Plattform auf dem Server ein (oder aktualisiert sie). Rückgabe: Zugang + Hauptschlüssel."""
    umgebung = {"NICHT_INTERAKTIV": "1", "PLATTFORM_DOMAIN": adresse.strip(), "WARN_EMPFAENGER": warn_email.strip(),
                "STAND": STAND}
    umgebung.update(zusatz or {})
    if not (umgebung.get("TROTZ_BUCHHALTUNG") or umgebung.get("NEBEN_BUCHHALTUNG")):
        _, buchhaltung = v.ausfuehren("test -d /opt/buchhaltung && echo ja || echo nein", pruefen=False)
        if buchhaltung.strip().endswith("ja"):
            _, env = v.ausfuehren(f"cat {ZIEL}/.env 2>/dev/null", pruefen=False)
            profile = env_lesen(env, "COMPOSE_PROFILES")
            if env_lesen(env, "PLATTFORM_DOMAIN") and "COMPOSE_PROFILES=" in env and "caddy" not in profile.split(","):
                umgebung["NEBEN_BUCHHALTUNG"] = "1"     # läuft schon neben der Buchhaltung → einfach aktualisieren
            else:
                raise BuchhaltungGefunden(
                    f"Auf {v.host} läuft bereits die Buchhaltung. Die Plattform kann dort einfach mitlaufen – "
                    "ohne zusätzlichen Server und ohne Mehrkosten. Die Buchhaltung bleibt unverändert erreichbar, die "
                    "Plattform bekommt eine eigene Adresse.\n\nEinziger Nachteil: Fällt genau dieser Server aus, "
                    "kann die Plattform darüber keine Warnung schicken. Später lässt sie sich jederzeit auf einen "
                    "eigenen Server umziehen.")
    env_teil = " ".join(f"{k}={shlex.quote(w)}" for k, w in umgebung.items() if w)
    if skript_pfad:
        holen = ""
        skript = shlex.quote(skript_pfad)
    else:
        holen = f"curl -fsSL {REPO_ROH}/skripte/plattform-einrichten.sh -o /root/plattform-einrichten.sh && "
        skript = "/root/plattform-einrichten.sh"
    _, text = v.ausfuehren(f"{holen}{env_teil} bash {skript}", ausgabe=ausgabe)
    zugang = zugang_auslesen(text)
    env = v.datei_lesen(f"{ZIEL}/.env")
    zugang["hauptschluessel"] = env_lesen(env, "PLATTFORM_SCHLUESSEL")
    zugang["domain"] = env_lesen(env, "PLATTFORM_DOMAIN")
    zugang["beszel_benutzer"] = env_lesen(env, "BESZEL_BENUTZER")
    zugang["beszel_passwort"] = env_lesen(env, "BESZEL_PASSWORT")
    if not zugang["url"] and zugang["domain"]:
        zugang["url"] = f"https://{zugang['domain']}"
    return zugang


def einstellungen_eintragen(v, werte, ausgabe=None):
    """Trägt Einstellungen (z. B. SMTP_*, BESZEL_*) in .env ein und startet die Plattform neu."""
    werte = {k: w for k, w in werte.items() if w not in (None, "")}
    if not werte:
        return
    plattform_adresse(v)   # klare Meldung, falls die Plattform noch nicht eingerichtet ist
    env = v.datei_lesen(f"{ZIEL}/.env")
    v.datei_schreiben(f"{ZIEL}/.env", env_setzen(env, werte))
    v.ausfuehren(f"cd {ZIEL} && docker compose up -d", ausgabe=ausgabe)


def test_email(v, ausgabe=None):
    plattform_adresse(v)
    code, text = v.ausfuehren(f"{DC} exec -T plattform python -m plattform.cli test-email", ausgabe=ausgabe,
                              pruefen=False)
    return code == 0, text


def plattform_adresse(v):
    _, env = v.ausfuehren(f"cat {ZIEL}/.env 2>/dev/null", pruefen=False)
    domain = env_lesen(env, "PLATTFORM_DOMAIN")
    if not domain:
        raise Fehler("Auf dem Plattform-Server ist die Plattform noch nicht eingerichtet. Bitte zuerst Schritt 1 „Plattform einrichten“ ausführen (oder oben die IP-Adresse prüfen).")
    return f"https://{domain}"


def einmalcode_erzeugen(v, name):
    _, text = v.ausfuehren(f"{DC} exec -T plattform python -m plattform.cli code {shlex.quote(name)}")
    code = text.strip().splitlines()[-1].strip() if text.strip() else ""
    if not re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", code):
        raise Fehler(f"Einmal-Code konnte nicht erzeugt werden: {text[-300:]}")
    return code


# ================================================================================================ Kunde
def kunde_verbinden(plattform_v, kunde_v, name, ausgabe=None, zusatz=None):
    """Erzeugt auf der Plattform einen Einmal-Code und installiert damit den Agenten auf dem Kundenserver."""
    sag = ausgabe or (lambda t: None)
    url = plattform_adresse(plattform_v)
    sag(f"Plattform: {url}")
    _, vorhanden = kunde_v.ausfuehren("test -d /opt/buchhaltung && echo ja || echo nein", pruefen=False)
    if vorhanden.strip().endswith("nein"):
        sag("Hinweis: Auf dem Kundenserver fehlt /opt/buchhaltung – ist die Buchhaltung dort eingerichtet?")
    _, verbunden = kunde_v.ausfuehren("test -f /etc/plattform-agent/agent.conf && echo ja || echo nein",
                                      pruefen=False)
    if verbunden.strip().endswith("ja") and not (zusatz or {}).get("NEU_VERBINDEN"):
        sag("Der Server ist schon verbunden – der Agent wird nur aktualisiert.")
        code = ""
    else:
        code = einmalcode_erzeugen(plattform_v, name)
        sag(f"Einmal-Code für „{name}“ erzeugt.")
    env_teil = " ".join(f"{k}={shlex.quote(w)}" for k, w in (zusatz or {}).items())
    kunde_v.ausfuehren(f"curl -fsSL {url}/agent/installieren.sh | {env_teil} bash -s -- {code}".rstrip(), ausgabe=ausgabe)
    return url


# ================================================================================================ Merkliste
def merkliste_laden():
    try:
        return json.loads((daten_ordner() / "einstellungen.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def merkliste_speichern(daten):
    """Speichert nur Adressen und Namen – niemals Passwörter."""
    erlaubt = {k: daten.get(k) for k in ("plattform_ip", "plattform_benutzer", "adresse", "warn_email", "kunden",
                                          "plattform_url", "plattform_eingerichtet", "email_eingerichtet",
                                          "beszel_eingerichtet")}
    (daten_ordner() / "einstellungen.json").write_text(json.dumps(erlaubt, ensure_ascii=False, indent=2),
                                                      encoding="utf-8")
