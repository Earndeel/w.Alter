"""Curator-published discovery index. Overview → domain entries → explicit skill read.

Only metadata is exposed here; procedure bodies and supporting files stay behind skill_read.
The local snapshot is derived, atomically replaced, and usable without Postgres.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from . import config, registry, store

DEFAULT_CANONICAL = (
    "3d", "audio", "cloudflare", "code", "computer-use", "design", "devops", "ecommerce", "gpu", "home",
    "images", "memory", "messaging", "models", "productivity", "research", "scena", "secrets", "shopping",
    "video", "walter", "web",
)


def canonical() -> tuple[str, ...]:
    """Canonical top-level domains configured in config/walter-skills.toml."""
    vals = config.get("domains").get("canonical")
    return tuple(str(v).strip().lower() for v in vals if str(v).strip()) if vals else DEFAULT_CANONICAL


def fallback_domain() -> str:
    return str(config.get("domains").get("fallback") or "misc").strip().lower() or "misc"


def max_domains() -> int:
    return int(config.get("domains").get("max_domains") or len(canonical()) + 2)


def max_singleton_domains() -> int:
    return int(config.get("domains").get("max_singleton_domains") or 3)


def domain_aliases() -> dict[str, str]:
    raw = config.get("domains").get("aliases") or {}
    return {str(k).strip().lower(): str(v).strip().lower() for k, v in raw.items() if str(k).strip() and str(v).strip()}


def normalize_domain(raw: str) -> str:
    """Hyphenate and validate a proposed domain against the canonical taxonomy (aliases -> canonical, else fallback)."""
    canon = set(canonical())
    aliases = domain_aliases()
    fallback = fallback_domain()
    slug = re.sub(r"[^a-z0-9/]+", "-", (raw or "").strip().lower()).strip("-/")
    if not slug:
        return fallback
    parts = [re.sub(r"-+", "-", p).strip("-") for p in slug.split("/") if p.strip("-")]
    if not parts:
        return fallback
    joined = "/".join(parts)
    collapsed = joined.replace("/", "-").replace("-", "")
    # 1. Exact canonical match (full path or top-level segment)
    for cand in (joined, parts[0]):
        if cand in canon:
            return cand
    # 2. Exact alias match (full path, hyphenated, collapsed, first or last segment)
    for cand in (joined, "-".join(parts), collapsed, parts[0], parts[0].replace("-", ""), parts[-1]):
        mapped = aliases.get(cand)
        if mapped in canon:
            return mapped
    # 3. Token-level closest match (prefer more specific domains over broad 'walter')
    tokens = [t for p in parts for t in p.split("-") if t]
    for prefer_non_broad in (True, False):
        for tok in tokens:
            mapped = tok if tok in canon else aliases.get(tok)
            if mapped in canon and (not prefer_non_broad or mapped != "walter"):
                return mapped
    return fallback


def _order(e: dict) -> tuple:
    """Entry skills first (they route), then workflows, then procedures."""
    return ({'entry': 0, 'workflow': 1}.get(e['kind'], 2), e['name'])


def _snapshot(root: Path | None = None) -> Path:
    return (root or store.ROOT) / '.cache' / 'library-index.json'


def build(top: int = 5) -> list[dict]:
    """Publish active entries after curation; `top` is retained for old callers."""
    cards = registry.cards()
    groups = defaultdict(list)
    for s in store.iter_skills():
        fm = store.frontmatter(s.body[:8000])
        card = cards.get(s.name, {})
        kind = s.meta.get('kind') or fm.get('type') or card.get('kind') or 'procedure'
        requires = s.meta.get('requires') or []
        groups[s.domain or 'uncategorized'].append({
            'name': s.name, 'kind': kind,
            'purpose': ' '.join((s.description or card.get('summary') or s.name).split())[:240],
            'requires': list(requires) if isinstance(requires, list) else [],
        })
    reserve = defaultdict(list)  # archived with reserve: true (not merged): listed, read restores them
    for s in store.iter_skills(include_archived=True):
        if s.state == 'archived' and s.meta.get('reserve') and not s.meta.get('absorbed_into'):
            card = cards.get(s.name, {})
            reserve[s.meta.get('domain') or 'uncategorized'].append({
                'name': s.name, 'kind': 'reserve',
                'purpose': ' '.join((s.description or card.get('summary') or s.name).split())[:240]})
    out = []
    for domain in sorted(set(groups) | set(reserve)):
        entries = sorted(groups.get(domain, []), key=_order)
        res = sorted(reserve.get(domain, []), key=lambda e: e['name'])
        out.append({'domain': domain, 'count': len(entries),
                    'workflows': sum(e['kind'] == 'workflow' for e in entries), 'entries': entries,
                    'reserve': len(res), 'reserve_entries': res})
    # Build the whole document before publishing. Readers never observe half an index.
    path = _snapshot()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='library-index-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(out, f, ensure_ascii=False, sort_keys=True)
            f.write('\n')
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    registry.set_state('domain_map', out)
    return out


def _load(root: Path | None = None) -> list[dict]:
    # Use the published local snapshot on the runtime path: no DB/LLM/embedding work per message.
    try:
        return json.loads(_snapshot(root).read_text())
    except (OSError, ValueError):
        if root is not None:
            raise RuntimeError('Discovery index unavailable; use search/read.')
        m = registry.get_state('domain_map')
        return m if m and all('entries' in d for d in m) else build()


def index(domain: str = '', offset: int = 0, limit: int = 20, *, root: Path | None = None) -> dict:
    """Empty domain lists domains; a selected domain returns a bounded page, workflows first."""
    m = _load(root)
    if not domain:
        return {'domains': [{k: d.get(k, 0) for k in ('domain', 'count', 'workflows', 'reserve')} for d in m],
                'total': sum(d['count'] for d in m), 'reserve': sum(d.get('reserve', 0) for d in m)}
    mine = [d for d in m if d['domain'] == domain or d['domain'].startswith(domain + '/')]
    entries = sorted((e | {'domain': d['domain']} for d in mine for e in d['entries']), key=_order)
    # The reserve comes after the active entries: skill_read on one of them puts it back in service.
    entries += sorted((e | {'domain': d['domain']} for d in mine for e in d.get('reserve_entries', [])),
                      key=lambda e: e['name'])
    offset, limit = max(0, offset), max(1, min(limit, 20))
    end = offset + limit
    return {'domain': domain, 'entries': entries[offset:end], 'total': len(entries),
            'offset': offset, 'next_offset': end if end < len(entries) else None}


def manifest(root: Path | None = None) -> str:
    return ((root or Path(__file__).resolve().parent.parent) / 'manifest' / 'GUIDE.md').read_text()


def render(search_tool: str) -> str:
    index_tool, manifest_tool = 'skills_index', 'skills_manifest'
    data = index()
    header = ("W.Alter Skills — a library of procedures and workflows shared between agents: know-how for a task a "
              "capability's own contract does not settle, not a step before every call.\n"
              f"{manifest_tool} explains the module; {index_tool}(domain=…) says what each entry is for. "
              f"{search_tool}(query=…) searches by intent. Then read the chosen skill and only its useful references.\n"
              "Compact domain index (total / workflows; reserve = dormant skills, always findable, "
              "back in service as soon as they are read):\n")
    return header + '\n'.join(_line(d) for d in data['domains'])


def _line(d: dict) -> str:
    return f"- {d['domain']}: {d['count']} / {d['workflows']}" + (f" · reserve {d['reserve']}" if d.get('reserve') else "")


def domain_map() -> str:
    """Live part of the module's level-1 manifest: the compact domain map (manifest/MANIFEST.md says how to use it)."""
    data = index()
    return ("Domains (total / workflows · reserve):\n" + '\n'.join(_line(d) for d in data['domains']))


def brief_document(search_tool: str = 'skills_search') -> dict:
    """Level 0 of the module in the shared v1 note envelope consumed by walter-context (walter present)."""
    import hashlib
    content = '### W.Alter Skills — procedures and workflows shared between agents\n' + render(search_tool).split('\n', 1)[1]
    tools = [search_tool, 'skills_index', 'skill_read']
    return {'schema_version': 1, 'note_version': 1, 'id': 'walter-skills.brief', 'module': 'skills',
            'format': 'text/markdown', 'content': content, 'sha256': hashlib.sha256(content.encode()).hexdigest(),
            'chars': len(content), 'required_tools': tools, 'placement': 'stable_capabilities',
            'refresh': 'next_owner_message', 'source': {'command': 'walter-skills', 'args': ['brief', '--json']}}
