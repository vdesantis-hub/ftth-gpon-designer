"""Lettura dello stato di OLT e ONT dall'ACS (TR-069 / GPON) con il token di sola lettura.

Il server chiede all'ACS l'elenco degli ONT, delle OLT e degli allarmi attivi, e tiene il risultato in memoria
per ACS_REFRESH_S secondi: tutti gli utenti e tutti i progetti usano la stessa lettura. Il browser non parla
mai con l'ACS e non vede il token.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from app.config import get_settings


class AcsError(RuntimeError):
    pass


@dataclass
class Snapshot:
    onts: list[dict] = field(default_factory=list)
    olts: list[dict] = field(default_factory=list)
    alarms: list[dict] = field(default_factory=list)
    fetched_at: float = 0.0
    error: str | None = None


_lock = threading.Lock()
_snapshot: Snapshot | None = None
_last_try = 0.0


def configured() -> bool:
    s = get_settings()
    return bool(s.acs_url and s.acs_token)


def normalize_sn(value: str | None) -> str:
    """Stessa forma dell'ACS: maiuscole, senza trattini, prefisso esadecimale tradotto (48575443… → HWTC…)."""
    s = (value or "").strip().upper()
    for sep in (" ", "("):
        i = s.find(sep)
        if i > 0:
            s = s[:i]
    s = s.replace("-", "")
    if len(s) == 16:
        try:
            prefix = bytes.fromhex(s[:8]).decode("ascii")
        except (ValueError, UnicodeDecodeError):
            prefix = ""
        if prefix and prefix.isalnum():
            return prefix + s[8:]
    return s


def _get(path: str) -> list | dict:
    s = get_settings()
    req = urllib.request.Request(
        s.acs_url.rstrip("/") + path,
        headers={"Authorization": f"Bearer {s.acs_token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=s.acs_timeout_s) as resp:  # noqa: S310 (indirizzo dalla configurazione)
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code in (401, 403):
            raise AcsError(f"L'ACS rifiuta il token (errore {err.code}): controlla ACS_TOKEN e ACS_READ_TOKEN.") from err
        raise AcsError(f"L'ACS ha risposto con l'errore {err.code}.") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        reason = getattr(err, "reason", err)
        raise AcsError(f"ACS non raggiungibile ({reason}). Controlla ACS_URL e che l'ACS sia acceso.") from err
    except ValueError as err:
        raise AcsError("Risposta dell'ACS non leggibile.") from err


def _fetch() -> Snapshot:
    onts = _get("/api/onts")
    olts = _get("/api/olts")
    alarms = _get("/api/alarms?active=1")
    if not isinstance(onts, list) or not isinstance(olts, list) or not isinstance(alarms, list):
        raise AcsError("Risposta dell'ACS non prevista.")
    return Snapshot(onts=onts, olts=olts, alarms=alarms, fetched_at=time.time())


def snapshot(force: bool = False) -> Snapshot | None:
    """Ultima lettura dall'ACS (None se l'ACS non è configurato).

    Se l'ACS non risponde restano i dati della lettura precedente, con l'errore."""
    global _snapshot, _last_try
    if not configured():
        return None
    s = get_settings()
    with _lock:
        now = time.time()
        if not force and _snapshot is not None and now - _last_try < max(10, s.acs_refresh_s):
            return _snapshot
        _last_try = now
        try:
            _snapshot = _fetch()
        except AcsError as err:
            old = _snapshot or Snapshot()
            _snapshot = Snapshot(onts=old.onts, olts=old.olts, alarms=old.alarms, fetched_at=old.fetched_at, error=str(err))
        return _snapshot


def reset_cache() -> None:
    """Per i test."""
    global _snapshot, _last_try
    with _lock:
        _snapshot, _last_try = None, 0.0


def public_link(kind: str, acs_id: str) -> str | None:
    """Pagina dell'ONT o dell'OLT nell'interfaccia dell'ACS (se ACS_PUBLIC_URL è impostato)."""
    base = get_settings().acs_public_url.rstrip("/")
    if not base:
        return None
    page = "cpe" if kind == "ont" else "olt"
    return f"{base}/#/{page}/{urllib.parse.quote(acs_id, safe='')}"
