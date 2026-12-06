---
name: research-evidence-verification
description: Use when a research answer depends on exact current prices, availability, schedules or other claims a dynamic page can invalidate: evidence levels (confirmed / live quote / lead / rejected), source hierarchy, reconciliation of conflicting prices, evidence matrix. Specialised procedures (API pricing, provider access, Google Trends, review/UX audits, OTA transport) are in its references.
---

# Research Evidence Verification

Use this skill when a web-research task depends on current prices, date-specific availability, inventory, schedules, or any other claim that can be invalidated by a dynamic page. It complements `comparative-research`: that skill ranks candidates; this one determines what is actually evidenced.

## Core rule

Never promote a lead into a confirmed offer. Every factual claim must carry an evidence level:

- **Confirmed** — the primary booking or purchase flow visibly accepts the exact dates, party size, room/product, and price, with availability shown.
- **Live quote** — a source shows a price for the relevant date window and item, but the final booking step or complete availability cannot be verified.
- **Indicative lead** — an aggregator, editorial page, review, cached result, “from” price, or general range suggests a candidate but does not prove the requested transaction.
- **Rejected** — it fails a hard constraint or the source contradicts the claim.

If dates, party size, room type, currency, taxes, or availability are missing, downgrade the claim rather than filling the gap from context.

## Procedure

1. **Freeze the request as testable constraints.** Write the exact date window, number of nights, guests, currency, ceiling/floor, and binary requirements. Distinguish hard constraints (`directly on sand`, `air conditioning in the room`) from preferences (`quiet`, `sea view`, `short transfer`).
2. **Check the live date.** Use the system/tool date, then state the research date and timezone. Do not silently reinterpret “next week”, “August”, or a flexible window. For flexible dates, test each viable start date or clearly say the source was only checked for one representative interval.
3. **Use the source hierarchy.** Prefer, in order: primary property/vendor booking flow; OTA result with the exact dates; metasearch/Google Hotels as a discovery and price-lead layer; reputable transport aggregators and operator pages; editorial guides/reviews; forums and snippets only as leads. A lower-tier source may support a description, but not a final price or availability claim when a higher-tier source disagrees.
4. **Verify page state after interaction.** Before reading a price, record the visible check-in, checkout, guests, currency, room/product, and selected filters. After a date-picker action, take a fresh snapshot and verify both fields; keyboard navigation can alter checkout while leaving check-in unchanged. Treat a URL parameter as a request, not proof that the page applied it.
5. **Reconcile conflicting prices.** Keep the exact displayed value, source, room/product, dates, and whether it is `from`, nightly, total, tax-inclusive, or a package. If Google Hotels says 500 and the property-facing page says “from 1,440”, report the discrepancy and downgrade the 500 value; do not choose the attractive number. Never mix a general monthly range with an exact-date offer.
6. **Test semantic constraints independently.** `Beachfront`/`on the beach` is not the same as `beach access`, `near beach`, `by the sea`, or `steps from the beach`. `Air-conditioned property` is not proof that the requested room has AC. `Sea view` does not prove direct sand access. Record the exact wording and location distance where available.
7. **Audit transport scope.** Separate one-way from return, scheduled route from exact-date inventory, and operator package from separately purchased legs. State whether ferry, terminal transfers, park fees, local taxis, and baggage are included. A fast route page can still be wrong for the requested date if its calendar remains on the default day.
8. **Cross-check independently.** For each top candidate, seek at least one independent confirmation of the critical constraint and one of the price/date. If a dynamic OTA cannot be read reliably, preserve the candidate as a lead and switch to the primary page, a second OTA, a direct call/contact route, or a transparent no-confirmation statement.
9. **Build an evidence matrix.** Use columns such as `candidate`, `hard constraints`, `price/date evidence`, `transport evidence`, `status`, `confidence`, `failure reason`, and `URL`. Keep rejected near-matches in a separate section so marketing wording cannot silently inflate the shortlist.
10. **Stop honestly.** A useful answer can conclude that no exact match was confirmed. Explain the smallest compromise that makes the search viable: raise the budget, move 50–100 m inland, accept fan-only, extend the trip, or choose a less scenic beach.

## Output format

Lead with the verdict, then separate:

