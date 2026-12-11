"""Ersatz für die Buchhaltung: beantwortet nur GET /version wie das echte Programm."""
import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GESTARTET = datetime.now().isoformat(timespec="seconds")


class Antwort(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/version":
            self.send_error(404)
            return
        version = (Path("/daten/.version").read_text().strip() if Path("/daten/.version").exists() else "1.0.0")
        koerper = json.dumps({"version": version, "gestartet": GESTARTET}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(koerper)


ThreadingHTTPServer(("0.0.0.0", 5000), Antwort).serve_forever()
