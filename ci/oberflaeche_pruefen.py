#!/usr/bin/env python3
"""Ende-zu-Ende-Prüfung der Weboberfläche über HTTPS (nur Standardbibliothek):
Anmeldung mit Passwort + Zwei-Faktor-Einrichtung, Übersicht zeigt den Server, Sicherheits-Kopfzeilen, Sperre.

Aufruf: python3 ci/oberflaeche_pruefen.py https://localhost admin <passwort> <servername>
"""
import base64
import hashlib
import hmac
import http.cookiejar
import re
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def totp(geheimnis):
    schluessel = base64.b32decode(geheimnis + "=" * (-len(geheimnis) % 8))
    h = hmac.new(schluessel, struct.pack(">Q", int(time.time() // 30)), hashlib.sha1).digest()
    o = h[19] & 15
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def main(url, name, passwort, servername):
    krug = http.cookiejar.CookieJar()
    oeffner = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(krug))

    def holen(pfad, daten=None):
        if daten is not None:
            daten = urllib.parse.urlencode(daten).encode()
        try:
            with oeffner.open(url + pfad, data=daten, timeout=30) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), e.headers

    def csrf(html):
        return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    status, html, kopf = holen("/anmelden")
    assert status == 200 and "Anmelden" in html, status
    assert "frame-ancestors 'none'" in kopf["Content-Security-Policy"]
    assert "max-age" in kopf.get("Strict-Transport-Security", ""), "HSTS fehlt"
    status, html, _ = holen("/anmelden", {"name": name, "passwort": passwort, "csrf": csrf(html)})
    assert "Zwei-Faktor-Anmeldung einrichten" in html, html[:500]
    cookie = next(c for c in krug if c.name == "verwaltung")
    assert cookie.secure, "Sitzungs-Cookie muss „Secure“ sein"
    geheimnis = re.search(r'<code class="kopierbar">([A-Z2-7]+)</code>', html).group(1)
    status, html, _ = holen("/anmelden/zweifaktor-einrichten", {"code": totp(geheimnis), "csrf": csrf(html)})
    assert "Übersicht" in html and servername in html, html[:2000]
    print("Anmeldung mit Zwei-Faktor über HTTPS: in Ordnung; Server in der Übersicht sichtbar.")
    server_id = re.search(r'href="/server/(\d+)"', html).group(1)
    status, html, _ = holen(f"/server/{server_id}?zeitraum=6h")
    assert status == 200 and html.count('<svg class="verlauf"') == 4, "Verlauf-Diagramme fehlen"
    print("Verlauf (CPU, Arbeitsspeicher, Festplatte, Netzwerk) auf der Serverseite: in Ordnung.")

    # Sperre: 5 falsche Passwörter für einen anderen (nicht vorhandenen) Namen → weiter 401; für admin → 429
    andere = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    for i in range(6):
        with andere.open(url + "/anmelden", timeout=30) as r:
            token = csrf(r.read().decode())
        try:
            andere.open(url + "/anmelden", data=urllib.parse.urlencode(
                {"name": name, "passwort": "falsch", "csrf": token}).encode(), timeout=30)
        except urllib.error.HTTPError as e:
            letzter = e.code
    assert letzter == 429, letzter
    print("Sperre nach Fehlversuchen: in Ordnung.")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
