"""Regole di progetto, budget ottico, controlli e distinta materiali."""

from __future__ import annotations

from app.models import Project
from app.schemas import DesignRules


def project_rules(project: Project) -> DesignRules:
    """Regole del progetto con i predefiniti per i valori mancanti."""
    return DesignRules.model_validate(project.rules or {})


def compute_budget(path: dict, rules: DesignRules) -> dict:
    """Attenuazione totale del percorso ottico di un edificio, confrontata con la classe OLT.

    Somma: fibra (cavi + collegamento d'utente), giunzioni, connettori, splitter e margine.
    """
    splitters = sum(1 for s in path["steps"] if s["type"] == "splitter") if path.get("steps") else 0
    length_km = (path.get("total_length_m") or 0) / 1000
    connectors = rules.fixed_connectors + rules.connectors_per_splitter * splitters
    parts = {
        "fiber_db": round(length_km * rules.fiber_db_per_km, 2),
        "splices_db": round(path.get("splices", 0) * rules.splice_db, 2),
        "connectors_db": round(connectors * rules.connector_db, 2),
        "splitters_db": round(path.get("splitter_loss_db", 0), 2),
        "margin_db": rules.margin_db,
    }
    total = round(sum(parts.values()), 2)
    if not path.get("complete"):
        status = "incompleto"
    elif total <= rules.budget_db:
        status = "ok"
    else:
        status = "fuori budget"
    return {
        **parts,
        "connectors": connectors,
        "total_db": total,
        "budget_db": rules.budget_db,
        "reserve_db": round(rules.budget_db - total, 2),
        "status": status,
    }
