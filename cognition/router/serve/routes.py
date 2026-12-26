"""Ordered providers of the selected model, media provider routes, service poste ids and the free-text entry.
Availability never authorises an undeclared text model: a tier's declared quota pin, then the owner's declared rule
`subscription_substitutes` (06/12/2026: another subscription model before paying; since 22/12/2026 in the owner's order,
`levels.<tier>.fallbacks`, and for the specialised tasks too, `specialists`).
"""
from __future__ import annotations

from walter_router.analysis import knowledge
from walter_router.serve import choose, execution, intent

OBLITERATED_FALLBACKS = 3   # models tried after the best unrestricted one


def with_execution(conn, out: dict) -> dict:
    """Add the selected model's ordered providers; availability never authorises another model."""
    task = conn.execute("select interface, requirements, modes from models.tasks where task = %s", (out.get("task"),)).fetchone()
    modes = list((task or {}).get("modes") or []) + choose.INPUTS.get(out.get("require") or "", [])
    if out.get("model_id") and task and task["interface"] == "chat":
        background = (out.get("follows") or {}).get("task") == "general" and out.get("task") != "general"
        usage = "background" if background else "interactive"   # level postes (summaries, memory) may use flex hosts
        out["execution"] = execution.routes(conn, out["model_id"], out.get("variant") or "",
                                            preferred=out.get("provider"), usage=usage, modes=modes)
        if out.get("require") == "obliterated":   # its fallbacks: the next unrestricted models, never a standard one
            for alt in (out.get("alternatives") or [])[:OBLITERATED_FALLBACKS]:
                out["execution"] += [{**r, "model_id": alt["model_id"]} for r in
                                     execution.routes(conn, alt["model_id"], "", usage=usage, modes=modes)]
        level = (out.get("follows") or {}).get("level") or (out.get("level") if out.get("task") == "general" else None)
        spent_pin = knowledge.level_when_quota_spent("general", level) if level else None
        if spent_pin and execution.subscription_exhausted(out["execution"]):
            # the owner's quota rule (2026-11-16): the tier model runs on its subscription while the quota lasts; once
            # every account is spent, the model the owner adopted for that case takes over instead of paying the
            # API price — a declared substitute, never an improvised one
            model_id, _, variant = spent_pin.partition("/")
            spent_from = {"model_id": out["model_id"], "variant": out.get("variant"),
                          "accounts": [{"account": (r.get("subscription") or {}).get("account") or r["provider"],
                                        "weekly_percent": (r.get("subscription") or {}).get("quota_used_percent"),
                                        "session_percent": (r.get("subscription") or {}).get("session_used_percent")}
                                       for r in out["execution"] if r.get("access") == "subscription"]}
            out.update(model_id=model_id, variant=variant, quota_switch={
                "from": spent_from, "to": spent_pin,
                "why": f"quota d'abonnement épuisé : niveau {level} sur son modèle de repli déclaré"})
            out["execution"] = execution.routes(conn, model_id, variant, usage=usage, modes=modes)
        special = {} if level or out.get("require") else specialised(conn, out)
        if special.get("reasoning") and any(r.get("access") == "subscription" for r in out["execution"]):
            out["execution"] = [{**r, "reasoning": r.get("reasoning") or special["reasoning"]} for r in out["execution"]]
        if (level or special.get("fallback_level")) and out["execution"]:
            extra = subscription_substitutes(conn, out, level or special["fallback_level"], usage, modes,
                                             special=bool(special))
            if extra:   # after this model's usable subscriptions, before any spent account or paid route
                at = next((i for i, r in enumerate(out["execution"])
                           if r.get("access") != "subscription" or execution.quota_spent(r)), len(out["execution"]))
                out["execution"] = out["execution"][:at] + extra + out["execution"][at:]
                out["subscription_substitutes"] = sorted({f'{r["model_id"]}/{r["variant"]}' for r in extra})
        # Report the effective first route, never the provider from an older ranking.
        out["provider"] = out["execution"][0]["provider"] if out["execution"] else None
        # Availability never authorises another model: try only this model's providers.
        effort = (task["requirements"] or {}).get("reasoning")
        if effort:   # a poste's own reasoning level (voice_assist: minimal, the latency comes first)
            out["execution"] = [{**r, "reasoning": r.get("reasoning") or effort} for r in out["execution"]]
    elif out.get("model_id") and task and task["interface"] in ("rerank", "transcription", "embedding"):
        from walter_router.serve import media_exec  # service postes: modules call OpenRouter with this id (stt, rerank)
        out["openrouter_id"] = media_exec.openrouter_id(conn, out["model_id"])
        if task["interface"] == "transcription" and out["openrouter_id"] and not media_exec.chat_capable(conn, out["model_id"]):
            out["endpoint"] = "transcriptions"   # a dedicated STT model refuses chat/completions (walter-llm translates)
    elif out.get("model_id") and task and task["interface"] in ("video", "image", "audio", "music"):
        from walter_router.serve import media_exec  # media: provider order of the model (the fallback = its next provider; another model only when declared)
        cfg = media_exec._models(conn).get(out["model_id"]) or {}
        mode = {"text_to_video": "t2v", "image_to_video": "i2v", "text_to_image": "t2i", "image_edit": "i2i"}.get(out["task"])
        out["providers"] = media_exec.choose_provider(conn, out["model_id"], task["interface"], None,
                                                      bool((cfg.get("kie") or {}).get(mode)),
                                                      media_exec.openrouter_id(conn, out["model_id"]))
        out["fallback_models"] = media_exec.fallback_models(conn, out["task"], out.get("role"), out["model_id"], mode)
        out["openrouter_id"] = media_exec.openrouter_id(conn, out["model_id"])   # modules calling OpenRouter (stt)
    return out

