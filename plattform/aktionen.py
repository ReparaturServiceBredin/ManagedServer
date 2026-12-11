"""Die feste Liste der Aktionen. Der Agent auf dem Kundenserver kennt dieselbe Liste und führt nichts anderes aus."""

AKTIONEN = {
    "buchhaltung_update": {
        "titel": "Buchhaltung jetzt aktualisieren",
        "knopf": "Update ausführen",
        "erklaerung": "Holt die neueste veröffentlichte Version aus GitHub. Vorher wird automatisch gesichert; startet "
                      "die neue Version nicht, kehrt der Server zur alten Version zurück. Während des Updates ist die "
                      "Buchhaltung 1–3 Minuten nicht erreichbar.",
        "gueltig_minuten": 15,
    },
    "container_neustart": {
        "titel": "Buchhaltung neu starten",
        "knopf": "Neu starten",
        "erklaerung": "Startet das Buchhaltungs-Programm (Docker-Container) neu. Hilft, wenn es hängt. Angemeldete "
                      "Benutzer müssen eventuell neu laden. Dauer etwa 30 Sekunden.",
        "gueltig_minuten": 10,
    },
    "sicherung_erstellen": {
        "titel": "Sicherung erstellen",
        "knopf": "Sicherung erstellen",
        "erklaerung": "Erstellt sofort eine vollständige Sicherung der Buchhaltung auf dem Server "
                      "(/opt/buchhaltung/daten/backups). Das Programm läuft dabei weiter.",
        "gueltig_minuten": 15,
    },
    "passwort_zuruecksetzen": {
        "titel": "Inhaber-Passwort zurücksetzen",
        "knopf": "Neues Passwort erzeugen",
        "erklaerung": "Erzeugt ein neues, zufälliges Passwort für den Inhaber-Zugang. Das alte Passwort gilt danach "
                      "nicht mehr. Das neue Passwort wird Ihnen GENAU EINMAL angezeigt – bitte notieren und dem "
                      "Kunden sicher mitteilen (z. B. telefonisch).",
        "gueltig_minuten": 10,
        "gefaehrlich": True,
    },
    "systemupdates": {
        "titel": "Systemupdates einspielen",
        "knopf": "Systemupdates einspielen",
        "erklaerung": "Spielt alle ausstehenden Ubuntu-Updates ein (apt upgrade). Dauert einige Minuten. Danach kann "
                      "ein Neustart des Servers nötig sein – das wird angezeigt.",
        "gueltig_minuten": 15,
    },
    "server_neustart": {
        "titel": "Server neu starten",
        "knopf": "Server neu starten",
        "erklaerung": "Startet den ganzen Server neu (nach einer Minute). Die Buchhaltung ist dabei etwa 1–3 Minuten "
                      "nicht erreichbar und startet danach automatisch wieder.",
        "gueltig_minuten": 10,
        "gefaehrlich": True,
    },
}

STATUS_TEXT = {
    "wartet": "wartet auf den Server",
    "laeuft": "läuft",
    "erfolgreich": "erfolgreich",
    "fehlgeschlagen": "fehlgeschlagen",
    "abgelaufen": "abgelaufen (Server hat den Auftrag nicht abgeholt)",
    "abgebrochen": "abgebrochen",
}
