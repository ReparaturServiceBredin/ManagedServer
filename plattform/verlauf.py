"""Verlauf der Messwerte (CPU, Arbeitsspeicher, Festplatte, Netzwerk) – direkt in der Plattform, ohne Zusatzdienst.

Gespeichert wird je Server und Minute ein Messpunkt (3 Tage aufbewahrt) und je Stunde eine Zusammenfassung
(Durchschnitt und Höchstwert, 90 Tage). Bei 20 Servern sind das rund 90 000 kleine Zeilen – für SQLite wenig.
Die Diagramme werden auf dem Server als SVG erzeugt (kein JavaScript nötig).
"""
from datetime import timedelta
from html import escape

from . import db
from .formate import _dt

ZEITRAEUME = {
    "6h": {"titel": "6 Stunden", "dauer": timedelta(hours=6), "schritt": timedelta(minutes=2)},
    "24h": {"titel": "24 Stunden", "dauer": timedelta(hours=24), "schritt": timedelta(minutes=5)},
    "7t": {"titel": "7 Tage", "dauer": timedelta(days=7), "schritt": timedelta(hours=1)},
    "30t": {"titel": "30 Tage", "dauer": timedelta(days=30), "schritt": timedelta(hours=4)},
}


def _zahl(w):
    return float(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else None


def speichern(con, server_id, jetzt, bericht, rx, tx):
    """Einen Messpunkt ablegen (innerhalb einer laufenden Transaktion aufrufen)."""
    anteil = lambda a, g: (100.0 * a / g) if _zahl(a) is not None and _zahl(g) else None  # noqa: E731
    cpu = _zahl(bericht.get("cpu_prozent"))
    ram = anteil(bericht.get("ram_belegt"), bericht.get("ram_gesamt"))
    platte = anteil(bericht.get("platte_belegt"), bericht.get("platte_gesamt"))
    last = bericht.get("last")
    last = _zahl(last[0]) if isinstance(last, list) and last else _zahl(last)
    minute = jetzt.strftime("%Y-%m-%dT%H:%M")
    neu = con.execute("INSERT OR IGNORE INTO messwerte (server_id, minute, cpu, ram, platte, rx, tx, last) "
                      "VALUES (?,?,?,?,?,?,?,?)", (server_id, minute, cpu, ram, platte, rx, tx, last)).rowcount
    if not neu:     # zwei Berichte in derselben Minute: nur den ersten zählen
        return
    con.execute(
        "INSERT INTO messwerte_stunde (server_id, stunde, anzahl, cpu_summe, cpu_max, ram_summe, ram_max, platte_max, "
        "rx_summe, tx_summe) VALUES (?,?,1,?,?,?,?,?,?,?) ON CONFLICT(server_id, stunde) DO UPDATE SET "
        "anzahl=anzahl+1, cpu_summe=cpu_summe+excluded.cpu_summe, cpu_max=MAX(COALESCE(cpu_max,0), "
        "COALESCE(excluded.cpu_max,0)), ram_summe=ram_summe+excluded.ram_summe, ram_max=MAX(COALESCE(ram_max,0), "
        "COALESCE(excluded.ram_max,0)), platte_max=COALESCE(excluded.platte_max, platte_max), "
        "rx_summe=rx_summe+excluded.rx_summe, tx_summe=tx_summe+excluded.tx_summe",
        (server_id, jetzt.strftime("%Y-%m-%dT%H"), cpu or 0, cpu, ram or 0, ram, platte, rx or 0, tx or 0))


def aufraeumen(con, jetzt):
    con.execute("DELETE FROM messwerte WHERE minute<?", ((jetzt - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"),))
    con.execute("DELETE FROM messwerte_stunde WHERE stunde<?", ((jetzt - timedelta(days=90)).strftime("%Y-%m-%dT%H"),))


def abfragen(con, server_id, zeitraum="24h", jetzt=None):
    """Liste von Punkten {zeit, cpu, cpu_max, ram, platte, rx, tx} für den Zeitraum, gleichmäßig in Schritte geteilt."""
    z = ZEITRAEUME.get(zeitraum) or ZEITRAEUME["24h"]
    jetzt = jetzt or db.jetzt()
    beginn = jetzt - z["dauer"]
    schritt = z["schritt"].total_seconds()
    eimer = {}
    if z["dauer"] <= timedelta(days=2):
        zeilen = con.execute("SELECT minute, cpu, ram, platte, rx, tx FROM messwerte WHERE server_id=? AND minute>=? "
                             "ORDER BY minute", (server_id, beginn.strftime("%Y-%m-%dT%H:%M"))).fetchall()
        quelle = ((db.zeit(r["minute"] + ":00+00:00"), r["cpu"], r["cpu"], r["ram"], r["platte"], r["rx"], r["tx"], 1)
                  for r in zeilen)
    else:
        zeilen = con.execute("SELECT * FROM messwerte_stunde WHERE server_id=? AND stunde>=? ORDER BY stunde",
                             (server_id, beginn.strftime("%Y-%m-%dT%H"))).fetchall()
        quelle = ((db.zeit(r["stunde"] + ":30:00+00:00"), r["cpu_summe"] / r["anzahl"], r["cpu_max"],
                   r["ram_summe"] / r["anzahl"], r["platte_max"], r["rx_summe"] / r["anzahl"],
                   r["tx_summe"] / r["anzahl"], r["anzahl"]) for r in zeilen if r["anzahl"])
    for zeit, cpu, cpu_max, ram, platte, rx, tx, n in quelle:
        if zeit is None:
            continue
        i = int((zeit - beginn).total_seconds() // schritt)
        e = eimer.setdefault(i, {"n": 0, "cpu": 0.0, "cpu_max": None, "ram": 0.0, "platte": None, "rx": 0.0, "tx": 0.0,
                                 "werte": 0})
        e["werte"] += 1
        for name, wert in (("cpu", cpu), ("ram", ram), ("rx", rx), ("tx", tx)):
            e[name] += wert or 0
        hoechste = [v for v in (e["cpu_max"], cpu_max, cpu) if v is not None]
        e["cpu_max"] = max(hoechste) if hoechste else None
        if platte is not None:
            e["platte"] = platte
    punkte = []
    for i in range(int(z["dauer"].total_seconds() // schritt) + 1):
        e = eimer.get(i)
        zeit = beginn + timedelta(seconds=(i + 0.5) * schritt)
        if not e:
            punkte.append({"zeit": zeit, "leer": True})
            continue
        n = e["werte"]
        punkte.append({"zeit": zeit, "leer": False, "cpu": e["cpu"] / n, "cpu_max": e["cpu_max"], "ram": e["ram"] / n,
                       "platte": e["platte"], "rx": e["rx"] / n, "tx": e["tx"] / n})
    return punkte


# ------------------------------------------------------------------------------------------------ Darstellung
def _rate(b):
    for einheit, teiler in (("MB/s", 1e6), ("KB/s", 1e3)):
        if b >= teiler:
            return f"{b / teiler:.1f} {einheit}".replace(".", ",")
    return f"{b:.0f} B/s"


def _prozent(w):
    return f"{w:.0f} %"


def _pfad(punkte, wert, x, y):
    """SVG-Pfad; Lücken (keine Daten) unterbrechen die Linie."""
    teile, offen = [], False
    for i, p in enumerate(punkte):
        v = None if p["leer"] else p.get(wert)
        if v is None:
            offen = False
            continue
        teile.append(f"{'L' if offen else 'M'}{x(i):.1f},{y(v):.1f}")
        offen = True
    return " ".join(teile)


def _flaeche(punkte, wert, x, y, boden):
    stuecke, aktuell = [], []
    for i, p in enumerate(punkte):
        v = None if p["leer"] else p.get(wert)
        if v is None:
            if aktuell:
                stuecke.append(aktuell)
            aktuell = []
            continue
        aktuell.append((x(i), y(v)))
    if aktuell:
        stuecke.append(aktuell)
    pfade = []
    for s in stuecke:
        if len(s) < 2:
            continue
        pfade.append(f"M{s[0][0]:.1f},{boden} " + " ".join(f"L{a:.1f},{b:.1f}" for a, b in s)
                     + f" L{s[-1][0]:.1f},{boden} Z")
    return " ".join(pfade)


def diagramm(punkte, reihen, titel, prozent=True, grenze=None, zeitraum="24h"):
    """Liniendiagramm als SVG. reihen: [(schluessel, klasse, bezeichnung)]."""
    breite, hoehe, unten, oben = 640, 170, 22, 8
    links = 46 if prozent else 70
    innen_b, innen_h = breite - links - 8, hoehe - unten - oben
    werte = [p[k] for p in punkte if not p["leer"] for k, _, _ in reihen if p.get(k) is not None]
    if prozent:
        hoechst = 100.0
    else:
        hoechst = max(werte or [0]) * 1.15 or 1.0
        stufe = 10 ** max(0, len(str(int(hoechst))) - 1)
        hoechst = max(stufe, -(-hoechst // stufe) * stufe)
    n = max(1, len(punkte) - 1)
    x = lambda i: links + innen_b * i / n  # noqa: E731
    y = lambda v: oben + innen_h * (1 - min(max(v, 0), hoechst) / hoechst)  # noqa: E731
    fmt = _prozent if prozent else _rate
    t = [f'<svg class="verlauf" viewBox="0 0 {breite} {hoehe}" role="img" aria-label="{escape(titel)}" '
         f'xmlns="http://www.w3.org/2000/svg">']
    for anteil in (0, .25, .5, .75, 1):
        yy = oben + innen_h * (1 - anteil)
        t.append(f'<line class="gitter" x1="{links}" x2="{breite - 8}" y1="{yy:.1f}" y2="{yy:.1f}"/>')
        t.append(f'<text class="achse" x="{links - 6}" y="{yy + 4:.1f}" text-anchor="end">{fmt(hoechst * anteil)}</text>')
    if grenze is not None and prozent:
        t.append(f'<line class="grenze" x1="{links}" x2="{breite - 8}" y1="{y(grenze):.1f}" y2="{y(grenze):.1f}"/>')
    # Zeitachse: 5 Beschriftungen
    for j in range(5):
        i = round(j * (len(punkte) - 1) / 4)
        zeit = _dt(punkte[i]["zeit"])
        text = zeit.strftime("%H:%M") if zeitraum in ("6h", "24h") else zeit.strftime("%d.%m.")
        anker = "start" if j == 0 else "end" if j == 4 else "middle"
        t.append(f'<text class="achse" x="{x(i):.1f}" y="{hoehe - 5}" text-anchor="{anker}">{text}</text>')
    for k, klasse, _ in reihen:
        flaeche = _flaeche(punkte, k, x, y, oben + innen_h)
        if flaeche:
            t.append(f'<path class="flaeche {klasse}" d="{flaeche}"/>')
        t.append(f'<path class="linie {klasse}" d="{_pfad(punkte, k, x, y)}"/>')
    # unsichtbare Streifen mit Werten zum Überfahren mit der Maus
    breite_streifen = innen_b / n
    for i, p in enumerate(punkte):
        if p["leer"]:
            continue
        zeit = _dt(p["zeit"]).strftime("%d.%m. %H:%M")
        werte_text = ", ".join(f"{b}: {fmt(p[k])}" for k, _, b in reihen if p.get(k) is not None)
        t.append(f'<rect class="treffer" x="{x(i) - breite_streifen / 2:.1f}" y="{oben}" width="{breite_streifen:.1f}" '
                 f'height="{innen_h}"><title>{zeit} – {escape(werte_text)}</title></rect>')
    t.append("</svg>")
    return "".join(t)


def diagramme(con, server_id, zeitraum="24h", platte_grenze=None):
    punkte = abfragen(con, server_id, zeitraum)
    if not any(not p["leer"] for p in punkte):
        return None
    lang = zeitraum not in ("6h", "24h")
    cpu_reihen = [("cpu", "blau", "Durchschnitt")] + ([("cpu_max", "hell", "Spitze")] if lang else [])
    return [
        {"titel": "CPU", "svg": diagramm(punkte, cpu_reihen, "CPU", zeitraum=zeitraum)},
        {"titel": "Arbeitsspeicher", "svg": diagramm(punkte, [("ram", "lila", "belegt")], "Arbeitsspeicher",
                                                     zeitraum=zeitraum)},
        {"titel": "Festplatte", "svg": diagramm(punkte, [("platte", "orange", "belegt")], "Festplatte",
                                                grenze=platte_grenze, zeitraum=zeitraum)},
        {"titel": "Netzwerk", "svg": diagramm(punkte, [("rx", "gruen", "empfangen ↓"), ("tx", "blau", "gesendet ↑")],
                                              "Netzwerk", prozent=False, zeitraum=zeitraum)},
    ]


def sparkline(con, server_id, jetzt=None):
    """Kleine CPU-Linie der letzten 6 Stunden für die Übersicht."""
    punkte = abfragen(con, server_id, "6h", jetzt)
    if sum(1 for p in punkte if not p["leer"]) < 2:
        return ""
    breite, hoehe = 90, 22
    n = max(1, len(punkte) - 1)
    pfad = _pfad(punkte, "cpu", lambda i: breite * i / n, lambda v: 2 + (hoehe - 4) * (1 - min(v, 100) / 100))
    return (f'<svg class="sparkline" viewBox="0 0 {breite} {hoehe}" xmlns="http://www.w3.org/2000/svg">'
            f'<title>CPU der letzten 6 Stunden</title><path d="{pfad}"/></svg>')
