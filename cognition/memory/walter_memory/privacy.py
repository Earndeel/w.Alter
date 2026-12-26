"""Privacy classes (A6/D5): local_only > redacted_cloud > cloud_allowed. Most restrictive wins.

classify_event()  — at ingestion: source default + matching policies + content detectors.
redact()/restore() — reversible pseudonymisation for redacted_cloud before any cloud call (mapping stays local).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
import time
from typing import Any

ORDER = ["cloud_allowed", "redacted_cloud", "local_only"]          # increasing restriction
_policies: list[dict] = []
_policies_at = 0.0
_source_defaults: dict[str, str] = {}


def strictest(*classes: str | None) -> str:
    return max((c for c in classes if c), key=ORDER.index, default="cloud_allowed")


PERSONAL_ATTRIBUTES = ("genealogy", "contact")      # what an address book or a family tree says of someone


def entity_class(entity_type: str | None, attributes: dict | None = None) -> str:
    """The class of a registry entity, from what it is and what it carries (2026-12-04; an entity had none until then):
    a person or place with a contact card or genealogy, a place, a physical object → local_only (personal life);
    another person or a group → redacted_cloud (third parties, as their messages); the owner, projects, tools,
    services, organisations, topics → cloud_allowed. Applied at the gate: a class only ever gets stricter."""
    a = attributes or {}
    if a.get("is_self"):
        return "cloud_allowed"                    # the owner himself: his rules decide what is served
    if any(k in a for k in PERSONAL_ATTRIBUTES) or entity_type in ("place", "object"):
        return "local_only"
    if entity_type in ("person", "group"):
        return "redacted_cloud"
    return "cloud_allowed"


def tighten_derived_sources(processor='l3.conversation_summary', *, dry_run=True, backup_dir=None):
    """Tighten the class of derived items (and their search chunks) to the strictest class of their sources.

    No source content is modified or printed. (Until 2026-11-09 it also tagged the Hindsight copies; the Hindsight
    tables were dropped in cleanup phase 1.)
    """
    from .db import connection
    from datetime import datetime, timezone
    from pathlib import Path
    import os
    with connection() as conn:
        rows=conn.execute("""select d.item_id,d.privacy_class,d.source_refs,
                    max(case e.privacy_class when 'local_only' then 2 when 'redacted_cloud' then 1 else 0 end) source_rank
                from core.derived_items d join lateral unnest(d.source_event_ids) r(eid) on true
                join core.events e on e.event_id=r.eid where d.derived_by=%s
                group by d.item_id having max(case e.privacy_class when 'local_only' then 2 when 'redacted_cloud' then 1 else 0 end)
                  > case d.privacy_class when 'local_only' then 2 when 'redacted_cloud' then 1 else 0 end""",(processor,)).fetchall()
        ids=[r['item_id'] for r in rows]
        chunks=conn.execute("select chunk_id,privacy_class from search.chunks where kind='derived' and ref_id=any(%s)",(ids,)).fetchall() if ids else []
        out={'dry_run':dry_run,'items':len(ids),'search_chunks':len(chunks)}
        if dry_run or not ids:return out
        if backup_dir is None:raise ValueError('backup_dir required before privacy changes')
        folder=Path(backup_dir);folder.mkdir(parents=True,exist_ok=True,mode=0o700)
        path=folder/('privacy-before-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as f:json.dump({'derived':rows,'chunks':chunks},f,default=str)
        for r in rows:
            cls=ORDER[r['source_rank']];looser=ORDER[:r['source_rank']]
            conn.execute('update core.derived_items set privacy_class=%s where item_id=%s and privacy_class=any(%s)',(cls,r['item_id'],looser))
            conn.execute("update search.chunks set privacy_class=%s where kind='derived' and ref_id=%s and privacy_class=any(%s)",(cls,r['item_id'],looser))
        conn.execute("""insert into system.audit_log(actor,action,target,details)
                        values ('walter-memory','privacy.tighten_derived_sources',%s,%s::jsonb)""",
                     (processor,json.dumps({**out,'items_changed':[str(i) for i in ids],'backup':str(path)})))
        out['backup']=str(path)
        return out


def cloud_ceiling() -> str:
    """The strictest class a cloud reader (a cloud model's context or call, MCP tools of cloud agents) may read.
    organic.toml [privacy] cloud_context: "cloud_allowed" (the strict rule before 2026-11-03), "redacted_cloud", or
    "local_only" (Monsieur, 2026-11-03: Walter has no local model, all its reasoning is cloud — « oui tout »).
    Classes stay on every row (audit, a future local model, a stricter setting); only who may read them changes.
    What leaves towards a PERSON is decided apart (disclosure.py)."""
    try:
        from . import organic
        c = (organic.settings().get("privacy") or {}).get("cloud_context", "cloud_allowed")
    except Exception:
        c = "cloud_allowed"
    c = c if c in ORDER else "cloud_allowed"
    # A reader started with WALTER_CLOUD_CEILING may only be STRICTER than the setting (never looser): the Builder's
    # understanding investigations on Claude or Gemini (Monsieur, 2026-12-04: « les données local_only ne doivent pas
    # être transmises à Claude ou Gemini »), whatever « oui tout » allows the other cloud readers.
    own = os.environ.get("WALTER_CLOUD_CEILING", "")
    return own if own in ORDER and ORDER.index(own) < ORDER.index(c) else c


class stricter_reader:
    """`with stricter_reader("redacted_cloud"):` everything read and sent to a model in this process is at most that
    class (WALTER_CLOUD_CEILING, tighten-only, restored on exit): one reader of the history on Gemini while Sol keeps the
    setting's ceiling (Monsieur, 2026-12-04: « les données local_only ne doivent pas être transmises à Claude ou Gemini »).
    None = the setting unchanged."""

    def __init__(self, ceiling: str | None):
        self.ceiling, self.before = ceiling, None

    def __enter__(self):
        self.before = os.environ.get("WALTER_CLOUD_CEILING")
        if self.ceiling in ORDER:
            os.environ["WALTER_CLOUD_CEILING"] = self.ceiling
        return self

    def __exit__(self, *exc):
        if self.before is None:
            os.environ.pop("WALTER_CLOUD_CEILING", None)
        else:
            os.environ["WALTER_CLOUD_CEILING"] = self.before
        return False


def raw_local_sources() -> list[str]:
    """organic.toml [privacy] raw_local_sources: sources whose RAW events never reach a cloud reader, whatever the cloud
    ceiling (Monsieur, 2026-12-04, bank statements: « ne transmets pas l'historique bancaire brut à un fournisseur
    externe »). Their rows stay local_only; what cloud readers get is the knowledge computed from them on the VM
    (aggregates, recurring payments…), whose provenance stays checkable."""
    try:
        from . import organic
        v = (organic.settings().get("privacy") or {}).get("raw_local_sources", [])
    except Exception:
        v = []
    return [str(x) for x in v] if isinstance(v, list) else []


def raw_hidden(max_privacy: str) -> list[str]:
    """Sources a reader at `max_privacy` must not see raw: the raw_local_sources for a cloud reader ("cloud_allowed"),
    nothing for a local one. Events, vault objects (the statement file itself) and the search index all apply it
    (2026-12-04: the Revolut CSV in the vault was readable by cloud agents through vault_search and its index chunks)."""
    return raw_local_sources() if max_privacy == "cloud_allowed" else []


def pseudonymise() -> bool:
    """organic.toml [privacy] pseudonymise: redacted_cloud content is pseudonymised before a cloud model sees it
    (default true; Monsieur, 2026-11-03: not needed for now)."""
    try:
        from . import organic
        return bool((organic.settings().get("privacy") or {}).get("pseudonymise", True))
    except Exception:
        return True


def allowed_classes(max_privacy: str) -> list[str]:
    """Classes a caller may read. 'cloud_allowed' = a cloud reader → up to cloud_ceiling(); 'local_only' →
    everything; 'redacted_cloud' → cloud_allowed and redacted_cloud."""
    if max_privacy == "cloud_allowed":
        max_privacy = cloud_ceiling()
    return ORDER[: ORDER.index(max_privacy) + 1]


def mask_secrets(text: str | None) -> str | None:
    """Credentials (passwords, codes, keys, IBAN, cards) are masked in place — the message stays readable, the value
    never reaches a model (Monsieur's rule: credentials live in Bitwarden only)."""
    if not text:
        return text
    from .logs import mask
    return scrub_knowledge(mask(text))    # 05/12/2026: + IBAN, codes, tokens, login pairs (the docstring promised IBAN)


# Knowledge and understanding (cognitive memory) never hold a credential value (Monsieur, 05/12/2026: « les mots de passe,
# clés API, codes d'accès et autres secrets d'authentification ne doivent pas faire partie de la mémoire cognitive »).
# The original message keeps its text (readers mask it); the knowledge keeps the fact (« son mot de passe Wi-Fi est
# «secret» ») without the value. Statements found by the 05/12 audit: a Wi-Fi password, an app code, a restore token,
# a login identifier, a login/password pair and IBANs that escaped mask() (no IBAN rule there).
# A value worth hiding is not an ordinary word: it holds a digit, a capital after the first letter, or a symbol
# (« est visible », « déjà disponible » are not passwords).
_VAL = r"(?=[^\s«]*(?:\d|[^\w\s«](?=[^\s«.,;:!?)»\"'])|(?-i:\w[A-Z])))"   # a symbol inside the value, not its full stop
_KNOWLEDGE_SECRETS = [
    # « mot de passe (Wi-Fi) est X », « password for the box: X » — up to three words between the noun and the value
    re.compile(r"(?i)\b(?:mot de passe|password|passwd|mdp|passcode|code pin|pin code|code secret|code d'accès|access code)"
               r"\b(?:[ \t]+[\w'’-]+){0,3}?[ \t]*(?:\best\b|\bis\b|=|:|:=)[ \t]*[«\"'(]?(?!«)" + _VAL + r"(\S{4,}?)[»\"')]?(?=[\s.,;]|$)"),
    # « le code 1234 pour l'application », « code/identifiant AB12… » (never a postal, promo or source code)
    re.compile(r"(?i)\bcodes?(?:/[\w-]+)?(?![ \t]+(?:postal|promo|source|python|de réduction|du projet|naf|ape|iata))"
               r"(?:[ \t]+(?:d'accès|secret|confidentiel|otp))?[ \t]*:?[ \t]+[«\"'(]?(?!«)(?![A-Z]{3,}-)([A-Za-z0-9-]*\d[A-Za-z0-9-]{3,})\b"),   # not a named marker (PIVOINE-…)
    # « le code de la porte est 4829 », « le digicode est … », « son code PIN est le … » (05/12: a code named, then « est »)
    re.compile(r"(?i)\b(?:digi)?codes?\b(?![ \t]+(?:postal|promo|source|python|de réduction|du projet|naf|ape|iata|d['’]erreur|"
               r"erreur|error|http|statut|status|couleur|vestimentaire|civil|pénal|du travail|de la route|barre|qr))"
               r"(?:[ \t]+[\w'’-]+){0,4}?[ \t]+(?:est|is|=|:)(?:[ \t]+(?:le|la|l['’]))?[ \t]*[«\"'(]?(?!«)(?![A-Z]{3,}-)"
               r"([A-Za-z0-9-]*\d[A-Za-z0-9-]{3,})\b"),
    # a restore / access / reset token or jeton
    re.compile(r"(?i)\b(?:jeton|token)s?\b[^\n«]{0,40}?(?<![\w/.@-])\(?(?!«)([A-Za-z0-9_.-]*\d[A-Za-z0-9_.-]{15,}[A-Za-z0-9])"),
    # « identifiants abc/abc », « identifiants par défaut abc/abc » — a login/password pair (not a path)
    re.compile(r"(?i)\b(?:identifiants?|credentials?)\b(?:[ \t]+[\w'’-]+){0,3}?[ \t]*:?[ \t]*\(?(?![«~.])"
               r"((?=[^\s)]*[\d@!#$%&*]|(?-i:[a-z]{2,12}[ \t]?/[ \t]?[a-z]{2,12})(?![\w/]))[\w@.+-]{2,40}[ \t]?/[ \t]?[^\s/)]{2,40})"
               r"(?=[\s).,;]|$)"),
    # a login identifier with a digit (« identifiant Free Mobile 12345678 », « identifiant Pôle emploi 1234567A »)
    re.compile(r"(?i)\bidentifiants?\b(?![ \t]+(?:num[ée]rique|instagram|d['’]entit[ée]|entity|gmail|google|apple|e-?mail|mail|de messagerie))(?:[ \t]+[\w'’-]+){0,3}?[ \t]*:?[ \t]*\(?(?!«)"
               r"(?<![\w-])(?![0-9a-f]{8}-[0-9a-f]{4}-)([A-Za-z0-9]*\d[A-Za-z0-9]{5,})\b(?![-@.]\w)"),   # not a uuid, not an e-mail   # not a uuid
    # IBAN: named, or in its printed groups of four
    re.compile(r"(?i:\biban\b)[^\n«]{0,30}?\b([A-Z]{2}\d{2}(?:[ \t]?[A-Z0-9]{4}){2,7}(?:[ \t]?[A-Z0-9]{1,3})?)\b"),
    re.compile(r"\b([A-Z]{2}\d{2}(?: [A-Z0-9]{4}){3,7}(?: [A-Z0-9]{1,3})?)\b"),
]


def scrub_knowledge(text: str | None) -> str | None:
    """What knowledge, views and understanding may hold (05/12/2026): every credential shape of the write door
    (scrub_credentials: API and private keys, vault values), the masks of logs (variables, JSON, bearer, JWT, URL
    credentials), one-time codes, CVV, and the statements above. The password rule of mask() is replaced by the stricter
    one above (it hid « le mot de passe est stocké… »). Idempotent."""
    if not text:
        return text
    from .logs import _EXTRA_SECRETS
    text = scrub_credentials(text) or text
    pats = dict(SECRET_PATTERNS)
    text = pats["otp"].sub(lambda m: re.sub(r"\d{3,8}$", "«secret:code»", m.group()), text)
    text = pats["cvv"].sub(lambda m: re.sub(r"\d{3,4}$", "«secret:code»", m.group()), text)
    text = _EXTRA_SECRETS[0][1].sub(lambda m: m.group(1) + m.group(2) + "«secret»", text)
    text = _EXTRA_SECRETS[1][1].sub(lambda m: m.group(1) + "«secret»" + m.group(3), text)
    text = _EXTRA_SECRETS[2][1].sub(lambda m: m.group(1) + " «secret»", text)
    text = _EXTRA_SECRETS[3][1].sub("«secret:jwt»", text)
    text = _EXTRA_SECRETS[4][1].sub(lambda m: m.group(1) + "«secret»" + m.group(3), text)
    for rx in _KNOWLEDGE_SECRETS:
        text = rx.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)] + "«secret»" + m.group(0)[m.end(1) - m.start(0):]
                      if "«" not in m.group(1) and "»" not in m.group(1) and "«secret" not in m.group(0) else m.group(0), text)
    text = CARD.sub(lambda m: "«secret:card»" if CARD_CONTEXT.search(text) else m.group(0), text)
    return text


