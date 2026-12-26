"""The Router's providers and what is left on each (Monsieur 01/12: « un onglet pour les providers avec les crédits
restants pour chaque »). Prepaid API accounts: their balance read live on their own account endpoint (free: never a
generation, never a billed token, same rule as `execution.probe`), what Walter spent there over 7 days (gateway journal,
costs the provider reported or the gateway estimated) and how long the balance lasts at that pace. Subscriptions: the
share of this week's quota left (plan/consumption.py). Providers that expose no balance say so, never a guessed number.
Reading only: the routing state stays models.provider_status, written by the cycle and the guardian."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from walter_router import instance
from walter_router.serve.execution import UA
from walter_router.serve.media_exec import KIE_USD_PER_CREDIT

LOW_USD = 5.0          # same first step as the guardian's credit warning (guardian/checks.py CREDIT_STEPS_USD)
SPEND_DAYS = 7
LASTS_DAYS = 60      # a balance under LOW_USD that still lasts this long at the current pace is not « bas »
MAX_DAYS = 366       # beyond a year the pace says nothing: shown « plus d’un an »
TIMEOUT = 15

# id, name shown, journal providers whose spend counts against this balance, what the account pays for
PREPAID = [
    ("openrouter", "OpenRouter", ("openrouter",), "Modèles revendus (texte, image, vidéo), dernier recours payant"),
    ("kie", "Kie", ("kie", "kie-codex", "kie-gemini", "kie-media"), "Claude, GPT, Gemini et médias (image, vidéo, musique) à prix réduit"),
    ("nanogpt", "NanoGPT", ("nanogpt",), "Modèles non censurés"),
    ("nace", "Nace", ("nace",), "Décision Drex Max (secours du poste décision)"),
    ("liquid", "Liquid", ("liquid",), "Décision D1.2 Ultra (poste décision)"),
    ("google-ai-studio", "Google AI Studio", ("google-ai-studio",), "Appels vocaux Telegram (Gemini Live)"),
]
SUBSCRIPTION_PROVIDER = {"openai-plus": "Codex (ChatGPT)", "anthropic-pro": "Claude", "anthropic-pro-2": "Claude",
                         "google-ai-pro": "Antigravity (Google)"}


def _get(url: str, headers: dict, data: bytes | None = None) -> dict:
    with urlopen(Request(url, data=data, headers={"User-Agent": UA, **headers}), timeout=TIMEOUT) as resp:  # noqa: S310 (fixed endpoints)
        return json.loads(resp.read())


def _key(name: str) -> str:
    return instance.secret_value(name) or ""


def _openrouter() -> dict:
    c = _get("https://openrouter.ai/api/v1/credits", {"Authorization": f'Bearer {_key("OPENROUTER_API_KEY")}'})["data"]
    return {"left_usd": round(c["total_credits"] - c["total_usage"], 4), "note": f'{c["total_credits"]:.2f} $ achetés au total'.replace(".", ",")}


def _kie() -> dict:
    body = _get("https://api.kie.ai/api/v1/chat/credit", {"Authorization": f'Bearer {_key("KIE_API_KEY")}'})
    credit = body.get("data")
    if body.get("code") != 200 or not isinstance(credit, (int, float)):
        raise ValueError(f'réponse inattendue : {str(body.get("msg"))[:80]}')
    return {"left_usd": round(credit * KIE_USD_PER_CREDIT, 4), "left_native": f"{credit:g} crédits".replace(".", ","),
            "note": f"1 crédit = {KIE_USD_PER_CREDIT:g} $".replace(".", ",")}


def _nanogpt() -> dict:
    d = _get("https://api.nano-gpt.com/api/check-balance", {"x-api-key": _key("NANOGPT_API_KEY")}, data=b"")
    raw = d.get("usd_spendable_balance")
    if raw is None:
        raw = d.get("usd_balance")
    return {"left_usd": None if raw is None else round(float(raw), 4)}


def _nace() -> dict:
    d = _get("https://console.nace.ai/v1/balance", {"Authorization": f'Bearer {_key("NACE_API_KEY")}'})
    out = {"left_usd": round(float(d["available_usd"]), 4)}
    if d.get("held_usd"):
        out["note"] = f'{d["held_usd"]:g} $ réservés'.replace(".", ",")
    return out


READERS = {"openrouter": _openrouter, "kie": _kie, "nanogpt": _nanogpt, "nace": _nace}
UNREADABLE = {"liquid": "Liquid n’expose pas son solde par API",
              "google-ai-studio": "facturé par Google, solde non exposé par l’API"}


def spend(days: int = SPEND_DAYS, path=None) -> dict[str, float]:
    """USD spent per journal provider over `days` (gateway journal; calls without a known cost count 0, so this is a
    floor). Kie's Codex models are counted under kie-codex, as everywhere in the Router."""
    from walter_router.serve.execution import _journal_provider
    try:
        path = path or instance.gateway_journal()
        fh = open(path, "rb")  # noqa: SIM115
    except (OSError, KeyError, ValueError):
        return {}
    horizon = time.time() - days * 86400
    out: dict[str, float] = {}
    with fh:
        for raw in fh:
            if b'"cost_usd"' not in raw:
                continue
            try:
                e = json.loads(raw)
                at = e.get("at")
                t = float(at) if isinstance(at, (int, float)) else datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
            except (ValueError, TypeError):
                continue
            if t < horizon or e.get("event") or not e.get("provider") or not e.get("cost_usd"):
                continue
            p = _journal_provider(e)
            out[p] = out.get(p, 0.0) + float(e["cost_usd"])
    return out


