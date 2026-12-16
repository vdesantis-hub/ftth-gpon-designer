"""Ruoli e permessi. Il server controlla ogni richiesta in base a metodo e indirizzo.

- lettura: vedere progetti e mappe, stampare la documentazione, esportare
- giunzioni: muffole, cartelle, giunzioni e ODF nei nodi, note dei nodi, stato di nodi, tratte e cavi, guasti e interventi, foto e allegati
- disegno: creare, modificare ed eliminare progetti, rete, cavi, splitter, edifici, regole
- utenti: gestire gli utenti e leggere il registro
"""

from __future__ import annotations

import re

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "amministratore": frozenset({"lettura", "giunzioni", "disegno", "utenti"}),
    "progettista": frozenset({"lettura", "giunzioni", "disegno"}),
    "tecnico": frozenset({"lettura", "giunzioni"}),
    "consultazione": frozenset({"lettura"}),
}

ROLE_LABELS = {
    "amministratore": "Amministratore",
    "progettista": "Progettista",
    "tecnico": "Tecnico",
    "consultazione": "Consultazione",
}

_P = r"/api/projects/\d+"
# Richieste di scrittura consentite con un permesso minore di "disegno".
_WRITE_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("POST", re.compile(rf"^{_P}/documentazione$"), "lettura"),
    ("POST", re.compile(rf"^{_P}/nodes/\d+/(trays|splices|closures)$"), "giunzioni"),
    ("PATCH", re.compile(rf"^{_P}/(splice-trays|splices|closures)/\d+$"), "giunzioni"),
    ("DELETE", re.compile(rf"^{_P}/(splice-trays|splices|closures)/\d+$"), "giunzioni"),
    ("POST", re.compile(rf"^{_P}/nodes/\d+/(odfs|odf-patches)$"), "giunzioni"),
    ("POST", re.compile(rf"^{_P}/odfs/\d+/(ports|connect)$"), "giunzioni"),
    ("PATCH", re.compile(rf"^{_P}/odfs/\d+$"), "giunzioni"),
    ("DELETE", re.compile(rf"^{_P}/(odfs|odf-ports|odf-patches)/\d+$"), "giunzioni"),
    ("PUT", re.compile(rf"^{_P}/odfs/\d+/ports/\d+$"), "giunzioni"),
    # Il tecnico può cambiare solo le note del nodo: lo verifica l'endpoint.
    ("PATCH", re.compile(rf"^{_P}/nodes/\d+$"), "giunzioni"),
    # Il tecnico può cambiare lo stato di tratte e cavi (guasti, messa in esercizio): lo verifica l'endpoint.
    ("PATCH", re.compile(rf"^{_P}/(routes|cables)/\d+$"), "giunzioni"),
    # Annulla e ripristina: senza permesso di disegno solo le proprie modifiche (lo verifica l'endpoint).
    ("POST", re.compile(rf"^{_P}/history/(undo|redo)$"), "giunzioni"),
    # Guasti e interventi: li apre e li chiude anche il tecnico; cancellarli richiede il disegno.
    ("POST", re.compile(rf"^{_P}/incidents$"), "giunzioni"),
    # Foto e allegati: li carica anche il tecnico in campo; i propri li modifica ed elimina (lo verifica l'endpoint).
    ("POST", re.compile(rf"^{_P}/attachments$"), "giunzioni"),
    ("PATCH", re.compile(rf"^{_P}/attachments/\d+$"), "giunzioni"),
    ("DELETE", re.compile(rf"^{_P}/attachments/\d+$"), "giunzioni"),
    # La ricerca OTDR calcola soltanto un punto: basta poter leggere.
    ("POST", re.compile(rf"^{_P}/otdr$"), "lettura"),
    ("PATCH", re.compile(rf"^{_P}/incidents/\d+$"), "giunzioni"),
]
_ADMIN = re.compile(r"^/api/(users|audit)(/|$)")


def required_permission(method: str, path: str) -> str:
    if _ADMIN.match(path):
        return "utenti"
    if method in ("GET", "HEAD", "OPTIONS"):
        return "lettura"
    for rule_method, pattern, permission in _WRITE_RULES:
        if method == rule_method and pattern.match(path):
            return permission
    return "disegno"


def permissions_of(role: str) -> frozenset[str]:
    return ROLE_PERMISSIONS.get(role, frozenset())
