"""Der echte Agent (Klasse Agent) spricht mit der echten Plattform – nur HTTPS ist durch den Testclient ersetzt."""
import json
import secrets
import time

from conftest import agent, csrf, server_aufnehmen


class ClientPlattform(agent.Plattform):
    def __init__(self, client, server_id, geheimnis):
        super().__init__("https://verwaltung.test", server_id, geheimnis)
        self.client = client

    def anfrage(self, pfad, daten=None):
        koerper = json.dumps(daten or {}, separators=(",", ":")).encode()
        zeit, nonce = str(int(time.time())), secrets.token_hex(16)
        r = self.client.post(pfad, data=koerper, content_type="application/json", headers={
            "X-Server-Id": str(self.server_id), "X-Zeit": zeit, "X-Nonce": nonce,
            "X-Signatur": agent.anfrage_signieren(self.geheimnis, "POST", pfad, zeit, nonce, koerper)})
        assert r.status_code == 200, r.data
        assert agent.antwort_signatur(self.geheimnis, nonce, r.data) == r.headers["X-Signatur"]
        return json.loads(r.data)


def _fake_system(tmp_path):
    proc = tmp_path / "proc"
    (proc / "net").mkdir(parents=True)
    (proc / "stat").write_text("cpu  100 0 100 800 0 0 0 0 0 0\n")
    (proc / "meminfo").write_text("MemTotal:  1000 kB\nMemAvailable:  400 kB\n")
    (proc / "uptime").write_text("100.0 1\n")
    (proc / "net" / "dev").write_text("a\nb\n  eth0: 1000 5 0 0 0 0 0 0 2000 5 0 0 0 0 0 0\n")
    bh = tmp_path / "bh"
    (bh / "daten" / "backups").mkdir(parents=True)
    (bh / ".installierte_version").write_text("v1.0.0")
    log = tmp_path / "zugriffe.log"
    log.write_text(json.dumps({"ts": time.time(), "status": 200,
                               "request": {"uri": "/", "headers": {"User-Agent": ["Mozilla/5.0"]}}}) + "\n")
    return {"proc": str(proc), "wurzel": str(tmp_path), "buchhaltung": str(bh), "caddy_log": str(log),
            "zustand": str(tmp_path / "zustand.json"), "caddyfile": str(tmp_path / "Caddyfile"),
            "sicherungen_update": str(tmp_path / "s"), "neustart_noetig": str(tmp_path / "rr")}


def test_agent_bericht_und_aktion(angemeldet, con, tmp_path, monkeypatch):
    sim, d = server_aufnehmen(angemeldet, con)
    monkeypatch.setattr(agent, "apt_status", lambda: (4, 2))
    monkeypatch.setattr(agent, "container_status", lambda: ("running", "healthy"))
    monkeypatch.setattr(agent, "update_dienst_status", lambda: None)
    monkeypatch.setattr(agent, "buchhaltung_version_abfragen", lambda url=None: (True, "1.0.0", "x"))
    ausgefuehrt = []
    monkeypatch.setattr(agent, "aktion_ausfuehren",
                        lambda aktion, pfade, auftrag_id=None: ausgefuehrt.append(aktion) or (True, "Sicherung erstellt", None))
    a = agent.Agent({"plattform_url": "https://verwaltung.test", "server_id": d["server_id"],
                     "geheimnis": d["geheimnis"], "pfade": _fake_system(tmp_path)})
    a.plattform = ClientPlattform(angemeldet, d["server_id"], d["geheimnis"])
    a.bericht_senden()
    s = con.execute("SELECT * FROM server").fetchone()
    b = json.loads(s["bericht"])
    assert b["system"]["updates_ausstehend"] == 4 and b["buchhaltung"]["installiert"] == "v1.0.0"
    assert con.execute("SELECT SUM(seitenaufrufe) FROM zugriffe").fetchone()[0] == 1
    assert a.zustand.daten["geaendert"] == []

    # Aktion in der Oberfläche anfordern → Agent holt ab, führt aus, meldet Ergebnis
    angemeldet.post(f"/server/{d['server_id']}/aktion/sicherung_erstellen", data={"csrf": csrf(angemeldet)})
    a.auftraege_abholen()
    for _ in range(50):
        if con.execute("SELECT status FROM auftraege").fetchone()[0] == "erfolgreich":
            break
        time.sleep(0.05)
    zeile = con.execute("SELECT * FROM auftraege").fetchone()
    assert ausgefuehrt == ["sicherung_erstellen"] and zeile["status"] == "erfolgreich"
    # Derselbe Auftrag wird nie zweimal ausgeführt
    a.auftrag_annehmen({**dict(zeile), "sig": "x"})
    assert ausgefuehrt == ["sicherung_erstellen"]
