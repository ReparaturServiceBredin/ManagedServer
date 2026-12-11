"""Automatische Verbindung zu Beszel (Konto aus .env → Schlüssel + Universal-Token)."""
from plattform import beszel, db


class FalschesBeszel:
    def __init__(self, token_aktiv=False):
        self.aufrufe, self.token_aktiv = [], token_aktiv

    def __call__(self, url, daten=None, token=None, timeout=8):
        self.aufrufe.append((url, daten, token))
        if url.endswith("/auth-with-password"):
            if daten["password"] != "richtig":
                raise RuntimeError("400")
            return {"token": "jwt"}
        assert token == "jwt"
        if url.endswith("/getkey"):
            return {"key": "ssh-ed25519 AAAA", "v": "0.18"}
        if "enable=1" in url:
            assert "permanent=1" in url
            return {"token": "neu-123", "active": True, "permanent": True}
        if self.token_aktiv:
            return {"token": "alt-999", "active": True, "permanent": True}
        return {"token": "zufall", "active": False, "permanent": False}


CFG = {"BESZEL_URL": "https://beszel.test", "BESZEL_BENUTZER": "admin@verwaltung.local", "BESZEL_PASSWORT": "richtig",
       "BESZEL_INTERN": "http://beszel:8090"}


def test_holt_und_speichert(con):
    f = FalschesBeszel()
    assert beszel.einstellungen(con, CFG, anfrage=f) == ("ssh-ed25519 AAAA", "neu-123")
    assert db.einstellung(con, "beszel_token") == "neu-123"
    # danach aus dem Speicher, ohne erneute Anfrage
    anzahl = len(f.aufrufe)
    assert beszel.einstellungen(con, CFG, anfrage=f) == ("ssh-ed25519 AAAA", "neu-123")
    assert len(f.aufrufe) == anzahl


def test_vorhandener_dauerhafter_token_wird_nicht_ersetzt(con):
    f = FalschesBeszel(token_aktiv=True)
    assert beszel.einstellungen(con, CFG, anfrage=f)[1] == "alt-999"
    assert not any("enable=1" in u for u, _, _ in f.aufrufe)


def test_fehler_und_manuelle_werte(con):
    assert beszel.einstellungen(con, dict(CFG, BESZEL_PASSWORT="falsch"), anfrage=FalschesBeszel()) is None
    assert beszel.einstellungen(con, dict(CFG, BESZEL_BENUTZER=""), anfrage=FalschesBeszel()) is None
    assert beszel.einstellungen(con, dict(CFG, BESZEL_URL=""), anfrage=FalschesBeszel()) is None
    hand = dict(CFG, BESZEL_SCHLUESSEL="ssh-ed25519 HAND", BESZEL_TOKEN="hand")
    assert beszel.einstellungen(con, hand, anfrage=None) == ("ssh-ed25519 HAND", "hand")


def test_agent_bekommt_gespeicherte_werte(app, con, client):
    from conftest import server_aufnehmen
    with db.Transaktion(con):
        db.einstellung_setzen(con, "beszel_schluessel", "ssh-ed25519 GESPEICHERT")
        db.einstellung_setzen(con, "beszel_token", "tok")
    app.config["BESZEL_URL"] = "https://beszel.test"
    sim, antwort = server_aufnehmen(client, con)
    assert antwort["beszel"] == {"hub_url": "https://beszel.test", "schluessel": "ssh-ed25519 GESPEICHERT",
                                 "token": "tok"}
