---
name: walter-router-alert-audit
description: Use when Monsieur asks what the Walter Router recently sent on Telegram, which recommendations await a decision, or how a proposed model change accounts for subscription and token costs.
---

## Read the Router's notification history without acting on it

1. Run `walter-router notifications list`. This is the Router's read-only Portal notification feed, with the Telegram wording and button data. Start here rather than searching Telegram chat history or grepping logs. Consult `/walter/cognition/router/interface/notifications.py` for the feed's semantics. A pinned board-outage notice is live Portal state; do not count it as a Telegram send without corroboration. The feed is not independent proof of Telegram delivery.
2. Use the requested time window, not a hard-coded calendar cutoff. For a rolling week, run:

```bash
walter-router notifications list | python3 -c '
import json, sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
cutoff = datetime.now(timezone.utc) - timedelta(days=7)
for item in json.load(sys.stdin)["items"]:
    if not item.get("at"):
        continue
    at = datetime.fromisoformat(item["at"])
    if at >= cutoff:
        print(at.astimezone(ZoneInfo("Asia/Bangkok")).isoformat(), json.dumps(item, ensure_ascii=False))
'
```

3. Summarize by cycle in Bangkok time. Separate informational notices from proposals, and verify status or verdict before calling a proposal pending. Do not invoke `walter-router button` or clear Portal notifications during a read-only audit. Clearing only hides items in the Portal; it does not change the alert's verdict or Telegram history.

## Trace a recommendation back to its cost evidence

1. Read the notification's `ids` rather than treating a number in the displayed button or its callback as a database primary key:

```bash
walter-router notifications list | python3 -c 'import json,sys; [print(x["ids"], x["kind"], x["at"]) for x in json.load(sys.stdin)["items"] if x["kind"] in ("tier", "advice")]'
```

2. Inspect the exact `models.alerts` rows using Router's own DB wrapper. Pass the IDs you just resolved as arguments to this script (the numbers shown are examples from the audit, not defaults):

```bash
cd /walter/cognition/router
walter-python - 66107 66108 <<'PY'
import json, sys
from walter_router.store import db
ids = [int(x) for x in sys.argv[1:]]
c = db.connect()
for row in c.execute('select * from models.alerts where alert_id = any(%s) order by alert_id', (ids,)):
    print(json.dumps(row, default=str, ensure_ascii=False, indent=2))
PY
```

3. Trace the cost field and inspect configured plans:

```bash
cd /walter/cognition/router
grep -Rn --include='*.py' --exclude-dir=tests 'real_cost\|cost_unit' analysis documentation.py
sed -n '540,595p' analysis/select.py
walter-router plans list
```

4. Compare the candidate and incumbent separately for each tier and effort level. Read `real_cost` with `cost_unit` and the selection code, not just the rendered Telegram label. Identify which plan fee, quota or assumed utilization, token prices, and task-size assumptions actually enter each calculation. Distinguish the stored recommendation's evidence from today's plan settings and from any new estimate. If an input is absent, say so rather than assuming it was included. If recalculating, state the denominator and distinguish allocated subscription cost per task from incremental API spend or quota consumption.
