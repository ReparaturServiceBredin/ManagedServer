"""Verwaltungsplattform für die Buchhaltungs-Kundenserver."""
import hashlib
import hmac
import os
from datetime import timedelta
from pathlib import Path

from flask import Flask, render_template
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db, formate, konfig

VERSION = "1.0.0"


def create_app(ueberschreiben=None):
    cfg = konfig.laden()
    cfg.update(ueberschreiben or {})
    if len(cfg.get("HAUPTSCHLUESSEL") or "") < 32:
        raise RuntimeError("PLATTFORM_SCHLUESSEL fehlt oder ist zu kurz (mindestens 32 Zeichen, siehe .env.example).")
    Path(cfg["DATEN"]).mkdir(parents=True, exist_ok=True)

    app = Flask(__name__)
    app.config.update(cfg)
    app.config.update(
        DB_PFAD=str(Path(cfg["DATEN"]) / "plattform.db"),
        # Sitzungsschlüssel aus dem Hauptschlüssel abgeleitet (getrennt von den Server-Geheimnissen)
        SECRET_KEY=hmac.new(cfg["HAUPTSCHLUESSEL"].encode(), b"sitzung", hashlib.sha256).hexdigest(),
        SESSION_COOKIE_NAME="verwaltung",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=not cfg.get("TESTING", False) and os.environ.get("UNSICHERE_COOKIES") != "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    # Hinter Caddy: echte Besucher-Adresse und https aus den Weiterleitungs-Kopfzeilen übernehmen
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    db.initialisieren(app.config["DB_PFAD"])
    app.teardown_appcontext(db.schliessen)

    from . import agent_api, auth, views
    app.register_blueprint(auth.bp)
    app.register_blueprint(views.bp)
    app.register_blueprint(agent_api.bp)
    app.before_request(auth.csrf_pruefen)
    app.jinja_env.filters.update(formate.FILTER)
    app.jinja_env.globals.update(csrf_token=auth.csrf_token, angemeldet=auth.angemeldeter_benutzer,
                                 VERSION=VERSION, BESZEL_URL=cfg.get("BESZEL_URL"), im_assistent=views.im_assistent)

    @app.after_request
    def sicherheits_kopfzeilen(antwort):
        antwort.headers.setdefault("Content-Security-Policy",
                                   "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                                   "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        antwort.headers.setdefault("X-Content-Type-Options", "nosniff")
        antwort.headers.setdefault("Referrer-Policy", "no-referrer")
        antwort.headers.setdefault("X-Frame-Options", "DENY")
        if antwort.mimetype == "text/html":
            antwort.headers.setdefault("Cache-Control", "no-store")
        return antwort

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def fehlerseite(e):
        return render_template("fehler.html", fehler=e), e.code

    @app.get("/gesund")
    def gesund():
        return {"ok": True, "version": VERSION}

    return app