def specialised(conn, out: dict) -> dict:
    """The owner's rule for specialised tasks when `out` is one: a text task of its own ranking. {} for a text tier, a
    module's internal poste (voice, triage: their latency or their model is the point) and a model named by the caller."""
    rule = knowledge.specialists()
    if not rule or out.get("task") in (None, "general") or out.get("source") == "named":
        return {}
    t = conn.execute("select internal, default_objective from models.tasks where task = %s", (out["task"],)).fetchone()
    if not t or t["internal"] or t["default_objective"] in ("level", "tool"):
        return {}
    # a model no subscription contains was chosen because it is clearly better (`included_bonus`): it is served, paid
    from walter_router.analysis import select as sel
    offers = sel.load_offers(conn, sel.latest_snapshots(conn)).get(out.get("model_id"), [])
    return rule if any(o["interface"] == "chat" and o["access"] == "subscription" for o in offers) else {}


def subscription_substitutes(conn, out: dict, level: str, usage: str, modes: list[str], special: bool = False) -> list[dict]:
    """Routes of other models that do a text tier's work at least as well on a subscription with quota left (owner,
    06/12/2026: « exploiter prioritairement les abonnements disponibles… sans créer de règles de secours
    indépendantes pour chaque composant »; knowledge.json `subscription_substitutes`). When the tier model's own
    subscriptions are spent or refuse a call, the gateway tries these before any paid route, call by call: L1 on
    GPT-6.2 Sol low with ChatGPT spent goes to Gemini 4 Neon low on Google AI Pro (44 AA ≥ 40.6), not to OpenRouter.
    A tier with a declared `fallbacks` list follows it as it stands (22/12/2026: the owner's order, one model per
    subscription); a specialised task tries its fallback tier the same way. Without a list, by score:
    only for text tiers (never an exact model), only models scoring at least the tier model's AA score, cheapest
    real cost first, only their subscription routes whose quota is not spent. Reserved accounts are still refused
    by the gateway per caller (claude_subscription.reserved), so a substitute never takes the engine's account."""
    rule = knowledge.load().get("subscription_substitutes") or {}
    if not rule.get("enabled"):
        return []
    from walter_router.analysis import select as sel
    tier = (out.get("quota_switch") or {}).get("from") or out
    chain = knowledge.level_chain("general", level)
    if special:   # coding, frontend, medical…: the tier's own model first (another account of it may be free)
        pin = (((knowledge.load().get("levels") or {}).get("general") or {}).get(level) or {}).get("pin")
        chain = [p for p in [pin, *chain] if p]
    if chain:
        present = {out.get("model_id"), tier.get("model_id")}
        candidates = [{"model_id": m, "variant": v} for m, _, v in (p.partition("/") for p in chain) if m not in present]
        return _subscription_routes(conn, out, tier, candidates, level, usage, modes, len(candidates))
    points = sel.general_points(conn)
    own = next((p for p in points if p["model_id"] == tier.get("model_id")
                and (p["variant"] or "") == (tier.get("variant") or "")), None)
    if own is None or own.get("score") is None:
        return []
    present = {out.get("model_id"), tier.get("model_id")}
    candidates = sorted((p for p in points if p["subscription"] and p["model_id"] not in present
                         and (p["score"] or 0) >= own["score"] + float(rule.get("min_margin") or 0)),
                        key=lambda p: (p["cost"], -p["score"]))
    return _subscription_routes(conn, out, tier, candidates, level, usage, modes, int(rule.get("max_models") or 1))


