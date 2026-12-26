"""The Router's notifications in the Portal (Monsieur 01/12): the bell of the model library shows the messages the cycle
sent on Telegram, with the same wording and the same answer buttons (their data goes to `walter-router button`, exactly
like a Telegram click), a red « classement inaccessible » pinned on top while a board is down, and a way to clear what is
read. Reading never writes; clearing only hides messages in the Portal (instance state file), the alerts themselves
and their verdicts stay untouched in models.alerts."""
from __future__ import annotations

import json
import re
from datetime import timezone

from walter_router import instance
from walter_router.analysis import telegram

HIDDEN = "portal-notifications-hidden.json"
DAYS = 30
LIMIT = 20   # read messages kept in the list; those waiting for an answer are all there
DONE = {"adopted": "Accepté", "dismissed": "Refusé"}


def _hidden_path():
    return instance.state_file(HIDDEN)


def hidden() -> set[int]:
    try:
        return {int(x) for x in json.loads(_hidden_path().read_text())}
    except (OSError, ValueError, TypeError):
        return set()


def _save(ids: set[int]) -> None:
    p = _hidden_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(ids)))
    tmp.replace(p)


# What each button does (« ✅ Passer : … »): shown by the Portal right above its buttons, never clamped; « Vu » needs
# no explanation next to a « Vu » button (2026-12-01).
_EFFECT = re.compile(r"^(✅|✖️|👁️|↩️) (Passer|Garder|Appliquer|Non|Mettre à jour|Ignorer|Seulement [^:]{1,30}|Vu) : ")


def _split(body: str) -> tuple[str, list[str]]:
    lines = body.split("\n")
    effects = [x for x in lines if _EFFECT.match(x) and not x.startswith("👁️ Vu")]
    text = "\n".join(x for x in lines if not _EFFECT.match(x))
    return re.sub(r"\n{3,}", "\n\n", text).strip(), effects


def _body(text: str) -> str:
    body = text.split("\n\n", 1)[1] if text.startswith("W.Alter Router") and "\n\n" in text else text
    return "\n".join(x for x in body.strip().split("\n") if not x.startswith("🛠 Walter Router")).strip()


def items(conn) -> dict:
    """Newest first, red boards-down on top; one entry per Telegram message (same grouping)."""
    gone = hidden()
    rows = list(conn.execute(f"""select * from models.alerts
                                 where notified_at > now() - interval '{DAYS} days'
                                    or (kind = 'board_down' and status in ('open', 'notified'))
                                 order by notified_at desc nulls first, alert_id"""))
    batches: dict = {}
    for a in rows:
        batches.setdefault(a["notified_at"], []).append(a)
    out = []
    for at, batch in batches.items():
        groups: dict = {}
        for a in batch:
            groups.setdefault(telegram._group_key(conn, a), []).append(a)
        for group in groups.values():
            ids = [a["alert_id"] for a in group]
            red = group[0]["kind"] == "board_down" and any(a["status"] in ("open", "notified") for a in group)
            if not red and all(i in gone for i in ids):
                continue
            waiting = [a for a in group if a["status"] in ("notified", "open")]
            texts = telegram.render_each(group, conn)
            buttons = [[{"label": b["text"], "data": b["callback_data"]} for b in row]
                       for row in telegram.keyboard(conn, waiting)] if waiting else []
            body, effects = _split(_body(texts[0])) if texts else ("", [])
            if not waiting:
                effects = []          # answered: what the buttons would have done no longer matters
            statuses = {a["status"] for a in group}
            done = next((DONE[s] for s in ("adopted", "dismissed") if s in statuses), "") if not waiting else ""
            out.append({"id": ids[0], "ids": ids, "at": (at or group[0]["last_seen"]).astimezone(timezone.utc).isoformat(),
                        "kind": group[0]["kind"], "text": body, "effects": effects, "red": red,
                        "pending": bool(waiting), "done": done, "buttons": buttons})
    out.sort(key=lambda x: not x["red"])   # stable sort: red first, then newest first as built above
    read = [x for x in out if not x["pending"] and not x["red"]][:LIMIT]   # everything waiting stays answerable
    out = [x for x in out if x["pending"] or x["red"] or x in read]
    return {"items": out, "pending": sum(1 for x in out if x["pending"])}


def hide(conn, ids: list[int] | None = None) -> dict:
    """Clear messages from the Portal list: the given ones, or (no ids) every read one that waits for nothing. A message
    still waiting for an answer, or a board still down, is never cleared: it is answered with its buttons."""
    cur = items(conn)["items"]
    clearable = {i for x in cur if not x["pending"] and not x["red"] for i in x["ids"]}
    want = clearable if ids is None else {i for x in cur if set(x["ids"]) & set(ids) for i in x["ids"]} & clearable
    _save(hidden() | want)
    return {"hidden": len(want)}