def model_may_receive(cls: str | None) -> bool:
    """May a cloud model CALL receive data of this class? redacted_cloud always could (pseudonymised when
    pseudonymise() is on); local_only only when the cloud ceiling allows it (no local model: « oui tout »)."""
    return (cls or "local_only") != "local_only" or cloud_ceiling() == "local_only"


def model_classes() -> list[str]:
    return [c for c in ORDER if model_may_receive(c)]


def cloud_readable(cls: str | None) -> bool:
    return (cls or "local_only") in allowed_classes("cloud_allowed")


# ───────────────────────── detectors (deterministic, L0) ─────────────────────────
def _luhn(digits: str) -> bool:
    d = [int(x) for x in digits][::-1]
    return (sum(d[0::2]) + sum(sum(divmod(2 * x, 10)) for x in d[1::2])) % 10 == 0


SECRET_PATTERNS = [
    ("api_key", re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|sk-or-v1-[a-f0-9]{32,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{30,}"
                           r"|github_pat_[A-Za-z0-9_]{30,}|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|glpat-[A-Za-z0-9_-]{20,}"
                           # 03/12/2026: providers W.Alter uses or may use (an Artificial Analysis key pasted on 28/10 had none of
                           # the shapes above and entered history before it was in the vault)
                           r"|aa_[A-Za-z0-9]{24,}|r8_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{30,}|gsk_[A-Za-z0-9]{40,}|xai-[A-Za-z0-9]{40,}"
                           r"|pplx-[A-Za-z0-9]{40,}|tvly-[A-Za-z0-9_-]{20,}|fc-[a-f0-9]{32}|[sr]k_(?:live|test)_[A-Za-z0-9]{20,}"
                           r"|whsec_[A-Za-z0-9]{20,}|ya29\.[A-Za-z0-9_-]{30,}|1//0[A-Za-z0-9_-]{30,})\b")),
    # any long random token a few words after « clé / key / token / secret… » (a provider whose shape is unknown): the
    # value is masked, the sentence stays. Checked by _random_token (mixed characters, not a UUID, a path or a word).
    ("context_key", re.compile(r"(?i)\b(?:cl[ée]f?s?|keys?|api[ _-]?keys?|tokens?|secrets?|bearer|credentials?|identifiants?)\b"
                               r"(?P<gap>[^\n]{0,40}?)(?<![\w/.@-])(?P<tok>[A-Za-z0-9][A-Za-z0-9_-]{19,}[A-Za-z0-9])(?![\w/@-]|\.\w)")),
    # the whole block, not only its first line (24/12/2026); without its end line: the lines of code that follow
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\S]{0,20000}?-----END [A-Z ]*PRIVATE KEY-----"
                               r"|(?:(?:\s|\\[nr])+[A-Za-z0-9+/=]{16,})*)|AGE-SECRET-KEY-1[0-9A-Z]{20,}")),
    ("password_stmt", re.compile(r"(?i)\b(mot de passe|password|passwd|mdp|pwd|passcode|code pin|pin code|code secret)\b\s*"
                                 r"(?:est|is|=|:|:=)\s*\S{4,}")),
    ("otp", re.compile(r"(?i)\b(code de (?:vérification|verification|confirmation)|verification code|OTP|2FA)\b\D{0,20}\b\d{4,8}\b")),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}\b")),
    ("cvv", re.compile(r"(?i)\b(cvv|cvc|cryptogramme)\b\D{0,10}\b\d{3,4}\b")),
]
CARD = re.compile(r"(?<![\d][ -])(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,4}(?![ -]?\d)")   # printed card, not a list
CARD_CONTEXT = re.compile(r"(?i)\b(carte|card|visa|mastercard|amex|\bcb\b|cvv|expir)")
CARD_BARE = re.compile(r"\b\d{13,19}\b")

