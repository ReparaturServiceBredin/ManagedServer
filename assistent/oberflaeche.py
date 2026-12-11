"""Fenster des Einrichtungs-Assistenten (tkinter, auf Windows ohne Zusatzinstallation)."""
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import VERSION, kern

TITEL = f"Server-Verwaltung – Einrichtungs-Assistent {VERSION}"


class Feld:
    def __init__(self, eltern, zeile, text, breite=40, geheim=False, hinweis="", wert=""):
        ttk.Label(eltern, text=text).grid(row=zeile, column=0, sticky="w", padx=(0, 10), pady=4)
        self.var = tk.StringVar(value=wert or "")
        ttk.Entry(eltern, textvariable=self.var, width=breite, show="•" if geheim else "").grid(
            row=zeile, column=1, sticky="we", pady=4)
        if hinweis:
            ttk.Label(eltern, text=hinweis, foreground="#6b7280").grid(row=zeile, column=2, sticky="w", padx=10)

    def get(self):
        return self.var.get().strip()

    def set(self, wert):
        self.var.set(wert or "")


class Assistent(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITEL)
        self.geometry("1000x760")
        self.minsize(860, 640)
        self.merk = kern.merkliste_laden()
        self.nachrichten = queue.Queue()
        self.beschaeftigt = False
        self.knoepfe = []
        stil = ttk.Style(self)
        try:
            stil.theme_use("vista")
        except tk.TclError:
            pass
        stil.configure("Gross.TButton", font=("Segoe UI", 11, "bold"), padding=8)
        stil.configure("Titel.TLabel", font=("Segoe UI", 13, "bold"))

        oben = ttk.Frame(self, padding=(14, 10))
        oben.pack(fill="x")
        ttk.Label(oben, text="Plattform-Server (Ihr eigener kleiner Server für die Verwaltung)",
                  style="Titel.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        self.p_ip = Feld(oben, 1, "IP-Adresse", wert=self.merk.get("plattform_ip"),
                         hinweis="aus dem IONOS-Kundenbereich")
        self.p_benutzer = Feld(oben, 2, "Benutzer", wert=self.merk.get("plattform_benutzer") or "root")
        self.p_pw = Feld(oben, 3, "Passwort", geheim=True, hinweis="wird nicht gespeichert")
        oben.columnconfigure(1, weight=1)

        reiter = ttk.Notebook(self)
        reiter.pack(fill="x", padx=14, pady=(4, 0))
        reiter.add(self._reiter_plattform(reiter), text="  1. Plattform einrichten  ")
        reiter.add(self._reiter_kunde(reiter), text="  2. Kundenserver verbinden  ")
        reiter.add(self._reiter_einstellungen(reiter), text="  3. E-Mail-Warnungen & Beszel  ")

        unten = ttk.Frame(self, padding=(14, 6, 14, 12))
        unten.pack(fill="both", expand=True)
        ttk.Label(unten, text="Ablauf").pack(anchor="w")
        rahmen = ttk.Frame(unten)
        rahmen.pack(fill="both", expand=True)
        self.log = tk.Text(rahmen, height=14, wrap="word", font=("Consolas", 9), background="#0f1720",
                           foreground="#e5e7eb", insertbackground="#e5e7eb")
        rollen = ttk.Scrollbar(rahmen, command=self.log.yview)
        self.log.configure(yscrollcommand=rollen.set, state="disabled")
        self.log.pack(side="left", fill="both", expand=True)
        rollen.pack(side="right", fill="y")
        self.status = ttk.Label(unten, text="Bereit.")
        self.status.pack(anchor="w", pady=(6, 0))
        self.after(100, self._nachrichten_abholen)

    # ------------------------------------------------------------------------------------------ Reiter
    def _reiter_plattform(self, eltern):
        f = ttk.Frame(eltern, padding=12)
        ttk.Label(f, text="Richtet die Plattform auf dem Plattform-Server ein (Dauer: ca. 5–10 Minuten). Erneut "
                          "ausführen ist gefahrlos und bringt die Plattform auf den neuesten Stand.",
                  wraplength=900).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.adresse = Feld(f, 1, "Adresse (optional)", wert=self.merk.get("adresse"),
                            hinweis="z. B. verwaltung.meine-firma.de – leer = kostenlose sslip.io-Adresse")
        self.warn = Feld(f, 2, "E-Mail für Warnungen", wert=self.merk.get("warn_email"))
        k = ttk.Button(f, text="Plattform einrichten", style="Gross.TButton", command=self.plattform_einrichten)
        k.grid(row=3, column=1, sticky="w", pady=8)
        self.knoepfe.append(k)
        f.columnconfigure(1, weight=1)
        return f

    def _reiter_kunde(self, eltern):
        f = ttk.Frame(eltern, padding=12)
        ttk.Label(f, text="Verbindet einen Kundenserver (mit eingerichteter Buchhaltung) mit der Plattform. Für jeden "
                          "Kunden einmal ausführen. Erneut ausführen aktualisiert den Agenten und rüstet Beszel nach.",
                  wraplength=900).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.k_name = Feld(f, 1, "Name (z. B. Kunde)")
        self.k_ip = Feld(f, 2, "IP-Adresse Kundenserver")
        self.k_benutzer = Feld(f, 3, "Benutzer", wert="root")
        self.k_pw = Feld(f, 4, "Passwort", geheim=True, hinweis="wird nicht gespeichert")
        k = ttk.Button(f, text="Kundenserver verbinden", style="Gross.TButton", command=self.kunde_verbinden)
        k.grid(row=5, column=1, sticky="w", pady=8)
        self.knoepfe.append(k)
        kunden = self.merk.get("kunden") or []
        if kunden:
            ttk.Label(f, text="Schon verbunden: " + ", ".join(f"{x['name']} ({x['ip']})" for x in kunden[-8:]),
                      foreground="#6b7280", wraplength=900).grid(row=6, column=0, columnspan=3, sticky="w")
        f.columnconfigure(1, weight=1)
        return f

    def _reiter_einstellungen(self, eltern):
        f = ttk.Frame(eltern, padding=12)
        ttk.Label(f, text="Postfach für Warn-E-Mails (z. B. IONOS: smtp.ionos.de, Port 587). Leere Felder bleiben "
                          "unverändert.", wraplength=900).grid(row=0, column=0, columnspan=3, sticky="w")
        self.smtp_host = Feld(f, 1, "SMTP-Server", wert="smtp.ionos.de")
        self.smtp_port = Feld(f, 2, "Port", wert="587", hinweis="587 = STARTTLS, 465 = SSL")
        self.smtp_benutzer = Feld(f, 3, "Benutzer (E-Mail-Adresse)")
        self.smtp_pw = Feld(f, 4, "Passwort des Postfachs", geheim=True)
        ttk.Label(f, text="Beszel (Diagramme) – Werte aus Beszel → Einstellungen → Tokens & Fingerprints:",
                  wraplength=900).grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.beszel_key = Feld(f, 6, "Öffentlicher Schlüssel", hinweis="beginnt mit ssh-ed25519")
        self.beszel_token = Feld(f, 7, "Universal-Token")
        zeile = ttk.Frame(f)
        zeile.grid(row=8, column=1, sticky="w", pady=8)
        for text, befehl in (("Speichern", self.einstellungen_speichern), ("Test-E-Mail senden", self.test_email)):
            k = ttk.Button(zeile, text=text, command=befehl)
            k.pack(side="left", padx=(0, 8))
            self.knoepfe.append(k)
        f.columnconfigure(1, weight=1)
        return f

    # ------------------------------------------------------------------------------------------ Hilfen
    def schreiben(self, text):
        self.nachrichten.put(("log", text))

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _nachrichten_abholen(self):
        try:
            while True:
                art, inhalt = self.nachrichten.get_nowait()
                if art == "log":
                    self._log(inhalt)
                elif art == "fertig":
                    self._fertig(*inhalt)
                elif art == "aufruf":
                    inhalt()
        except queue.Empty:
            pass
        self.after(100, self._nachrichten_abholen)

    def _plattform(self):
        if not self.p_ip.get() or not self.p_pw.get():
            raise kern.Fehler("Bitte oben IP-Adresse und Passwort des Plattform-Servers eintragen.")
        return kern.Verbindung(self.p_ip.get(), self.p_pw.get(), self.p_benutzer.get() or "root")

    def _starten(self, titel, arbeit):
        if self.beschaeftigt:
            return
        self.beschaeftigt = True
        for k in self.knoepfe:
            k.state(["disabled"])
        self.status.configure(text=f"{titel} … bitte warten (Fenster nicht schließen).")
        self.schreiben(f"\n===== {titel} =====")

        def laufen():
            try:
                ergebnis = arbeit()
                self.nachrichten.put(("fertig", (titel, None, ergebnis)))
            except kern.BuchhaltungGefunden as e:
                self.nachrichten.put(("fertig", (titel, None, None)))
                self.nachrichten.put(("aufruf", lambda: self._daneben_fragen(e)))
            except kern.FingerabdruckFehler as e:
                self.nachrichten.put(("fertig", (titel, str(e), None)))
                self.nachrichten.put(("aufruf", lambda: self._fingerabdruck_fragen(e)))
            except kern.Fehler as e:
                self.nachrichten.put(("fertig", (titel, str(e), None)))
            except Exception as e:  # noqa: BLE001
                self.nachrichten.put(("fertig", (titel, f"Unerwarteter Fehler: {e}", None)))
        threading.Thread(target=laufen, daemon=True).start()

    def _fertig(self, titel, fehler, ergebnis):
        self.beschaeftigt = False
        for k in self.knoepfe:
            k.state(["!disabled"])
        if fehler:
            self.status.configure(text=f"{titel}: FEHLER")
            self._log(f"FEHLER: {fehler}")
            messagebox.showerror(titel, fehler)
        else:
            self.status.configure(text=f"{titel}: erledigt.")
            if callable(ergebnis):
                ergebnis()

    def _fingerabdruck_fragen(self, fehler):
        if messagebox.askyesno("Server neu installiert?", f"Wurde der Server {fehler.host} neu installiert?\n\n"
                               "„Ja“: Der alte Fingerabdruck wird vergessen. Danach den Knopf erneut drücken."):
            kern.fingerabdruck_vergessen(fehler.host, fehler.known_hosts)
            self.schreiben(f"Fingerabdruck von {fehler.host} vergessen – bitte erneut versuchen.")

    def _merken(self, **werte):
        self.merk.update(werte)
        kern.merkliste_speichern(self.merk)

    # ------------------------------------------------------------------------------------------ Aktionen
    def _daneben_fragen(self, e):
        if messagebox.askyesno("Neben der Buchhaltung einrichten?", str(e)):
            self.plattform_einrichten(neben=True)

    def plattform_einrichten(self, neben=False):
        def arbeit():
            with self._plattform() as v:
                zugang = kern.plattform_einrichten(v, self.adresse.get(), self.warn.get(), ausgabe=self.schreiben,
                                                   zusatz={"NEBEN_BUCHHALTUNG": "1"} if neben else None)
            self._merken(plattform_ip=self.p_ip.get(), plattform_benutzer=self.p_benutzer.get(),
                         adresse=self.adresse.get(), warn_email=self.warn.get())
            return lambda: ZugangsFenster(self, zugang)
        self._starten("Plattform einrichten", arbeit)

    def kunde_verbinden(self):
        name, ip, pw = self.k_name.get(), self.k_ip.get(), self.k_pw.get()
        if not (name and ip and pw):
            messagebox.showwarning("Angaben fehlen", "Bitte Name, IP-Adresse und Passwort des Kundenservers eintragen.")
            return

        def arbeit():
            with self._plattform() as p, kern.Verbindung(ip, pw, self.k_benutzer.get() or "root") as k:
                url = kern.kunde_verbinden(p, k, name, ausgabe=self.schreiben)
            kunden = [x for x in (self.merk.get("kunden") or []) if x.get("ip") != ip] + [{"name": name, "ip": ip}]
            self._merken(plattform_ip=self.p_ip.get(), kunden=kunden)

            def danach():
                self.k_pw.set("")
                if messagebox.askyesno("Verbunden", f"„{name}“ ist verbunden und erscheint in etwa einer Minute in "
                                                    f"der Übersicht.\n\nPlattform jetzt im Browser öffnen?"):
                    webbrowser.open(url)
            return danach
        self._starten(f"Kundenserver „{name}“ verbinden", arbeit)

    def einstellungen_speichern(self):
        werte = {"SMTP_HOST": self.smtp_host.get(), "SMTP_PORT": self.smtp_port.get(),
                 "SMTP_BENUTZER": self.smtp_benutzer.get(), "SMTP_PASSWORT": self.smtp_pw.get(),
                 "BESZEL_SCHLUESSEL": self.beszel_key.get(), "BESZEL_TOKEN": self.beszel_token.get()}
        if self.smtp_benutzer.get():
            werte["SMTP_ABSENDER"] = f"Server-Verwaltung <{self.smtp_benutzer.get()}>"
            werte["SMTP_VERSCHLUESSELUNG"] = "ssl" if self.smtp_port.get() == "465" else "starttls"
        if not self.smtp_pw.get():
            for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_BENUTZER", "SMTP_ABSENDER", "SMTP_VERSCHLUESSELUNG"):
                werte.pop(name, None)      # ohne Passwort nichts am Postfach ändern

        def arbeit():
            with self._plattform() as v:
                kern.einstellungen_eintragen(v, werte, ausgabe=self.schreiben)
            return lambda: (self.smtp_pw.set(""), messagebox.showinfo(
                "Gespeichert", "Einstellungen gespeichert. Mit „Test-E-Mail senden“ prüfen, ob E-Mails ankommen."))
        self._starten("Einstellungen speichern", arbeit)

    def test_email(self):
        def arbeit():
            with self._plattform() as v:
                ok, text = kern.test_email(v, ausgabe=self.schreiben)
            return lambda: (messagebox.showinfo if ok else messagebox.showerror)("Test-E-Mail", text[-500:])
        self._starten("Test-E-Mail senden", arbeit)


