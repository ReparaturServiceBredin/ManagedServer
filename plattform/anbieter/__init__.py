"""Schnittstelle für Server-Anbieter (vorbereitet, noch nicht genutzt).

Heute werden Server bei IONOS von Hand gebucht und mit dem Einrichtungsskript der Buchhaltung eingerichtet; die
Plattform merkt sich nur den Anbieter je Server (Spalte `server.anbieter`, Standard „ionos“).

Spätere Erweiterung (z. B. mit Terraform): je Anbieter eine Klasse mit dieser Schnittstelle. Die Plattform ruft sie
auf, um einen neuen Server zu bestellen; der Server erhält über cloud-init das Einrichtungsskript der Buchhaltung
und den Agent-Befehl mit einem Einmal-Code – genau wie bei der Aufnahme von Hand.
"""


class Anbieter:
    name = "unbekannt"

    def server_anlegen(self, name: str, region: str, groesse: str, cloud_init: str) -> dict:
        """Bestellt einen Server; Rückgabe z. B. {"id": …, "ip": …}. (Noch nicht umgesetzt.)"""
        raise NotImplementedError

    def server_loeschen(self, anbieter_id: str) -> None:
        raise NotImplementedError


class Ionos(Anbieter):
    """IONOS VPS – derzeit manuelle Buchung im IONOS-Kundenbereich (siehe EINRICHTUNG.md)."""
    name = "ionos"


ANBIETER = {"ionos": Ionos}