CATEGORY_PATTERNS = {
    "identity_doc": re.compile(r"(?i)\b(num[ée]ro de passeport|passport (?:number|no)|n[°o] de s[ée]curit[ée] sociale|"
                               r"social security number|carte d'identit[ée] n|permis de conduire n)\b"),
    "health": re.compile(r"(?i)\b(m[ée]decin traitant|mon m[ée]decin|ordonnance m[ée]dicale|ordonnance|prescription m[ée]dicale|"
                         r"h[ôo]pital|hospitali[sz]\w*|urgences m[ée]dicales|maladie|sympt[ôo]mes?|traitement m[ée]dical|"
                         r"psychiatr\w*|psychologue|antid[ée]presseurs?|antidepressants?|th[ée]rapeute|kin[ée]sith[ée]rapeute|"
                         r"s[ée]ropositi\w*|\bVIH\b|\bHIV\b|cancer|chimioth[ée]rapie|prise de sang|blood test|"
                         r"rendez-vous m[ée]dical|my doctor|mon dentiste|bless[ée] au|douleur (?:au|à la|aux) )"),
    "intimate": re.compile(r"(?i)\b(nudes?|nue?s?\b(?: photo)?|photos? (?:sexy|coquines?|hot)|sexting|sex ?tape|porn\w*|"
                           r"orgasm\w*|blowjob|sexe|sexuel\w*|sexy|baiser|baise[rz]?\b|coucher avec|plan cul|"
                           r"fesses|seins|cul\b|bite\b|chatte\b|nichons|lingerie|horny|fuck(?:ing)? (?:me|her|you)|"
                           r"dick\b|pussy|boobs|tits\b|ass\b|cum\b|threesome|plan à trois|escort\w*|onlyfans|"
                           r"\d(?:[.,]5)?/5 (?:seins|cul|fesses|visage|body|corps))"),
    "finance": re.compile(r"(?i)\b(relev[ée] bancaire|bank statement|virement de \d|wire transfer|solde (?:du compte|bancaire)|"
                          r"account balance|d[ée]claration d'imp[ôo]ts|tax return|salaire de \d|salary of \d)\b"),
}


