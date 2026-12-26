"""cognitive_index: Lightweight in-RAM S0+S1 epistemic compute engine (~55 MB RAM, 0 LLM, <15 ms).

Maintains hot, strictly read-only projections of PostgreSQL's canonical tables:
  1. Exact float32 256d vector matrix of active g1 derived_items (~47 MB → 9 ms exact cosine over 46k items!)
  2. Multi-layer weighted epistemic graph (scipy.sparse) built from core.entities, core.relationships
     (status IN ('derived','verified')), and multi-entity derived_items decayed on `valid_from` (event time,
     NEVER `created_at` backfill time!): Personalized PageRank in ~0.5 ms, community/grappe & bridge discovery in ~1 s.
  3. Pre-compiled case-insensitive entity matcher (< 1 ms, fixing resolve.py lowercase project misses & 250 ms scan).
  4. Fast dossier registry & entity-novelty / semantic-drift calculator (replacing arbitrary cooldowns with
     event-driven epistemic impact).

PostgreSQL (:5433) remains the sole source of truth. This index is lazy-loaded, thread-safe, incrementally
refreshed, and never writes to the database.
"""
from __future__ import annotations

import collections
import math
import os
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix

from . import privacy
from .db import connection

EP_WEIGHT = {
    "stated_owner": 1.00,
    "observed": 0.90,
    "stated_third_party": 0.72,
    "inferred": 0.52,
    "agent_reported": 0.32,
}
ACT_WEIGHT = {
    "instruction": 1.25,
    "decision": 1.20,
    "preference": 1.12,
    "goal": 1.05,
    "commitment": 1.05,
    "fact": 1.00,
    "opinion": 0.88,
    "result": 0.82,
    "proposal": 0.65,
    "state": 0.55,
    "action": 0.55,
}

# Common words & noisy automated accounts excluded from automatic entity anchor matching
_ENTITY_STOP = {
    "mail", "email", "google", "chat", "test", "code", "note", "notes", "file", "files", "site", "page",
    "app", "web", "lien", "liens", "date", "jour", "mois", "aide", "help", "info", "infos", "work", "home",
    "data", "plan", "list", "menu", "mode", "pack", "text", "time", "user", "view", "views", "call", "done",
    "none", "null", "true", "false", "auto", "feed", "logs", "log", "item", "items", "type", "base", "core",
    "client", "projet", "projets", "contact", "service", "outil", "groupe", "lieu", "maison", "bureau",
    "paris", "lyon", "france", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
    "matin", "soir", "nuit", "semaine", "demain", "hier", "merci", "salut", "bonjour", "super", "parfait",
    "notifications", "notification", "updates", "system", "admin", "support", "noreply", "bot", "desktop",
    "mobile", "video", "audio", "photo", "photos", "image", "images", "media", "medias", "status", "state",
    "point", "points", "sujet", "sujets", "tache", "taches", "regle", "regles", "option", "options",
    "process", "version", "rapport", "bilan", "audit", "model", "models", "router", "memory", "context",
    "skills", "engine", "browse", "secrets", "portal",
}
_NOISE_ENTITY_RX = re.compile(r"(?i)(notifications?\s+from|no-?reply|support\b|mailer|daemon|bot\b|help\b|donotreply|automated)")

# Epistemic thresholds validated empirically on minishlab/potion-multilingual-128M (256d)
COS_NOVEL_CUTOFF = 0.52       # below this: guaranteed novel (>90% of contradicts/enriches are >= 0.50)
COS_EXACT_DUP_CUTOFF = 0.95   # at/above this + no material_difference + same author -> safe S0+S1 auto-confirm

REFRESH_VEC_S = 180.0         # full vector refresh fallback; incremental delta runs every 30s
DELTA_VEC_S = 30.0
REFRESH_GRAPH_S = 300.0
GRAPH_DECAY_DAYS = 21.0       # half-life on valid_from (event time, NOT created_at backfill time)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _parse_vec(v) -> np.ndarray:
    if isinstance(v, np.ndarray):
        return v.astype(np.float32)
    if isinstance(v, (list, tuple)):
        return np.asarray(v, dtype=np.float32)
    return np.fromstring(str(v).strip("[]"), sep=",", dtype=np.float32)


def is_ephemeral_item(epistemic: str | None, act: str | None, reach: str | None, content: str = "") -> bool:
    """True for transient agent worklog chatter that should stay in working_state rather than trigger synthesis."""
    if reach == "task" and epistemic == "agent_reported":
        return True
    if epistemic == "agent_reported" and act in ("state", "action", "proposal"):
        return True
    if epistemic == "agent_reported" and act == "result":
        low = (content or "").lower()
        if any(k in low for k in ("places astra libres", "tableau médias", "est à jour", "pointage", "contrôle de disponibilité")):
            return True
    return False