1. **Confirmed / live quotes** — only items with evidence at the appropriate level.
2. **Indicative leads to verify** — useful candidates, explicitly not booked.
3. **Rejected near-matches** — which hard constraint failed.
4. **Transport and hidden-cost note** — one-way/return, ferry, local transfers, fees, and date caveats.
5. **Next verification action** — the single check that would turn the best lead into a decision.

For each candidate, include the exact displayed price and source date, not a smoothed estimate. Keep URLs as plain text or inline code; do not hide them behind marketing labels.

## Pitfalls

- Subagent summaries are reports, not proof: inspect the produced artifact and independently verify the critical source before repeating “confirmed”.
- A page can retain the wrong date after several keyboard operations; never infer the selected date from the last action.
- `from` prices and metasearch snippets are discovery signals, not exact-date inventory.
- A property description can prove beachfront or AC only at property level; room-level evidence is still required.
- Dynamic pages that cannot expose exact state should produce a confidence downgrade, not an invented number.
- If a transport page defaults to today or another date, use it for route structure only and label fares as route-level ranges.
- Do not let one spectacular low price outweigh a contradictory primary-source price.

## Reusable reference

For the dynamic-booking and conflicting-price pattern captured during a Thailand beach search, see `references/evidence-labels-and-dynamic-booking.md`.
For OTA URL parameter formats, tool-specific `wait_until` strategies (Booking.com → domcontentloaded, not load), Thai hotel pricing pitfalls (prices in images, not HTML text), and the tool preference order for OTA verification, see `references/ota-url-patterns.md`.

## Specialised procedures (references)

Read only the one the task needs:

- API / model prices (normalising billing units, resolutions, hidden charges) and provider access (absolute cheapest vs cheapest usable): `references/api-model-pricing-and-access.md`; dated provider snapshots in the other `references/*-pricing*.md` files.
- Google Trends collection and Keyword Planner gaps: `references/google-trends-keyword-planner.md`.
- Customer reviews and UX audits without over-reading the evidence: `references/customer-reviews-ux-audit.md`.
- Constraint ledger, dynamic-OTA protocol, sub-agent reconciliation: `references/constraint-ledger-and-live-availability.md`; Google Flights/OTA transport and price cache: `references/google-ota-transport-and-price-cache.md`.

## Verify out-of-mask video-editing benchmarks

1. Search separately for benchmark papers that measure preservation outside an edit mask and for official checkpoint releases. Treat search results as leads. If `walter_browse(query=...)` returns `success=false`, `backend=none`, or a timeout, do not interpret `count=0` as a negative finding. Once you have primary URLs, read them directly rather than repeating broad searches.
2. For an arXiv HTML paper, repository README, or weight card, start with `raw = await tools.walter_browse(url=u, content_only=True)`. Decode with `doc = json.loads(raw)`; check that `doc.get('records')` is nonempty before reading `doc['records'][0]['content']`. Search the full text locally for the table caption, metric names, exact checkpoint ID, and protocol notes; do not truncate the response before locating the table. If structured extraction is necessary, pass `expected_fields={'facts': 'details'}`, not a list. Do not repeat an entire structured-extraction batch after it times out; switch to direct reads of the priority sources.
3. For each benchmark, verify the evaluation split size, resolution, mask definition, exact checkpoint, metric direction, and table row against the primary paper. Count PSNR or LPIPS as out-of-mask evidence only if the paper explicitly restricts its computation to that region. Report edit success alongside preservation: copying the source can score well outside the mask while failing the edit. Distinguish independence from the evaluated vendors from independence of the comparison itself: flag any benchmark that also evaluates its authors' own model. Do not rank scores across protocols as if they came from one table.
4. Verify each alternative against its official weight card and inference documentation. Record whether weights are actually downloadable, the exact checkpoint and license, and whether inference accepts a spatial mask. Do not equate a temporal retake or instruction-only edit with spatially masked editing. If no primary source establishes a head-to-head comparison under one protocol, say so and separate measured results from documented capabilities.

## Verify a weather-dependent ski trip

