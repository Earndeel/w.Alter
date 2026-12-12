---
name: walter-relationship-memory-audit
description: Use when answering questions about a relationship from Walter's memory, checking whether a communication pattern was actually recorded, or drafting a follow-up grounded in prior exchanges.
---

## Read the right record
1. Start with `await tools.memory_view(key=bond_key, depth='state')` for the current relationship projection. For a detailed profile, use `await tools.memory_view(key=f'person:{canonical_name}', depth='details')`. If you only have a nickname, search it first; do not guess a bond UUID or merge identities on a nickname alone.
2. Search separately for the claim at issue: `hits = await tools.memory_search(query=f'{canonical_name} {alias} {topic}', limit=9)`. Use focused topics such as explicit relationship status, writing style, or conversational engagement rather than treating a broad profile search as proof. Decode string results with `json.loads(hits) if isinstance(hits, str) else hits`.
3. Verify decisive hits against their underlying event when a `ref_id` is available: `event = await tools.memory_events(event_id=hit['ref_id'])`. Decode string results the same way and inspect `occurred_at` and `content` (search hits may expose `text` instead). In the answer, date the supporting observations and distinguish direct statements, Monsieur's account, and inference. Do not resolve a projection marked uncertain or unreconciled by timestamp alone.

## Check whose behavior was measured
- Before summarizing style metrics, check the author and sample dates in the underlying record. A current relationship summary can measure Monsieur's outgoing writing, while a separate historical sample measures the other participant's writing. Do not substitute one for the other or present an old sample as current.
- Separate observations about writing style from examples of reciprocal engagement. A playful reply supports saying that a topic generated an exchange on that occasion; it does not establish romantic intent or a reliable psychological lever. Say explicitly when no recent analysis was found.

## Ground a draft in the latest exchange
- With a verified thread ID, run `await tools.memory_events(thread_id=thread_id, since=since_iso, limit=10, order='newest')`, using an ISO timestamp with the relevant timezone offset. Check the author, date, and content of the latest turns before suggesting a callback or a direct reply. If the window is empty, widen it; if freshness matters and memory might lag, verify in Beeper rather than assuming silence.
- Draft in the language of the conversation. If offering several options, vary the tone without inventing shared context. Identify any option that only works as a direct reply to a specific message. Draft only unless Monsieur authorizes sending.