_UUID = re.compile(r"(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _random_token(tok: str, gap: str = "") -> bool:
    """A credential-like token: long, no UUID, and random-looking — digits mixed with letters, or upper and lower case
    alternating often (a camelCase name switches case once a word, a key about every other letter), or a short provider
    prefix. A bare hexadecimal string (a commit, a hash) counts only right after the word (« clé : 9f86… »). Words joined
    by dashes (« walter-memory-gateway ») never."""
    if len(tok) < 20 or _UUID.match(tok):
        return False
    prefixed = bool(re.match(r"^[A-Za-z]{2,5}[_-]", tok))
    body = re.sub(r"^[A-Za-z]{2,5}[_-]", "", tok)
    parts = re.split(r"[_-]", body)
    if len(parts) > 2 and all(p.isalpha() and p.islower() for p in parts) or max(len(p) for p in parts) < 16:
        return False
    if re.fullmatch(r"[0-9a-f]+", body):
        return len(gap.strip(" :=«»\"'est")) == 0 and len(gap) <= 12
    letters = re.sub(r"[^A-Za-z]", "", body)
    switches = sum(a.isupper() != b.isupper() for a, b in zip(letters, letters[1:])) / max(1, len(letters) - 1)
    digits = bool(re.search(r"\d", body)) and bool(letters)
    return prefixed and (digits or switches >= 0.2) or digits and len(body) >= 24 or switches >= 0.35


def scrub_credentials(text: str | None) -> str | None:
    """Before storage (core.events write door, walter_logs): API keys, private keys and any vault value are masked —
    a key has no use in memory, and history cannot be edited afterwards. Passwords stated in a sentence, one-time codes,
    IBAN and cards stay to their readers (mask_secrets), as before."""
    if not text:
        return text
    for name, rx in SECRET_PATTERNS:
        if name in ("api_key", "private_key"):
            text = rx.sub(f"«secret:{name}»", text)
        elif name == "context_key":
            text = rx.sub(lambda m: m.group(0)[: m.start("tok") - m.start(0)] + "«secret:api_key»"
                          if _random_token(m["tok"], m["gap"]) else m.group(0), text)
    from .logs import vault_scrub
    return vault_scrub(text)


def _vault_value(text: str) -> bool:
    """A value of the owner's vault, whatever its shape (17/11/2026: a provider key pasted in a message has no known
    prefix; mask_secrets scrubbed it, detect did not see it, so a reader that masks only what detect flags let it
    through). Value-free fingerprints of walter-secrets; fail-open to the patterns without the index."""
    try:
        from walter_secrets import fingerprints
    except ImportError:
        return False
    try:
        return fingerprints.scrub(text) != text
    except Exception:  # noqa: BLE001 — an unreadable index never blocks a detection
        return False


def detect(text: str | None) -> list[tuple[str, str]]:
    """Return [(category, rule)] for the content. Never returns the matched text."""
    if not text:
        return []
    found = [("secret", name) for name, rx in SECRET_PATTERNS
             if (any(_random_token(m["tok"], m["gap"]) for m in rx.finditer(text)) if name == "context_key" else rx.search(text))]
    if _vault_value(text):
        found.append(("secret", "vault_value"))
    candidates = list(CARD.finditer(text))
    # bare digit runs only count right after a card word (e.g. "carte: 4111…", "card_number 4111…")
    candidates += [m for m in CARD_BARE.finditer(text) if CARD_CONTEXT.search(text[max(0, m.start() - 40):m.start()])]
    for m in candidates:
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn(digits):
            found.append(("secret", "card_number")); break
    found += [(cat, cat) for cat, rx in CATEGORY_PATTERNS.items() if rx.search(text)]
    return found


# ───────────────────────── policies ─────────────────────────
def _load(conn) -> None:
    global _policies, _policies_at, _source_defaults
    if _policies and time.time() - _policies_at < 60:
        return
    _policies = conn.execute("select name, match, class from privacy.policies where enabled").fetchall()
    _source_defaults = {r["source"]: r["privacy_default"] for r in
                        conn.execute("select source, privacy_default from core.sources").fetchall()}
    _policies_at = time.time()


def _matches(match: dict, facts: dict) -> bool:
    for k, v in match.items():
        fv = facts.get(k)
        if k == "mime_prefix":
            if not (facts.get("mime") or "").startswith(v):
                return False
        elif k == "category":
            if v not in facts.get("categories", ()):
                return False
        elif isinstance(v, list):
            if fv not in v:
                return False
        elif str(fv) != str(v):
            return False
    return True


def classify(conn, facts: dict) -> tuple[str, list[dict]]:
    """facts: source, source_account, event_type, thread_id, identity_id, kardex_contact_id, mime, object_kind,
    categories (detected). Returns (class, matched policies)."""
    _load(conn)
    hits = [p for p in _policies if _matches(p["match"], facts)]
    cls = strictest(_source_defaults.get(facts.get("source"), "cloud_allowed"), *(p["class"] for p in hits))
    return cls, hits


def classify_event(conn, event: dict) -> str:
    detections = detect(event.get("content")) + detect(json.dumps(event.get("payload") or {}, ensure_ascii=False)
                                                        if event.get("payload") else None)
    facts = {"source": event.get("source"), "source_account": event.get("source_account") or "",
             "event_type": event.get("event_type"), "thread_id": event.get("thread_id"),
             "categories": {c for c, _ in detections}}
    cls, _ = classify(conn, facts)
    ref = f"{event.get('source')}:{event.get('source_id')}"
    for cat, rule in dict.fromkeys(detections):
        conn.execute("""insert into privacy.detections (target_type, target_ref, category, rule, action)
                        values ('event', %s, %s, %s, %s)""",
                     (ref, cat, rule, "flagged_for_purge" if cat == "secret" else "classified_" + cls))
    return cls


# ───────────────────────── reversible pseudonymisation ─────────────────────────
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\w)\+?\d[\d .-]{7,}\d(?!\w)")
URL_TOKEN = re.compile(r"([?&](?:token|key|sig|code|session)=)[^&\s]+", re.I)