def _subscription_routes(conn, out: dict, tier: dict, candidates: list[dict], level: str, usage: str, modes: list[str],
                         max_models: int) -> list[dict]:
    """The candidates' unspent subscription routes, in their order, at most `max_models` models."""
    # another model on an account already tried adds nothing: that account's quota or refusal is the same
    seen = {(r["provider"], r.get("account")) for r in out["execution"] if r.get("access") == "subscription"}
    extra, models = [], 0
    for p in candidates:
        if models >= max_models:
            break
        usable = [{**r, "model_id": p["model_id"], "variant": p["variant"] or "",
                   "substitute_for": f'{tier.get("model_id")}/{tier.get("variant") or ""}', "substitute_level": level}
                  for r in execution.routes(conn, p["model_id"], p["variant"] or "", usage=usage, modes=modes)
                  if r.get("access") == "subscription" and not execution.quota_spent(r)
                  and (r["provider"], r.get("account")) not in seen]
        if usable:
            seen |= {(r["provider"], r.get("account")) for r in usable}
            extra += usable
            models += 1
    return extra


def route(conn, request: str, task: str | None = None, level: str | None = None, context: str | None = None,
          web_rules: bool = True) -> dict:
    """Free-text request -> intent by the decision model (task, video role, level, unrestricted) -> decision + routes.

    The decision model reads the request and, when given, `context` (one line on what earlier turns were about, so
    « fais la suite » is understood). It is not called when the caller already fixed everything it would decide: a
    task other than general and the video tasks (whose objective it picks), or general with its level. Without it
    (network, credits, contract error) the task must be given or defaults to 'general' + keywords.

    A task name the Router does not know (an agent guessing « image » for text_to_image, 17/11/2026) is not an error
    that stops the call: it is dropped, said in `task_ignored`, and the decision model reads the request instead."""
    ignored = None
    if task and not conn.execute("select 1 from models.tasks where task = %s", (task,)).fetchone():
        ignored, task = {"given": task, "reason": "unknown task: the request decides (walter-router library lists the tasks)"}, None
    if task and ((task != "general" and task not in intent.VIDEO_TASKS) or (task == "general" and level)):
        found = {"skipped": "task and level given by the caller"}
    else:
        try:
            found = intent.classify(conn, request, context=context)
        except Exception as exc:  # noqa: BLE001 — keywords fallback
            found = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    usable = None if ("error" in found or "skipped" in found) else found
    if not task:
        task = found.get("task") if (found.get("task_confidence") or 0) >= intent.MIN_CONFIDENCE else "general"
    if task == "general" and not level and found.get("level"):
        level = found["level"]
    out = with_execution(conn, knowledge.decide(conn, task, request, level, usable))
    # the owner's rule may give this intent to a web chat service (questions lambda: weather, a price, a calculation);
    # the usual decision stays underneath as its fallback
    from walter_router.serve import web
    target = web.route_for(task, found.get("level") or level) if web_rules else None
    if target:
        out = {**out, "mode": "web", "web": {**target, "fallback_mode": out.get("mode")}}
    return {**out, "intent": found, **({"task_ignored": ignored} if ignored else {})}