class ZugangsFenster(tk.Toplevel):
    """Zeigt Adresse, Benutzer, Erstpasswort und Hauptschlüssel – mit Kopieren und Speichern als Datei."""

    def __init__(self, eltern, zugang):
        super().__init__(eltern)
        self.title("Plattform ist eingerichtet")
        self.zugang = zugang
        self.grab_set()
        f = ttk.Frame(self, padding=18)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Plattform ist eingerichtet", style="Titel.TLabel").grid(row=0, column=0, columnspan=3,
                                                                                   sticky="w", pady=(0, 10))
        zeilen = [("Adresse", zugang.get("url")), ("Benutzer", zugang.get("benutzer") or "admin (schon vorhanden)"),
                  ("Erstpasswort", zugang.get("passwort") or "unverändert (wurde beim ersten Mal angezeigt)"),
                  ("Hauptschlüssel", zugang.get("hauptschluessel"))]
        for i, (name, wert) in enumerate(zeilen, start=1):
            ttk.Label(f, text=name).grid(row=i, column=0, sticky="w", pady=3)
            e = ttk.Entry(f, width=70)
            e.insert(0, wert or "")
            e.configure(state="readonly")
            e.grid(row=i, column=1, sticky="we", pady=3)
            ttk.Button(f, text="Kopieren", command=lambda w=wert: self._kopieren(w)).grid(row=i, column=2, padx=6)
        ttk.Label(f, wraplength=640, text=(
            "WICHTIG: Erstpasswort und Hauptschlüssel jetzt sichern (z. B. im Passwortmanager oder mit „Als Datei "
            "speichern“ an einem sicheren Ort). Das Erstpasswort wird nur dieses eine Mal angezeigt. Ohne den "
            "Hauptschlüssel müssen nach einer Wiederherstellung alle Kundenserver neu verbunden werden.\n\n"
            "Beim ersten Anmelden richten Sie die Zwei-Faktor-Anmeldung mit einer Authenticator-App auf dem Handy "
            "ein (QR-Code scannen).")).grid(row=6, column=0, columnspan=3, sticky="w", pady=12)
        knoepfe = ttk.Frame(f)
        knoepfe.grid(row=7, column=0, columnspan=3, sticky="w")
        ttk.Button(knoepfe, text="Als Datei speichern …", command=self._speichern).pack(side="left", padx=(0, 8))
        ttk.Button(knoepfe, text="Plattform im Browser öffnen", style="Gross.TButton",
                   command=lambda: webbrowser.open(zugang.get("url") or "")).pack(side="left", padx=(0, 8))
        ttk.Button(knoepfe, text="Schließen", command=self.destroy).pack(side="left")

    def _kopieren(self, wert):
        self.clipboard_clear()
        self.clipboard_append(wert or "")

    def _speichern(self):
        pfad = filedialog.asksaveasfilename(parent=self, defaultextension=".txt", initialfile="Server-Verwaltung-Zugang.txt",
                                            filetypes=[("Textdatei", "*.txt")])
        if pfad:
            z = self.zugang
            with open(pfad, "w", encoding="utf-8") as datei:
                datei.write(f"Server-Verwaltung\n\nAdresse:        {z.get('url')}\nBenutzer:       {z.get('benutzer')}\n"
                            f"Erstpasswort:   {z.get('passwort')}\nHauptschlüssel: {z.get('hauptschluessel')}\n\n"
                            "Diese Datei sicher aufbewahren und nicht weitergeben.\n")
            messagebox.showinfo("Gespeichert", f"Gespeichert: {pfad}", parent=self)


def starten():
    Assistent().mainloop()