# Do not pseudonymise an ISO calendar date/time or canonical UUID as a phone number. Validate
# dates rather than skipping arbitrary numbers with hyphens, and search around whole spans so
# a valid neighbouring phone number still redacts. This is only the pseudonymisation pass.
_NON_PHONE_SPAN = re.compile(
    r"(?<![\w+])(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|"
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:[.,][0-9]{1,9})?)?"
    r"(?:Z|[+-][0-9]{2}:?[0-9]{2})?)?)(?![\w])", re.I,
)


def _redact_phones(text: str, replacement) -> str:
    out, cursor = [], 0
    for m in _NON_PHONE_SPAN.finditer(text):
        value = m.group()
        if not (len(value) == 36 and value[8] == "-"):
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
            except ValueError:
                continue
        out.extend((PHONE.sub(replacement, text[cursor:m.start()]), value))
        cursor = m.end()
    out.append(PHONE.sub(replacement, text[cursor:]))
    return "".join(out)


def redact(text: str, names: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """Replace e-mails, phone numbers, URL tokens and the given person names by placeholders.
    Returns (redacted_text, mapping placeholder → original); the mapping must never leave the VM."""
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}

    def sub(kind: str, original: str) -> str:
        for k, v in mapping.items():
            if v == original:
                return k
        counters[kind] = counters.get(kind, 0) + 1
        ph = f"[{kind}_{counters[kind]}]"
        mapping[ph] = original
        return ph

    text = URL_TOKEN.sub(lambda m: m.group(1) + sub("TOKEN", m.group(0)[len(m.group(1)):]), text)
    text = EMAIL.sub(lambda m: sub("EMAIL", m.group()), text)
    text = _redact_phones(text, lambda m: sub("PHONE", m.group()))
    for name in sorted({n for n in names or [] if n and len(n) >= 2}, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", lambda m: sub("PERSON", m.group()), text)
    return text, mapping


def restore(text: str, mapping: dict[str, str]) -> str:
    for ph, original in mapping.items():
        text = text.replace(ph, original)
    return text


def rescan(batch: int = 5000) -> dict:
    """Re-run detectors over stored rows and TIGHTEN privacy classes where needed (never loosen).
    Events: allowed by the append-only trigger (privacy_class tightening only). Derived items and search chunks too."""
    from .db import connection
    out = {"events": 0, "derived": 0, "chunks": 0}
    for table, key, text_sql, ref_sql, target in (
            ("core.events", "event_id", "coalesce(content,'') || ' ' || payload::text", "source || ':' || source_id", "event"),
            ("core.derived_items", "item_id", "content", "item_id::text", "derived"),
            ("search.chunks", "chunk_id", "text", "chunk_id::text", None)):
        last = None
        while True:
            with connection() as conn:
                rows = conn.execute(f"""select {key} as k, {text_sql} as t, privacy_class as cls, source_x as src, {ref_sql} as ref
                                        from (select *, {'source' if table != 'core.derived_items' else 'derived_by'} as source_x
                                              from {table}) x
                                        where privacy_class <> 'local_only' {'and ' + key + ' > %s' if last is not None else ''}
                                        order by {key} limit %s""",
                                    ((last, batch) if last is not None else (batch,))).fetchall()
                if not rows:
                    break
                last = rows[-1]["k"]
                for r in rows:
                    det = detect(r["t"])
                    if not det:
                        continue
                    cls, _ = classify(conn, {"source": r["src"], "categories": {c for c, _ in det}})
                    cls = strictest(cls, r["cls"])
                    if cls != r["cls"]:
                        conn.execute(f"update {table} set privacy_class = %s where {key} = %s", (cls, r["k"]))
                        out[{"core.events": "events", "core.derived_items": "derived", "search.chunks": "chunks"}[table]] += 1
                        if target:
                            for cat, rule in dict.fromkeys(det):
                                conn.execute("""insert into privacy.detections (target_type, target_ref, category, rule, action)
                                                values (%s, %s, %s, %s, %s)""",
                                             (target, r["ref"], cat, rule, "flagged_for_purge" if cat == "secret" else "classified_" + cls))
    return out


_MEDIA_DATA_URI = re.compile(r"^data:(?:image|audio|video)/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=\r\n]+$", re.I)


def mask_tree(value):
    """mask_secrets on every string of a row / payload (dicts, lists): what leaves Memory for a model never carries a
    credential, whatever field it sits in (05/12/2026, owner: « le masquage doit intervenir avant la transmission »).
    Binary media data URIs (data:image|audio|video/...;base64,<pure-base64>) are never regex-rewritten, otherwise
    random 40-char base64 runs matching token regexes get replaced by UTF-8 «secret:...» and corrupt the image payload."""
    if isinstance(value, str):
        if value.startswith("data:") and ";base64," in value[:64] and _MEDIA_DATA_URI.fullmatch(value):
            return value
        return mask_secrets(value)
    if isinstance(value, list):
        return [mask_tree(v) for v in value]
    if isinstance(value, dict):
        return {k: mask_tree(v) for k, v in value.items()}
    return value


# Discretion ≠ confidentiality (Monsieur, 05/12/2026): his sentimental, affective, emotional and sexual life is read,
# extracted and understood like any other dimension, but shown to a model only when the interaction touches it — never
# injected by default with the rest of a portrait or a person's analysis. Deterministic, neutral vocabulary (how an
# understanding writes it) plus the explicit words of the "intimate" category. No class change: who may read is the
# policy's business; this decides only when it is worth showing.
DISCREET = re.compile(
    r"(?i)\b(vies? (?:sentimentale|amoureuse|affective|intime|sexuelle|[ée]motionnelle)s?|sentimental\w*|amoureu\w*|"
    r"romanti\w*|intimit[ée]s?|relations? intimes?|sexualit[ée]|libido|s[ée]duction|drague\w*|dragu[ée]r?|flirt\w*|"
    r"crush|attirance|(?:sites?|appli\w*) de rencontres?|tinder|bumble|hinge|grindr|happn|"
    r"rupture(?! de stock| conventionnelle| de contrat)|infid[ée]lit[ée]|tromp(?:é|ée|er|ait)\b|petite amie|petit ami|"
    r"(?:mon|son|une|leur) ex\b|ex-(?:copine|petite|compagne|femme|mari|copain)|c[ée]libat\w*|"
    r"affecti(?:f|ve|ves|fs|vité)|[ée]motionnel\w*|[ée]motions?)")


def discreet(*texts: str | None) -> bool:
    """True when a text belongs to his intimate sphere (see DISCREET)."""
    t = " ".join(x for x in texts if x)
    return bool(t) and bool(DISCREET.search(t) or CATEGORY_PATTERNS["intimate"].search(t))


HELD_NOTE = ("- ({n} ligne(s) de vie intime/affective non montrée(s) : pas en jeu dans ce message ; memory_view / "
             "memory_search les donnent si la demande en a réellement besoin)")


def hold_discreet(text: str, *gate: str | None) -> tuple[str, int]:
    """(text, lines held): every line of his intimate sphere (with the lines indented under it) is left out when the
    gate (the message, the conversation it carries on) does not touch that sphere. Monsieur 05/12/2026: « Les règles
    de confidentialité doivent s'appliquer à l'ensemble des blocs de Context, pas uniquement au portrait. » Headings
    stay; the note says how many lines were held and where to read them."""
    if not text or discreet(*gate):
        return text, 0
    out, held, under = [], 0, None
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if under is not None and line.strip() and indent > under:
            held += 1
            continue
        under = None
        if not line.lstrip().startswith("#") and discreet(line):
            held += 1
            under = indent
            continue
        out.append(line)
    if held:
        out.append(HELD_NOTE.format(n=held))
    return "\n".join(out), held
