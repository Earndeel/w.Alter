"""memory_view key « inventaire » (possessions / objets): what the owner has, has ordered and wants, read from the registry
(2026-12-04). No store of its own: the objects are entities, their state is the owner's `owns` / `wants` relations
(today written by the Notion connector from his inventory base; any other builder — a stated fact in a conversation, a
confirmed answer — counts the same way). Each line says how it is known and since when; a purchase hint from the bank
statement is shown as a hint. Physical objects only: files of the Raw Vault are not possessions."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from . import entities
from .db import connection

KEYS = ("inventaire", "inventaire:owner", "possessions", "objets", "inventory")
ORDER = ("Habillement", "Accessoires", "Outils", "Tech", "Hygiène", "Outdoor", "Stockage", "Consommable")


def _group(tags: list[str]) -> str:
    for t in ORDER:
        if t in tags:
            return t
    return tags[0] if tags else "Sans catégorie"


def view(q: dict) -> dict:
    from . import privacy
    if not privacy.cloud_readable("local_only"):   # local_only figures: shown only to a reader allowed them (04/12)
        return {"key": "inventaire", "depth": "state", "version": None, "error": "Inventaire : données local_only, lecteur non autorisé",
                "content": "", "built_at": None}
    budget = int(q.get("max_tokens") or 2500) * 4
    with connection() as conn:
        owner = entities.owner_id(conn)
        rows = conn.execute("""
            select e.entity_id::text id, e.canonical_name name, e.attributes->'inventaire' inv, r.predicate, r.attributes ra,
                   r.derived_by, r.attributes->>'last_at' last_at
            from core.relationships r join core.entities e on e.entity_id = r.object_id
            where r.subject_id = %s and r.predicate in ('owns', 'wants') and r.status in ('derived', 'confirmed')
              and r.valid_to is null and e.entity_type = 'object' and e.status = 'active'
            order by e.canonical_name""", (owner,)).fetchall()
    parts = {"owned": defaultdict(list), "ordered": defaultdict(list), "wanted": defaultdict(list)}
    consumables = []
    for r in rows:
        ra, inv = r["ra"] or {}, r["inv"] or {}
        tags = inv.get("tags") or []
        part = "ordered" if r["predicate"] == "owns" and ra.get("commande") and "commandé" in (ra.get("statut") or "") \
            else "owned" if r["predicate"] == "owns" else "wanted"
        bits = [r["name"]]
        if ra.get("quantite") not in (None, 1):
            bits.append(f"×{ra['quantite']}")
        if ra.get("etat") is not None and part == "owned":
            bits.append(f"état {round(float(ra['etat']) * 100)} %")
        if ra.get("prete"):
            bits.append("prêté")
        if ra.get("prix_achat"):
            bits.append(f"prix noté {ra['prix_achat']}")
        if inv.get("brand"):
            bits.append(inv["brand"])
        hint = ra.get("achat_possible")
        if hint:
            bits.append(f"achat probable le {hint['date']} ({hint['montant']} {hint['devise']})")
        order = ra.get("commande_possible")
        if order:
            bits.append(f"commande e-mail {order['expediteur']} ({', '.join(order['dates'][:2])})")
        line = " · ".join(str(b) for b in bits)
        if "Consommable" in tags and part == "wanted":
            consumables.append(line)
        else:
            parts[part][_group(tags)].append(line)
    n = {k: sum(len(v) for v in d.values()) for k, d in parts.items()}
    out = ["# Inventaire de Monsieur — objets physiques",
           f"{len(rows)} objets : {n['owned']} possédés, {n['ordered']} commandés (réception non confirmée), "
           f"{n['wanted']} envisagés ou à racheter, {len(consumables)} consommables à racheter. Source : sa base Notion "
           "« Inventaire » (déclaratif, vrai à la date de chaque ligne ; non tenue à jour = une case peut être fausse). "
           "« Achat probable » = un paiement du relevé bancaire à la même boutique et au même prix : un indice, pas une preuve.",
           ""]
    for part, title in (("owned", "## Possédés"), ("ordered", "## Commandés"), ("wanted", "## Envisagés, besoins ou à racheter")):
        if not parts[part]:
            continue
        out.append(title)
        for g in sorted(parts[part], key=lambda g: (g not in ORDER, ORDER.index(g) if g in ORDER else 0, g)):
            out.append(f"- {g} : " + " ; ".join(parts[part][g]))
        out.append("")
    if consumables:
        out += ["## Consommables à racheter", "- " + " ; ".join(consumables), ""]
    text = "\n".join(out)
    return {"key": "inventaire", "depth": "state", "version": None, "content": text[:budget],
            "built_at": datetime.now(timezone.utc), "watermark": None, "stale": False,
            "sources": [r["id"] for r in rows], "deeper": ["memory_search: « <objet> » pour sa fiche Notion"], "at": None}