class CognitiveIndex:
    """Thread-safe in-RAM S0+S1 index for vectors, epistemic graph, entities, and living dossiers."""

    def __init__(self):
        self._lock = threading.RLock()
        self._db_name: str | None = None
        self._db_port: int | None = None
        # Vector index over active g1 derived_items
        self._vec_at = 0.0
        self._delta_at = 0.0
        self._max_created_at: datetime | None = None
        self.vecs: np.ndarray | None = None         # (N, 256) float32 unit vectors
        self.items: list[dict] = []                 # parallel metadata list
        self.item_idx: dict[str, int] = {}          # item_id -> row index
        self.by_entity: dict[str, list[int]] = {}   # entity_id -> [row indices]
        # Graph + Entity Trie + Dossiers
        self._graph_at = 0.0
        self.ents: dict[str, dict] = {}             # entity_id -> {id, name, type, aliases, messages, nature}
        self.nodes: list[str] = []                  # graph node entity_ids
        self.node_idx: dict[str, int] = {}
        self.P: csr_matrix | None = None            # column-stochastic transition matrix
        self.A: csr_matrix | None = None            # weighted symmetric adjacency matrix
        self.rel_labels: dict[tuple[str, str], set[str]] = {}
        self.dossiers: dict[str, dict] = {}         # entity_id -> {view_key, title, version, chars, built_at}
        self._ent_rx: re.Pattern | None = None
        self._ent_fold_map: dict[str, list[str]] = {}
        self._comm_cache: tuple[float, list[dict], list[dict]] | None = None
        # Auxiliary lightweight exact-cosine caches (bypassing 1.3s–23s pgvector filtered-HNSW stalls!)
        self._g0_at = 0.0
        self._g0_vecs: np.ndarray | None = None
        self._g0_items: list[dict] = []
        self._rec_at = 0.0
        self._rec_vecs: np.ndarray | None = None
        self._rec_items: list[dict] = []
        self._exp_at = 0.0
        self._exp_vecs: np.ndarray | None = None
        self._exp_items: list[dict] = []

    # ───────────────────────────── loading & incremental refresh ─────────────────────────────
    def _check_db(self, conn) -> None:
        """Reset caches cleanly if a test suite switches to a different PostgreSQL database."""
        if conn is None:
            return
        dbn = getattr(getattr(conn, "info", None), "dbname", None)
        if dbn and self._db_name and dbn != self._db_name:
            self.vecs = None
            self.P = None
            self._vec_at = self._delta_at = self._graph_at = 0.0
            self._g0_at = self._rec_at = self._exp_at = 0.0
            self._g0_vecs = self._rec_vecs = self._exp_vecs = None
            self._comm_cache = None
        if dbn:
            self._db_name = dbn

    def is_prod_db(self, conn=None) -> bool:
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return False
        if conn is not None:
            self._check_db(conn)
            info = getattr(conn, "info", None)
            return getattr(info, "dbname", "") == "walter" and getattr(info, "port", 5433) == 5433
        if self._db_name and self._db_port is not None:
            return self._db_name == "walter" and self._db_port == 5433
        with connection() as c:
            self._check_db(c)
            info = getattr(c, "info", None)
            self._db_port = getattr(info, "port", 5433)
            return self._db_name == "walter" and self._db_port == 5433

    def ensure_vectors(self, conn=None) -> None:
        now = time.monotonic()
        with self._lock:
            self._check_db(conn)
            if self.vecs is not None and now - self._vec_at < REFRESH_VEC_S:
                if now - self._delta_at >= DELTA_VEC_S:
                    self._refresh_vector_delta(conn)
                return
            self._load_vectors_full(conn)

    def _load_vectors_full(self, conn=None) -> None:
        def _do(c):
            return c.execute("""
                SELECT d.item_id::text id, d.kind, d.content, d.privacy_class,
                       coalesce(d.epistemic, d.attributes->>'epistemic', 'unknown') epistemic,
                       coalesce(d.attributes->>'act', d.kind) act,
                       coalesce(d.attributes->>'reach', d.scope, '') reach,
                       coalesce(d.attributes->>'reach_on', '') reach_on,
                       coalesce(d.stage, d.attributes->>'state', 'stated') stage,
                       coalesce(d.valid_from, d.created_at) valid_from,
                       d.created_at,
                       coalesce(d.subject_entity_ids::text[], '{}') eids,
                       c.embedding::text emb
                FROM core.derived_items d
                JOIN search.chunks c ON c.kind = 'derived' AND c.ref_id = d.item_id AND c.chunk_no = 0
                WHERE d.derived_by = 'l3.extract' AND d.generation = 'g1'
                  AND d.status IN ('derived', 'verified')
                  AND d.kind <> 'summary'
                  AND (d.valid_to IS NULL OR d.valid_to > now())
                  AND NOT c.hidden AND c.embedding IS NOT NULL
                ORDER BY d.created_at ASC
            """).fetchall()
        if conn is not None:
            rows = _do(conn)
        else:
            with connection() as c:
                c.execute("SET TRANSACTION READ ONLY")
                rows = _do(c)
        if not rows:
            self.vecs = np.zeros((0, 256), dtype=np.float32)
            self.items, self.item_idx, self.by_entity = [], {}, {}
            self._vec_at = self._delta_at = time.monotonic()
            return
        vecs = np.vstack([_parse_vec(r["emb"]) for r in rows])
        norms = np.linalg.norm(vecs, axis=1, keepdims=True).clip(min=1e-9)
        vecs = (vecs / norms).astype(np.float32, copy=False)
        items, idx, by_ent = [], {}, collections.defaultdict(list)
        max_cr = None
        for i, r in enumerate(rows):
            vf = r["valid_from"]
            cr = r["created_at"]
            if max_cr is None or (cr and cr > max_cr):
                max_cr = cr
            eids = tuple(r["eids"] or ())
            rec = {
                "id": r["id"], "kind": r["kind"], "content": r["content"] or "",
                "privacy_class": r["privacy_class"] or "cloud_allowed",
                "epistemic": r["epistemic"], "act": r["act"], "reach": r["reach"],
                "reach_on": r["reach_on"], "stage": r["stage"],
                "valid_from": vf, "valid_from_ts": vf.timestamp() if isinstance(vf, datetime) else 0.0,
                "eids": eids,
                "ephemeral": is_ephemeral_item(r["epistemic"], r["act"], r["reach"], r["content"] or ""),
            }
            items.append(rec)
            idx[r["id"]] = i
            for eid in eids:
                by_ent[eid].append(i)
        self.vecs = vecs
        self.items = items
        self.item_idx = idx
        self.by_entity = dict(by_ent)
        self._max_created_at = max_cr
        self._vec_at = self._delta_at = time.monotonic()

    def _refresh_vector_delta(self, conn=None) -> None:
        """Append only items created since _max_created_at (< 10 ms)."""
        if self._max_created_at is None or self.vecs is None:
            return
        def _do(c):
            return c.execute("""
                SELECT d.item_id::text id, d.kind, d.content, d.privacy_class,
                       coalesce(d.epistemic, d.attributes->>'epistemic', 'unknown') epistemic,
                       coalesce(d.attributes->>'act', d.kind) act,
                       coalesce(d.attributes->>'reach', d.scope, '') reach,
                       coalesce(d.attributes->>'reach_on', '') reach_on,
                       coalesce(d.stage, d.attributes->>'state', 'stated') stage,
                       coalesce(d.valid_from, d.created_at) valid_from,
                       d.created_at,
                       coalesce(d.subject_entity_ids::text[], '{}') eids,
                       c.embedding::text emb
                FROM core.derived_items d
                JOIN search.chunks c ON c.kind = 'derived' AND c.ref_id = d.item_id AND c.chunk_no = 0
                WHERE d.derived_by = 'l3.extract' AND d.generation = 'g1'
                  AND d.status IN ('derived', 'verified')
                  AND d.kind <> 'summary'
                  AND (d.valid_to IS NULL OR d.valid_to > now())
                  AND NOT c.hidden AND c.embedding IS NOT NULL
                  AND d.created_at > %s
                ORDER BY d.created_at ASC
            """, (self._max_created_at,)).fetchall()
        try:
            if conn is not None:
                rows = _do(conn)
            else:
                with connection() as c:
                    c.execute("SET TRANSACTION READ ONLY")
                    rows = _do(c)
        except Exception:  # noqa: BLE001
            self._delta_at = time.monotonic()
            return
        self._delta_at = time.monotonic()
        new_rows = [r for r in rows if r["id"] not in self.item_idx]
        if not new_rows:
            return
        add_vecs = np.vstack([_parse_vec(r["emb"]) for r in new_rows])
        add_vecs = (add_vecs / np.linalg.norm(add_vecs, axis=1, keepdims=True).clip(min=1e-9)).astype(np.float32)
        base = len(self.items)
        self.vecs = np.vstack([self.vecs, add_vecs]) if len(self.vecs) else add_vecs
        for off, r in enumerate(new_rows):
            i = base + off
            vf, cr = r["valid_from"], r["created_at"]
            if cr and (self._max_created_at is None or cr > self._max_created_at):
                self._max_created_at = cr
            eids = tuple(r["eids"] or ())
            self.items.append({
                "id": r["id"], "kind": r["kind"], "content": r["content"] or "",
                "privacy_class": r["privacy_class"] or "cloud_allowed",
                "epistemic": r["epistemic"], "act": r["act"], "reach": r["reach"],
                "reach_on": r["reach_on"], "stage": r["stage"],
                "valid_from": vf, "valid_from_ts": vf.timestamp() if isinstance(vf, datetime) else 0.0,
                "eids": eids,
                "ephemeral": is_ephemeral_item(r["epistemic"], r["act"], r["reach"], r["content"] or ""),
            })
            self.item_idx[r["id"]] = i
            for eid in eids:
                self.by_entity.setdefault(eid, []).append(i)

    def ensure_graph(self, conn=None) -> None:
        now = time.monotonic()
        with self._lock:
            self._check_db(conn)
            if self.P is not None and now - self._graph_at < REFRESH_GRAPH_S:
                return
            self._load_graph(conn)

    def _load_graph(self, conn=None) -> None:
        def _do(c):
            ents = c.execute("""
                SELECT e.entity_id::text id, e.canonical_name name, e.entity_type type,
                       coalesce(e.aliases, '{}') aliases,
                       e.attributes->'qualification'->>'nature' nature,
                       e.attributes->'qualification'->>'standing' standing,
                       coalesce(b.messages, 0) messages, b.last_contact
                FROM core.entities e
                LEFT JOIN kardex.relationship_baselines b
                  ON b.entity_id = e.entity_id AND b.window_name = 'all'
                WHERE e.status = 'active' AND e.entity_type <> 'agent'
            """).fetchall()
            # Decay strictly on valid_from (event time), NEVER created_at (backfill time)!
            bis = c.execute("""
                SELECT subject_entity_ids::text[] eids,
                       coalesce(epistemic, attributes->>'epistemic', 'unknown') ep,
                       coalesce(valid_from, created_at) vf
                FROM core.derived_items
                WHERE derived_by = 'l3.extract' AND generation = 'g1'
                  AND status IN ('derived', 'verified')
                  AND kind <> 'summary'
                  AND (valid_to IS NULL OR valid_to > now())
                  AND coalesce(valid_from, created_at) >= now() - interval '120 days'
                  AND array_length(subject_entity_ids, 1) >= 2
            """).fetchall()
            # core.relationships uses status='derived' / 'verified' (not 'active')!
            rels = c.execute("""
                SELECT subject_id::text s, object_id::text o, predicate,
                       coalesce(confidence, 0.7) conf, coalesce(valid_from, created_at) vf
                FROM core.relationships
                WHERE status IN ('active', 'derived', 'verified')
                  AND (valid_to IS NULL OR valid_to > now())
            """).fetchall()
            # Active canonical entity dossiers (understanding@2)
            dos = c.execute("""
                SELECT vw.view_key, vw.title, v.version, length(v.content) chars, v.built_at
                FROM views.view vw
                JOIN LATERAL (
                    SELECT version, content, built_at FROM views.version
                    WHERE view_key = vw.view_key AND depth = 'overview' AND builder = 'understanding@2'
                    ORDER BY version DESC LIMIT 1
                ) v ON true
                WHERE vw.status = 'active' AND vw.view_key ~ '^entity:[0-9a-f-]+$'
            """).fetchall()
            return ents, bis, rels, dos

        if conn is not None:
            ents, bis, rels, dos = _do(conn)
        else:
            with connection() as c:
                c.execute("SET TRANSACTION READ ONLY")
                ents, bis, rels, dos = _do(c)

        now_utc = datetime.now(timezone.utc)
        ent_map = {r["id"]: dict(r) for r in ents}
        edge_w: dict[tuple[str, str], float] = collections.defaultdict(float)
        rel_labels: dict[tuple[str, str], set[str]] = collections.defaultdict(set)

        for bi in bis:
            vf = bi["vf"]
            age_d = max(0.0, (now_utc - vf).total_seconds() / 86400.0) if isinstance(vf, datetime) else 30.0
            decay = math.exp(-age_d / GRAPH_DECAY_DAYS)
            w = EP_WEIGHT.get(bi["ep"], 0.5) * decay
            ve = [e for e in (bi["eids"] or ()) if e in ent_map][:8]
            for i in range(len(ve)):
                for j in range(i + 1, len(ve)):
                    a, b = sorted((ve[i], ve[j]))
                    edge_w[(a, b)] += w

        for r in rels:
            if r["s"] in ent_map and r["o"] in ent_map and r["s"] != r["o"]:
                a, b = sorted((r["s"], r["o"]))
                edge_w[(a, b)] += 1.5 * float(r["conf"])
                rel_labels[(a, b)].add(r["predicate"])

        # Keep nodes with meaningful weight
        deg_w: dict[str, float] = collections.defaultdict(float)
        for (a, b), w in edge_w.items():
            deg_w[a] += w
            deg_w[b] += w
        nodes = sorted([n for n, d in deg_w.items() if d >= 0.25], key=lambda x: -deg_w[x])
        n_idx = {nid: i for i, nid in enumerate(nodes)}
        N = len(nodes)
        ri, cj, vv = [], [], []
        for (a, b), w in edge_w.items():
            if a in n_idx and b in n_idx:
                ia, ib = n_idx[a], n_idx[b]
                ri += [ia, ib]; cj += [ib, ia]; vv += [w, w]
        A = csr_matrix((vv, (ri, cj)), shape=(N, N), dtype=np.float32) if N else csr_matrix((0, 0), dtype=np.float32)
        deg = np.asarray(A.sum(axis=1)).ravel().clip(min=1e-9) if N else np.zeros(0, dtype=np.float32)
        P = A.multiply(1.0 / deg[:, None]).T.tocsr() if N else A

        # Pre-compiled case-insensitive entity anchor matcher (< 1 ms per message!)
        fold_map: dict[str, list[str]] = collections.defaultdict(list)
        for eid, e in ent_map.items():
            if _NOISE_ENTITY_RX.search(e["name"] or ""):
                continue
            if e["type"] in ("topic", "object"):
                continue
            # Require either multi-word name, active project/org/component, or person with messages / graph degree
            cand_names = [e["name"], *(e.get("aliases") or ())]
            for nm in cand_names:
                if not nm or re.match(r"^[@+\d]", nm):
                    continue
                f = _fold(nm)
                if len(f) < 3 or f in _ENTITY_STOP:
                    continue
                if " " not in f and e["type"] == "person" and (e.get("messages") or 0) < 5 and deg_w.get(eid, 0) < 1.0:
                    continue
                if eid not in fold_map[f]:
                    fold_map[f].append(eid)
        # Prioritize longer / multi-word phrases first to avoid partial matches
        keys = sorted(fold_map.keys(), key=lambda x: (-len(x), x))
        # Sort candidate entity_ids per folded name by graph centrality + messages
        for f in keys:
            fold_map[f].sort(key=lambda eid: (-(ent_map[eid].get("messages") or 0), -deg_w.get(eid, 0.0)))
        if keys:
            # Cap at top 2500 most active names to keep regex blazingly fast (< 1 ms)
            ranked_keys = sorted(keys, key=lambda f: -max((ent_map[eid].get("messages") or 0) * 0.05 + deg_w.get(eid, 0.0) + (2.0 if " " in f else 0.0) for eid in fold_map[f]))[:2500]
            ranked_keys.sort(key=lambda x: (-len(x), x))
            ent_rx = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(k) for k in ranked_keys) + r")(?![a-z0-9])")
        else:
            ent_rx = None

        self.ents = ent_map
        self.nodes = nodes
        self.node_idx = n_idx
        self.A = A
        self.P = P
        self.rel_labels = dict(rel_labels)
        self.dossiers = {r["view_key"].split(":", 1)[1]: dict(r) for r in dos}
        self._ent_rx = ent_rx
        self._ent_fold_map = dict(fold_map)
        self._comm_cache = None
        self._graph_at = time.monotonic()

    def invalidate(self) -> None:
        with self._lock:
            self._delta_at = 0.0
            self._exp_at = 0.0
            self._rec_at = 0.0

    # ───────────────────────────── Auxiliary fast lanes (records, experience, g0) ─────────────────────────────
    def _load_aux(self, sql: str, params: tuple = (), conn=None) -> tuple[np.ndarray, list[dict]]:
        def _do(c):
            return c.execute(sql, params).fetchall()
        if conn is not None:
            rows = _do(conn)
        else:
            with connection() as c:
                c.execute("SET TRANSACTION READ ONLY")
                rows = _do(c)
        if not rows:
            return np.zeros((0, 256), dtype=np.float32), []
        vecs = np.vstack([_parse_vec(r["emb"]) for r in rows])
        vecs = (vecs / np.linalg.norm(vecs, axis=1, keepdims=True).clip(min=1e-9)).astype(np.float32, copy=False)
        items = [{k: v for k, v in r.items() if k != "emb"} for r in rows]
        return vecs, items

    def search_experience_fast(self, query_vec: np.ndarray, *, limit: int = 10,
                               max_privacy: str = "cloud_allowed", conn=None) -> list[dict]:
        """Exact cosine over ~924 experience chunks (< 1 ms vs 23,022 ms pgvector filtered-HNSW!)."""
        now = time.monotonic()
        with self._lock:
            self._check_db(conn)
            if self._exp_vecs is None or now - self._exp_at >= 120.0:
                self._exp_vecs, self._exp_items = self._load_aux("""
                    SELECT c.chunk_id, c.kind, c.ref_id::text ref_id, c.occurred_at, c.source, c.label,
                           c.thread_id, c.text, c.privacy_class, c.generation, c.embedding::text emb
                    FROM core.derived_items d
                    JOIN search.chunks c ON c.kind = 'derived' AND c.ref_id = d.item_id AND c.chunk_no = 0
                    WHERE d.kind = 'experience' AND d.status IN ('derived', 'verified')
                      AND (d.valid_to IS NULL OR d.valid_to > now())
                      AND NOT c.hidden AND c.embedding IS NOT NULL
                """, conn=conn)
                self._exp_at = now
            vecs, items = self._exp_vecs, self._exp_items
        if vecs is None or len(items) == 0:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / max(float(np.linalg.norm(q)), 1e-9)
        sims = vecs @ q
        allowed = set(privacy.allowed_classes(max_privacy))
        order = np.argsort(-sims)
        out = []
        for idx in order:
            it = items[int(idx)]
            if it["privacy_class"] not in allowed:
                continue
            out.append({**it, "score": float(sims[int(idx)]), "lane": "knowledge"})
            if len(out) >= limit:
                break
        return out

    def search_records_fast(self, query_vec: np.ndarray, *, doc_sources: list[str], limit: int = 30,
                            max_privacy: str = "cloud_allowed", since=None, until=None, conn=None) -> list[dict]:
        """Exact cosine over ~777 curated record chunks (< 1 ms vs 1,321 ms pgvector filtered-HNSW!)."""
        now = time.monotonic()
        with self._lock:
            self._check_db(conn)
            if self._rec_vecs is None or now - self._rec_at >= 180.0:
                self._rec_vecs, self._rec_items = self._load_aux("""
                    SELECT c.chunk_id, c.kind, c.ref_id::text ref_id, c.occurred_at, c.source, c.label,
                           c.thread_id, c.text, c.privacy_class, c.generation,
                           coalesce(d.attributes->>'source', '') doc_source, c.embedding::text emb
                    FROM core.derived_items d
                    JOIN search.chunks c ON c.kind = 'derived' AND c.ref_id = d.item_id
                    WHERE d.kind = 'doc_section' AND d.status IN ('derived', 'verified')
                      AND (d.valid_to IS NULL OR d.valid_to > now())
                      AND d.attributes->>'source' = any(%s)
                      AND NOT c.hidden AND c.embedding IS NOT NULL
                """, (list(doc_sources),), conn=conn)
                self._rec_at = now
            vecs, items = self._rec_vecs, self._rec_items
        if vecs is None or len(items) == 0:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / max(float(np.linalg.norm(q)), 1e-9)
        sims = vecs @ q
        allowed = set(privacy.allowed_classes(max_privacy))
        ds_set = set(doc_sources)
        order = np.argsort(-sims)
        out = []
        for idx in order:
            it = items[int(idx)]
            if it["privacy_class"] not in allowed or it["doc_source"] not in ds_set:
                continue
            occ = it.get("occurred_at")
            if since and occ and str(occ) < str(since):
                continue
            if until and occ and str(occ) >= str(until):
                continue
            out.append({**it, "score": float(sims[int(idx)]), "lane": "knowledge"})
            if len(out) >= limit:
                break
        return out

    def search_g0_fast(self, query_vec: np.ndarray, *, limit: int = 20, max_privacy: str = "cloud_allowed",
                       conn=None) -> list[dict]:
        """Exact cosine over frozen g0 archive (~41k chunks, ~8 ms vs 3,064 ms pgvector filtered-HNSW!)."""
        now = time.monotonic()
        with self._lock:
            self._check_db(conn)
            if self._g0_vecs is None or now - self._g0_at >= 3600.0:
                self._g0_vecs, self._g0_items = self._load_aux("""
                    SELECT c.chunk_id, c.kind, c.ref_id::text ref_id, c.occurred_at, c.source, c.label,
                           c.thread_id, c.text, c.privacy_class, c.generation, c.embedding::text emb
                    FROM search.chunks c
                    JOIN core.derived_items d ON d.item_id = c.ref_id
                    WHERE c.kind = 'derived' AND c.generation = 'g0' AND c.chunk_no = 0
                      AND d.status IN ('derived', 'verified') AND d.kind <> 'summary'
                      AND (d.valid_to IS NULL OR d.valid_to > now())
                      AND NOT c.hidden AND c.dup_of IS NULL AND c.embedding IS NOT NULL
                """, conn=conn)
                self._g0_at = now
            vecs, items = self._g0_vecs, self._g0_items
        if vecs is None or len(items) == 0:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / max(float(np.linalg.norm(q)), 1e-9)
        sims = vecs @ q
        k_pool = min(len(sims), max(limit * 4, 80))
        cand_idx = np.argpartition(-sims, k_pool - 1)[:k_pool] if k_pool < len(sims) else np.arange(len(sims))
        allowed = set(privacy.allowed_classes(max_privacy))
        scored = []
        for idx in cand_idx:
            it = items[int(idx)]
            if it["privacy_class"] not in allowed:
                continue
            scored.append((float(sims[int(idx)]), it))
        scored.sort(key=lambda x: -x[0])
        return [{**it, "score": sc, "lane": "knowledge"} for sc, it in scored[:limit]]

    # ───────────────────────────── S0+S1 fast queries (< 1 – 10 ms) ─────────────────────────────
    def find_entities(self, text: str, *, max_hits: int = 6, conn=None) -> list[dict]:
        """Case-insensitive, accent-folded entity anchor matcher (< 1 ms!). Catches 'Sir edmund', 'walter router', etc."""
        self.ensure_graph(conn)
        if not text or self._ent_rx is None:
            return []
        f = _fold(text)
        out, seen = [], set()
        for m in self._ent_rx.finditer(f):
            matched = m.group(0)
            cands = self._ent_fold_map.get(matched) or []
            if not cands:
                continue
            eid = cands[0]
            if eid in seen:
                continue
            seen.add(eid)
            e = self.ents[eid]
            out.append({
                "entity_id": eid, "name": e["name"], "type": e["type"],
                "matched": matched, "ambiguous": len(cands) > 1,
                "candidates": cands[:3], "has_dossier": eid in self.dossiers,
            })
            if len(out) >= max_hits:
                break
        return out

    def ppr(self, seed_ids: list[str], *, top_k: int = 6, alpha: float = 0.65, conn=None) -> list[dict]:
        """Personalized PageRank 1-2 hop epistemic expansion (< 0.6 ms!)."""
        self.ensure_graph(conn)
        if self.P is None or not self.nodes:
            return []
        valid = [s for s in seed_ids if s in self.node_idx]
        if not valid:
            return []
        N = len(self.nodes)
        v = np.zeros(N, dtype=np.float32)
        for s in valid:
            v[self.node_idx[s]] = 1.0 / len(valid)
        r = v.copy()
        for _ in range(12):
            r = alpha * (self.P @ r) + (1.0 - alpha) * v
        seed_set = set(valid)
        order = np.argsort(-r)
        out = []
        for i in order:
            nid = self.nodes[i]
            if nid in seed_set:
                continue
            if r[i] < 0.008:
                break
            e = self.ents[nid]
            # Collect any explicit predicates connecting seed <-> nid
            preds = sorted({p for s in valid for p in self.rel_labels.get(tuple(sorted((s, nid))), ())})
            out.append({"entity_id": nid, "name": e["name"], "type": e["type"],
                        "ppr": round(float(r[i]), 4), "predicates": preds,
                        "has_dossier": nid in self.dossiers})
            if len(out) >= top_k:
                break
        return out

    def search_vec(self, query_vec: np.ndarray, *, top_k: int = 24, max_privacy: str = "cloud_allowed",
                   as_of_ts: float | None = None, entity_boost: dict[str, float] | None = None,
                   exclude_ephemeral: bool = False, conn=None) -> list[dict]:
        """Exact cosine search over all active g1 knowledge in RAM (~9 ms!) with epistemic × temporal × graph scoring."""
        self.ensure_vectors(conn)
        if self.vecs is None or len(self.items) == 0:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / max(float(np.linalg.norm(q)), 1e-9)
        sims = self.vecs @ q
        k_pool = min(len(sims), max(top_k * 5, 120))
        cand_idx = np.argpartition(-sims, k_pool - 1)[:k_pool] if k_pool < len(sims) else np.arange(len(sims))
        allowed = set(privacy.allowed_classes(max_privacy))
        now_ts = as_of_ts if as_of_ts is not None else time.time()
        eboost = entity_boost or {}
        scored = []
        for idx in cand_idx:
            it = self.items[int(idx)]
            if it["privacy_class"] not in allowed:
                continue
            if as_of_ts is not None and it["valid_from_ts"] >= as_of_ts:
                continue
            if exclude_ephemeral and it["ephemeral"]:
                continue
            sim = float(sims[int(idx)])
            ep_w = EP_WEIGHT.get(it["epistemic"], 0.6)
            act_w = ACT_WEIGHT.get(it["act"], 0.9)
            age_d = max(0.0, (now_ts - it["valid_from_ts"]) / 86400.0)
            rec_w = 0.72 + 0.28 * math.exp(-age_d / 21.0)
            gb = 1.0 + 0.30 * max((eboost.get(e, 0.0) for e in it["eids"]), default=0.0)
            scored.append((sim * ep_w * act_w * rec_w * gb, sim, it))
        scored.sort(key=lambda x: -x[0])
        return [{**it, "sim": round(sim, 4), "score": round(sc, 4)} for sc, sim, it in scored[:top_k]]

    def reconcile_candidates(self, text: str, query_vec: np.ndarray, *, entity_ids: list[str] | None = None,
                             max_privacy: str = "cloud_allowed", as_of_ts: float | None = None,
                             limit: int = 5, conn=None) -> tuple[str, list[dict]]:
        """S1 fast cosine gate for reconciliation (~9 ms!):
          - max_cos < COS_NOVEL_CUTOFF (0.52) -> ('novel', []) : 0 Decision call needed!
          - top_cos >= COS_EXACT_DUP_CUTOFF (0.95) -> ('exact_dup', [top]) : verify material_difference in S0!
          - otherwise -> ('grey_zone', cands in [0.52, 0.95]) : send ONLY these focused pairs to S2 Decision!
        """
        self.ensure_vectors(conn)
        if self.vecs is None or len(self.items) == 0:
            return "novel", []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / max(float(np.linalg.norm(q)), 1e-9)
        sims = self.vecs @ q
        allowed = set(privacy.allowed_classes(max_privacy))
        # Evaluate global top-40 + all items sharing any entity_id
        pool_set = set(np.argpartition(-sims, min(40, len(sims) - 1))[:min(40, len(sims))].tolist())
        for eid in (entity_ids or ()):
            for idx in self.by_entity.get(eid, ()):
                pool_set.add(idx)
        cands = []
        for idx in pool_set:
            it = self.items[idx]
            if it["privacy_class"] not in allowed:
                continue
            if as_of_ts is not None and it["valid_from_ts"] >= as_of_ts:
                continue
            sim = float(sims[idx])
            if sim >= COS_NOVEL_CUTOFF:
                cands.append((sim, it))
        if not cands:
            return "novel", []
        cands.sort(key=lambda x: -x[0])
        top_sim, top_it = cands[0]
        if top_sim >= COS_EXACT_DUP_CUTOFF:
            return "exact_dup", [{**top_it, "sim": round(top_sim, 4)}]
        return "grey_zone", [{**it, "sim": round(sim, 4)} for sim, it in cands[:limit]]

    def entity_novelty(self, entity_id: str, new_items: list[dict], *, new_vecs: np.ndarray | None = None,
                       conn=None) -> dict:
        """Event-driven epistemic impact & semantic novelty score for an entity (< 2 ms, 0 LLM!).
        Replaces arbitrary cooldowns and d1.2-ultra's 0.88%-wait rubber stamp."""
        self.ensure_vectors(conn)
        if not new_items:
            return {"impact": 0.0, "novel_count": 0, "med_novelty": 0.0, "centroid_shift": 0.0, "critical": False}
        new_ids = {str(x.get("id") or x.get("item_id") or "") for x in new_items}
        prior_idxs = [i for i in self.by_entity.get(entity_id, ()) if self.items[i]["id"] not in new_ids and not self.items[i]["ephemeral"]]
        if new_vecs is None:
            # Look up vectors already in RAM, or embed missing
            from . import search
            v_list = []
            missing_idx, missing_txt = [], []
            for k, x in enumerate(new_items):
                iid = str(x.get("id") or x.get("item_id") or "")
                if iid in self.item_idx and self.vecs is not None:
                    v_list.append(self.vecs[self.item_idx[iid]])
                else:
                    v_list.append(None)
                    missing_idx.append(k)
                    missing_txt.append(str(x.get("text") or x.get("content") or "")[:400])
            if missing_txt:
                embs = search.embed(missing_txt)
                for k, v in zip(missing_idx, embs):
                    v_list[k] = v
            new_vecs = np.vstack(v_list).astype(np.float32)

        # Compute novelty = 1 - max_cos(new_i, prior) for each new item
        if prior_idxs and self.vecs is not None:
            V_pri = self.vecs[prior_idxs]
            max_sims = (new_vecs @ V_pri.T).max(axis=1)
            novelties = np.clip(1.0 - max_sims, 0.0, 1.0)
            c_new = new_vecs.mean(axis=0); c_new /= max(float(np.linalg.norm(c_new)), 1e-9)
            c_pri = V_pri.mean(axis=0); c_pri /= max(float(np.linalg.norm(c_pri)), 1e-9)
            centroid_shift = float(max(0.0, 1.0 - float(np.dot(c_new, c_pri))))
        else:
            novelties = np.ones(len(new_items), dtype=np.float32)
            centroid_shift = 1.0

        impact = 0.0
        novel_durable = 0
        critical = False
        for it, nov in zip(new_items, novelties):
            ep = it.get("epistemic") or it.get("who") or "unknown"
            act = it.get("act") or it.get("kind") or "fact"
            reach = it.get("reach") or it.get("scope") or ""
            txt = it.get("text") or it.get("content") or ""
            if is_ephemeral_item(ep, act, reach, txt):
                continue
            ep_w = EP_WEIGHT.get(ep, 0.5)
            act_w = ACT_WEIGHT.get(act, 0.9)
            # Redundant paraphrases (nov < 0.18, i.e. cos > 0.82) contribute almost zero impact
            eff_nov = float(nov) if float(nov) >= 0.18 else 0.05
            impact += eff_nov * ep_w * act_w
            if float(nov) >= 0.35:
                novel_durable += 1
            if ep == "stated_owner" and act in ("instruction", "decision", "cancellation") and float(nov) >= 0.25:
                critical = True
            if it.get("novelty") in ("contredit", "remplace", "corrige"):
                critical = True
                impact += 1.2

        return {
            "impact": round(impact, 3),
            "novel_count": novel_durable,
            "med_novelty": round(float(np.median(novelties)), 3),
            "centroid_shift": round(centroid_shift, 4),
            "critical": critical,
            "prior_count": len(prior_idxs),
        }

    def communities_and_bridges(self, *, min_size: int = 4, top_clusters: int = 10, conn=None) -> tuple[list[dict], list[dict]]:
        """Auto-discover cognitive clusters (grappes transversales) and cross-domain bridges via scipy.sparse (< 1 s, 0 LLM)."""
        self.ensure_graph(conn)
        if self._comm_cache and self._comm_cache[0] == self._graph_at:
            return self._comm_cache[1], self._comm_cache[2]
        if self.A is None or not self.nodes:
            return [], []
        N = len(self.nodes)
        rng = np.random.default_rng(7)
        labels = np.arange(N)
        for _ in range(20):
            changed = 0
            for u in rng.permutation(N):
                s, e = self.A.indptr[u], self.A.indptr[u + 1]
                if s == e:
                    continue
                scores: dict[int, float] = collections.defaultdict(float)
                for nb, wt in zip(self.A.indices[s:e], self.A.data[s:e]):
                    scores[int(labels[nb])] += float(wt)
                best = max(scores.items(), key=lambda x: (x[1], -x[0]))[0]
                if best != labels[u]:
                    labels[u] = best
                    changed += 1
            if changed == 0:
                break
        pr = np.full(N, 1.0 / N, dtype=np.float32)
        for _ in range(25):
            pr = 0.85 * (self.P @ pr) + 0.15 / N
        comms: dict[int, list[int]] = collections.defaultdict(list)
        for i, l in enumerate(labels):
            comms[int(l)].append(i)
        clusters = []
        for members in sorted(comms.values(), key=lambda m: -sum(pr[x] for x in m)):
            if len(members) < min_size:
                continue
            ms = sorted(members, key=lambda x: -pr[x])
            clusters.append({
                "size": len(members),
                "weight": round(float(sum(pr[x] for x in members)), 4),
                "entity_ids": [self.nodes[x] for x in ms[:15]],
                "entities": [{"entity_id": self.nodes[x], "name": self.ents[self.nodes[x]]["name"],
                              "type": self.ents[self.nodes[x]]["type"], "pr": round(float(pr[x]), 4)}
                             for x in ms[:10]],
            })
            if len(clusters) >= top_clusters:
                break
        bridges = []
        for u in range(N):
            s, e = self.A.indptr[u], self.A.indptr[u + 1]
            nbrs, wts = self.A.indices[s:e], self.A.data[s:e]
            if len(nbrs) < 3:
                continue
            ext_w = sum(float(wt) for nb, wt in zip(nbrs, wts) if labels[nb] != labels[u])
            tot_w = float(wts.sum())
            if ext_w > 0:
                nc = len({int(labels[nb]) for nb in nbrs if labels[nb] != labels[u]})
                bridges.append((ext_w * nc, ext_w / max(tot_w, 1e-9), nc, u))
        bridges.sort(reverse=True)
        bridge_out = [{"entity_id": self.nodes[u], "name": self.ents[self.nodes[u]]["name"],
                       "type": self.ents[self.nodes[u]]["type"], "cross_ratio": round(ratio, 2),
                       "clusters_linked": nc, "pr": round(float(pr[u]), 4)}
                      for _, ratio, nc, u in bridges[:15]]
        self._comm_cache = (self._graph_at, clusters, bridge_out)
        return clusters, bridge_out


_SINGLETON = CognitiveIndex()


def index() -> CognitiveIndex:
    return _SINGLETON