- Resolve relative dates such as « le week-end prochain » into exact local dates, including the year. Check two independent questions in parallel: will the requested terrain and lifts actually be open, and will the weather make skiing worthwhile?
- Search the resort’s official site for the exact dates and season. Check alpine lifts and Nordic trails separately. Distinguish a confirmed opening from a planned or conditional pre-opening; if you find no announcement, say « ouverture non confirmée », not « fermé ».
- If a search summary or targeted page read does not show which dates the forecast values belong to, fetch the page directly with `await tools.walter_browse(url=forecast_url, content_only=True)`. For La Clusaz, use `https://meteofrance.com/previsions-meteo-france/la-clusaz/74220` for the village forecast and `https://www.skipass.com/meteo/la-clusaz.html` as a mountain-weather cross-check. Read each value beside its date and elevation. Do not substitute a rolling outlook or a village forecast for dated conditions on the slopes. Check wind and snowfall at ski elevation when available.
- If the user asks you to account for their habits, run `await tools.memory_search(query='La Clusaz ski habitudes chalet pistes neige week-end Balme')` or adapt the query to the destination. Cite the date of any relevant memory and treat old evidence as history, not a current plan. Give separate recommendations for a trip made expressly to ski and for a stay already planned. Offer Nordic skiing as an alternative only when its own opening and conditions support it.

## Reconstituer une chronologie personnelle depuis les archives Walter

1. Utilise `memory_view(key="entity:owner/parcours", depth="details")` pour un parcours, puis `memory_search(query="<jalons et termes métier>", since="<AAAA-MM-JJ>", until="<AAAA-MM-JJ>", limit=18)` pour repérer les pistes. Traite le contexte injecté, les résumés mémoire et les souvenirs rétrospectifs comme des pistes, pas comme des pièces justificatives. Cherche aussi hors période si un CV ou un récit ultérieur peut éclairer un jalon ; conserve séparément la date du récit et celle du fait.
2. Interroge les courriels par année ou par transition avec `memory_events(text="<terme>", source="gmail", since="<début>", until="<borne de fin>", limit=40)`. Recherche séparément le nom de l'établissement, le domaine de messagerie, les intitulés et codes de programme, puis les marqueurs de statut (`admission`, `refus`, `inscription`, `désinscription`, `relevé de notes`). Si une requête large renvoie trop de résultats ou un curseur, resserre la période ou le terme avant de conclure qu'une trace manque. En Python, décode les réponses textuelles avec `json.loads` : la recherche d'événements renvoie un objet avec `events` et éventuellement `cursor` ; la lecture par identifiant renvoie une liste.
3. Relis chaque courriel décisif avec `memory_events(event_id="<event_id>")`. Note `occurred_at`, `source_id`, le passage pertinent et les `attachments[].object_id`. Vérifie à quel message appartient le passage quand le corps contient des citations de fil. Recherche en parallèle les pièces manquantes avec `vault_search(text="<intitulé, code ou type de pièce>", since="<début>", until="<fin>", limit=30)` : une attestation ou un relevé peut être retrouvé sans le courriel qui l'accompagnait.
4. Ouvre la pièce avec `vault_get(object_id="<object_id>")` et utilise le chemin local renvoyé (observé sous `/tmp/walter-vault/`). Pour un PDF, exécute `pdftotext -layout "$path" -` ; depuis Python, construis la commande avec `shlex.quote(path)`. Si le texte est inutilisable, inspecte visuellement la pièce, par exemple avec `read_image(file_path=...)` si c'est une image. Vérifie dans le contenu l'émetteur, la date, la période couverte, l'intitulé et le statut ; ne déduis rien du seul nom de fichier. Cite la pièce par `object:<object_id>`, jamais par son chemin temporaire.
5. Pour chaque ligne de la chronologie, indique la date du fait à la précision réellement établie, la source datée et le statut prouvé. Distingue projet, candidature, décision d'admission, inscription, cours suivis et diplôme obtenu. Une inscription ne démontre ni son maintien ni l'achèvement du cursus ; des cours suivis ne prouvent pas l'admission au diplôme correspondant. Résous les écarts en comparant ce que chaque source prouve, sans faire primer mécaniquement un souvenir récent sur une pièce contemporaine. Pour une période lacunaire, indique la dernière trace vérifiée et ce qui reste non établi, plutôt que de conclure à un arrêt.
