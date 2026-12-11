"""Anzeigeformate auf Deutsch (Zeiten in deutscher Zeit, Zahlen mit Komma)."""
import os
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
    ZONE = ZoneInfo(os.environ.get("ZEITZONE", "Europe/Berlin"))
except Exception:  # noqa: BLE001
    ZONE = timezone.utc


def _dt(wert):
    if not wert:
        return None
    if isinstance(wert, datetime):
        dt = wert
    else:
        try:
            dt = datetime.fromisoformat(str(wert))
        except ValueError:
            return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(ZONE)


def datum_zeit(wert):
    dt = _dt(wert)
    return dt.strftime("%d.%m.%Y %H:%M") if dt else ""


def datum(wert):
    dt = _dt(wert)
    return dt.strftime("%d.%m.%Y") if dt else ""


def relativ(wert, jetzt=None):
    dt = _dt(wert)
    if not dt:
        return "nie"
    sek = ((jetzt or datetime.now(timezone.utc)) - dt).total_seconds()
    zukunft = sek < 0
    sek = abs(sek)
    if sek < 60:
        text = "wenigen Sekunden"
    elif sek < 3600:
        text = f"{int(sek // 60)} Min."
    elif sek < 86400:
        text = f"{int(sek // 3600)} Std."
    else:
        tage = int(sek // 86400)
        text = f"{tage} Tag" + ("en" if tage != 1 else "")
    return f"in {text}" if zukunft else f"vor {text}"


def _ist_zahl(wert):
    return isinstance(wert, (int, float)) and not isinstance(wert, bool)


def zahl(wert, stellen=1):
    if not _ist_zahl(wert):
        return "–"
    return f"{wert:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def prozent(wert):
    return "–" if not _ist_zahl(wert) else f"{zahl(wert, 0)} %"


def groesse(byte):
    if not _ist_zahl(byte):
        return "–"
    for einheit in ("B", "KB", "MB", "GB", "TB"):
        if abs(byte) < 1024 or einheit == "TB":
            return f"{zahl(byte, 0 if einheit == 'B' else 1)} {einheit}"
        byte /= 1024


def rate(byte_pro_s):
    return "–" if not _ist_zahl(byte_pro_s) else f"{groesse(byte_pro_s)}/s"


def dauer(sekunden):
    if not _ist_zahl(sekunden):
        return "–"
    tage, rest = divmod(int(sekunden), 86400)
    stunden = rest // 3600
    return f"{tage} T. {stunden} Std." if tage else f"{stunden} Std. {(rest % 3600) // 60} Min."


FILTER = {"datum_zeit": datum_zeit, "datum": datum, "relativ": relativ, "zahl": zahl, "prozent": prozent,
          "groesse": groesse, "rate": rate, "dauer": dauer}