def _state(left: float | None, readable: bool, error: str | None, days_left: float | None = None) -> str:
    """« Bas » = under LOW_USD and not lasting LASTS_DAYS at the current pace (a small balance barely used is fine)."""
    if error:
        return "unknown"
    if not readable or left is None:
        return "unreadable"
    if left <= 0:
        return "empty"
    return "low" if left < LOW_USD and (days_left is None or days_left < LASTS_DAYS) else "ok"


def items(conn=None, live: bool = True) -> dict:
    """{providers: [...prepaid], subscriptions: [...], read_at}. live=False (page build, tests) reads no endpoint:
    balances then come from the last free check stored in models.provider_status when it carries one."""
    stored = {}
    if conn is not None:
        import re
        for r in conn.execute("select provider, ok, detail, checked_at from models.provider_status"):
            m = re.search(r"crédit(?: épuisé :)? (-?[\d.]+) (\$|crédits)", r["detail"] or "")
            if m:
                v = float(m.group(1))
                stored[r["provider"]] = (v * KIE_USD_PER_CREDIT if m.group(2) == "crédits" else v, r["checked_at"])
    used = spend()
    out = []
    for pid, name, journal, role in PREPAID:
        row = {"id": pid, "name": name, "role": role, "left_usd": None, "left_native": None, "note": UNREADABLE.get(pid),
               "readable": pid in READERS, "error": None, "read_at": None,
               "spent_7d_usd": round(sum(used.get(j, 0.0) for j in journal), 4)}
        if pid in READERS and live:
            try:
                row.update(READERS[pid]())
                row["read_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            except HTTPError as exc:
                row["error"] = f"HTTP {exc.code}"
            except Exception as exc:  # noqa: BLE001 — one provider down never hides the others
                row["error"] = type(exc).__name__
        elif pid in READERS and pid in stored:
            row["left_usd"], at = round(stored[pid][0], 4), stored[pid][1]
            row["read_at"] = at.astimezone(timezone.utc).isoformat(timespec="seconds") if at else None
        daily = row["spent_7d_usd"] / SPEND_DAYS
        row["days_left"] = (min(round(row["left_usd"] / daily, 1), MAX_DAYS)
                            if row["left_usd"] is not None and row["left_usd"] > 0 and daily > 0 else None)
        row["state"] = _state(row["left_usd"], row["readable"], row["error"], row["days_left"])
        out.append(row)
    subs = []
    if conn is not None:
        from walter_router.plan import consumption
        try:
            for p in consumption.weekly(conn, weeks=1):
                c = p.get("current") or {}
                subs.append({"id": p["id"], "name": p["name"], "provider": SUBSCRIPTION_PROVIDER.get(p["id"], ""),
                             "measured": bool(p.get("measured")), "left_percent": c.get("left_percent"),
                             "days_to_reset": c.get("days_to_reset"), "api_value_left_usd": c.get("api_value_left_usd")})
        except Exception:  # noqa: BLE001 — the prepaid part still answers
            subs = []
    return {"providers": out, "subscriptions": subs, "low_usd": LOW_USD, "spend_days": SPEND_DAYS,
            "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
