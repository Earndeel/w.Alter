# Constantes, environnement et configuration livrée

> Généré par `walter-router docs --write`. Modifier les sources, puis régénérer ; ne pas éditer ce fichier.


Inventaire exhaustif des affectations littérales MAJUSCULES au niveau module et des noms de variables d’environnement lus explicitement. Les constantes ne sont pas toutes des réglages utilisateur. Les expressions calculées, paramètres locaux et métadonnées externes sont décrits par le code et les contrats d’usage.

| Source | Constante | Valeur | Commentaire source |
|---|---|---|---|
| analysis/alerts.py | `UNRANKED_DAYS` | 30 |  |
| analysis/alerts.py | `TOP_N` | 3 |  |
| analysis/alerts.py | `RAW_MEASURES` | [["latency", "latency_ms", "ms"], ["WER", "wer_pct", "% WER"]] |  |
| analysis/alerts.py | `FRESH` | 50 hours | an alert re-seen by the last cycle (48 h) still describes the boards as they are |
| analysis/aliases_admin.py | `MIN_SIMILARITY` | 0.6 | below: a rename (Hailuo 3 = MiniMax H3) — accepted only with a source URL in the reason |
| analysis/catalog.py | `UNIT_SHORT` | {"per 1000 characters": "$/1k car.", "per 1m tokens": "$/M tokens", "per image": "$/img", "per minute": "$/min", "per request": "$/requête", "per search": "$/recherche", "per second": "$/s", "per song": "$/titre"} |  |
| analysis/catalog.py | `PROVIDERS` | {"codex": "Codex", "google-flow": "Flow", "kie": "Kie", "openrouter": "OpenRouter"} |  |
| analysis/catalog.py | `BOARDS` | {"aa_decision": "AA Decision", "aa_eval": "AA", "aa_intelligence": "AA", "aa_mm": "AA", "aa_stt": "AA STT", "agentset": "Agentset", "arena": "Arena", "bridgebench": "BridgeBench", "da_agents": "Design Arena", "da_models": "Design Arena", "mteb": "MTEB"} |  |
| analysis/catalog.py | `MAX_LISTED_RESOLUTIONS` | 4 |  |
| analysis/catalog.py | `ICONS` | {"audio": "🗣️", "chat": "💬", "embedding": "🧭", "image": "🖼️", "music": "🎵", "rerank": "🔀", "transcription": "🎙️", "video": "🎬"} |  |
| analysis/changes.py | `MIN_GAP_H` | 24 |  |
| analysis/changes.py | `PRICE_DROP` | 0.15 |  |
| analysis/changes.py | `NERF` | {"aa_decision": 2.0, "aa_eval": 3.0, "aa_intelligence": 2.0, "aa_stt:speed": 50.0, "aa_stt:wer": 1.0, "agentset:embeddings_speed": 0.5, "agentset:rerank_speed": 0.5, "bridgebench": 30.0, "mteb": 2.0} | Elo-type boards: NERF_ELO |
| analysis/changes.py | `NERF_ELO` | 15.0 |  |
| analysis/changes.py | `RECALC_SHARE` | 0.5 |  |
| analysis/changes.py | `RECALC_MIN` | 10 |  |
| analysis/changes.py | `BENCH_KINDS` | ["aa", "aa_eval", "aa_decision", "mm", "da", "arena", "bridgebench", "aa_stt", "agentset", "mteb"] |  |
| analysis/changes.py | `OFFER_KINDS` | ["openrouter", "kie", "hermes_providers"] |  |
| analysis/changes.py | `INTELLIGENCE` | aa_intelligence:intelligence |  |
| analysis/decision_pareto.py | `FREE` | {"clef": "Workers AI (allocation gratuite)", "clef-flash": "Workers AI (allocation gratuite)", "mercury-decide": "OpenRouter :free"} |  |
| analysis/details.py | `LISTS` | ["input_modalities", "output_modalities", "parameters", "reasoning_efforts"] |  |
| analysis/details.py | `NUMBERS` | ["context_length", "max_output_tokens"] |  |
| analysis/details.py | `TEXTS` | ["reasoning_default", "knowledge_cutoff", "expires"] |  |
| analysis/dossier.py | `RULES` | ["1. Les favoris de {owner} priment : choisir le rôle qui correspond à l'objectif de la demande (signaux), sinon le rôle « default ».", "2. Sans favori : prendre le premier candidat (score composite pondéré multi-benchmarks).", "3. Égalité (écart dans la marge) : préférence de {owner}, puis accès par abonnement (Codex, crédits Flow).", "4. Workflow d'un modèle (références, prompt adapté…) : le planifier avant de générer.", "5. Demande sans restriction : uniquement un modèle 'unrestricted' (ou 'permissive' avec avertissement).", "6. Ne jamais changer un favori sans l'accord de {owner}."] |  |
| analysis/identity.py | `TIERS` | ["non-reasoning", "minimal", "low", "medium", "high", "xhigh", "max"] |  |
| analysis/identity.py | `VENDOR_PREFIXES` | ["google-", "openai-", "anthropic-", "meta-", "microsoft-", "alibaba-", "bytedance-", "black-forest-labs-"] |  |
| analysis/identity.py | `BENCHMARK_NAMESPACES` | ["aa", "aa_eval", "aa_decision", "da", "mm", "arena", "bridgebench", "aa_stt", "agentset", "mteb"] |  |
| analysis/identity.py | `_AGENTSET_VENDORS` | ["cohere-", "voyage-ai-", "baai-", "openai-"] | 'Cohere Rerank 4 Pro' -> rerank-4-pro (API id) |
| analysis/included.py | `SOURCES` | {"antigravity": "antigravity", "claude_pro": "claude-pro", "codex": "codex"} | snapshot kind -> route provider |
| analysis/included.py | `SETTINGS` | {"antigravity": "antigravity_subscription", "claude-pro": "claude_subscription"} |  |
| analysis/included.py | `OTHER_METER` | {"antigravity": ["claude-", "gpt-"]} | these run on a separate quota of the same plan, not measured |
| analysis/ingest.py | `NAME_PRIORITY` | {"aa": 3, "aa_stt": 9, "agentset": 10, "arena": 6, "bridgebench": 5, "da": 8, "hermes_providers": 2, "kie": 7, "mm": 4, "mteb": 11, "openrouter": 1} |  |
| analysis/knowledge.py | `TIE_MARGIN` | {"AA Intelligence Index": 1.0, "Composite /100": 1.5} | score points inside which two models are a tie |
| analysis/knowledge.py | `ELO_TIE` | 10.0 | Elo boards (Arena, AA arenas, Design Arena) |
| analysis/media.py | `NORM_UNITS` | {"audio": "per 1000 characters", "embedding": "per 1m tokens", "image": "per image", "music": null, "rerank": "per search", "transcription": "per minute", "video": "per second"} |  |
| analysis/media.py | `MODE_LABELS` | {"i2i": "image→image", "i2v": "image→vidéo", "r2v": "référence→vidéo", "t2i": "texte→image", "t2v": "texte→vidéo", "v2v": "vidéo→vidéo"} |  |
| analysis/needs.py | `WINDOW_DAYS` | 14 |  |
| analysis/needs.py | `TAIL_BYTES` | 40000000 |  |
| analysis/needs.py | `SCALARS` | ["format", "kinds", "logprobs", "max_completion_tokens", "max_tokens", "n", "tools"] |  |
| analysis/needs.py | `PART_TO_MODALITY` | {"audio": "audio", "file": "file", "image": "image", "image_url": "image", "input_audio": "audio", "input_file": "file", "input_image": "image", "video": "video", "video_url": "video"} |  |
| analysis/needs.py | `FEATURES` | {"audio": "entend l'audio", "file": "lit les fichiers", "image": "lit les images", "n": "plusieurs réponses par appel", "reasoning": "raisonnement réglable", "structured_outputs": "JSON strict", "tools": "outils", "video": "lit la vidéo"} |  |
| analysis/parse.py | `MM_TASKS` | {"index": "speech_to_speech", "provider_voice": "tts"} |  |
| analysis/parse.py | `KIE_DIMENSION_FIXES` | {"('claude-opus-5-5', 'claude-opus-5')": "output"} |  |
| analysis/parse.py | `OR_BASE_UNITS` | {"/1K calls": "per call", "/M UTF-8 bytes": "per utf-8 byte", "/M characters": "per character", "/M tokens": "per token", "/minute": "per second"} |  |
| analysis/parse.py | `OFFER_KINDS` | ["openrouter", "kie", "codex", "claude_pro", "antigravity", "declared", "hermes_providers"] |  |
| analysis/plan_advice.py | `FULL` | 95.0 | a week used this far was exhausted |
| analysis/plan_advice.py | `WELL_USED` | 60.0 |  |
| analysis/plan_advice.py | `CLOSE` | 0.6 | share of the best yield under which a plan is not even a good fallback |
| analysis/plan_advice.py | `WEEKS` | 4 |  |
| analysis/points.py | `MAX_AGE_S` | 86400 |  |
| analysis/postes.py | `BOARDS` | {"agentic": ["arena", "agent"], "intelligence": ["aa_intelligence", "intelligence"], "reliability": ["bridgebench", "trustworthiness"], "speed": ["bridgebench", "speed"]} |  |
| analysis/real_usage.py | `ENOUGH` | 20 |  |
| analysis/real_usage.py | `EXPECTED` | 90 | percent of the previous request a healthy conversation re-reads (measured 76-95) |
| analysis/real_usage.py | `GAP` | 20 | points under the card before it is called a conflict |
| analysis/route_plan.py | `RULES` | {"avoid": [], "levels": {"L1": {"fallback": 35.0, "first": 35.0}, "L2": {"fallback": 50.0, "first": 50.0}, "L3": {"fallback": 56.0, "first": 60.0}}} |  |
| analysis/route_plan.py | `SAME_PRICE` | 0.8 | yields within 20 % of each other are the same price |
| analysis/route_plan.py | `SAME_SCORE` | 1.0 |  |
| analysis/route_plan.py | `SURPLUS_HOURS` | 36 | a weekly window ending within this ... |
| analysis/route_plan.py | `SURPLUS_LEFT` | 25.0 | ... with at least this share unused is about to be lost |
| analysis/route_plan.py | `SESSION_MAX` | 80.0 | a full five-hour window cannot absorb it |
| analysis/route_plan.py | `BENCH_MIN` | 10 | answers before our benchmark can qualify or exclude a model |
| analysis/route_plan.py | `BENCH_GAP` | 0.2 | share of questions below the best of the level |
| analysis/scoring.py | `SHRINK_K` | 0.25 |  |
| analysis/scoring.py | `FEEDBACK_POINTS` | 3.0 | per net rating point from the owner on that task (capped at +/-3 -> +/-9 composite points) |
| analysis/scoring.py | `VOTES_HALF` | 500.0 |  |
| analysis/select.py | `DEFAULT_EFFORTS` | ["medium", "high"] | assumed effort when a leaderboard lists a model without one (flagged) |
| analysis/select.py | `BENCH_KIND` | {"aa_decision": "aa_decision", "aa_eval": "aa_eval", "aa_intelligence": "aa", "aa_mm": "mm", "aa_stt": "aa_stt", "agentset": "agentset", "arena": "arena", "bridgebench": "bridgebench", "da_agents": "da", "da_models": "da", "mteb": "mteb"} |  |
| analysis/select.py | `BOARD_GRACE_DAYS` | 21 |  |
| analysis/select.py | `AA_MEDIA_COST_UNITS` | {"usd_per_image": "image", "usd_per_second": "video"} |  |
| analysis/select.py | `QUOTA_WHY` | {"L2": "abonnements : meilleur modèle d'un autre abonnement que L3, moins cher par tâche que L3, tant que son quota dure", "L3": "abonnements : choix de la méthode parmi les modèles d'abonnement, tant que son quota dure"} |  |
| analysis/select.py | `HOLD_WHY` | {"keep": "niveau déclaré gardé : rien de mieux noté au même prix (±{band} %)", "keep_l3": "niveau déclaré gardé : la méthode ne trouve pas mieux noté", "move": "même prix que le niveau déclaré (±{band} %), meilleur score"} |  |
| analysis/select.py | `MEDIA_EXEC_INTERFACES` | ["image", "video", "audio", "music"] |  |
| analysis/select.py | `LEVEL_WORDS` | ["high", "latest", "low", "max", "medium", "minimal", "preview", "xhigh"] |  |
| analysis/telegram.py | `ROLE_LABELS` | {"action": "action", "budget": "budget", "default": "défaut", "premium": "premium", "ugc": "UGC", "value": "ratio"} |  |
| analysis/telegram.py | `SHORT_TASK` | {"decision": "Routage d’intention", "decision_vision": "Décision avec image"} |  |
| analysis/telegram.py | `BOARD_TASKS` | {"3d": "3D", "decision": "", "embeddings": "embeddings (ELO)", "embeddings_speed": "embeddings latence", "frontend": "front-end", "image_edit": "retouche d'image", "image_to_video": "animation d'image", "intelligence": "intelligence", "music": "musique", "rerank": "rerank (ELO)", "rerank_speed": "rerank latence", "retrieval_fr": "recherche en français", "speed": "vitesse", "text": "texte", "text_coding": "code", "text_to_image": "image", "text_to_video": "vidéo depuis texte", "tts": "voix", "webdev": "web", "wer": "fidélité (100 − WER)"} |  |
| analysis/telegram.py | `BUTTONS` | {"advice": [["✅ Appliquer", "a"], ["✖️ Non", "d"]], "board_down": [["👁️ Vu", "d"]], "challenger": [["✅ Changer", "a"], ["✖️ Garder l'actuel", "d"]], "nerf": [["👁️ Vu", "d"]], "new_best": [["✅ Passer au nouveau", "a"], ["✖️ Garder l'actuel", "d"]], "pareto": [["👁️ Vu", "d"]], "plan_change": [["✅ Mettre à jour", "a"], ["✖️ Ignorer", "d"]], "tier": [["✅ Changer", "a"], ["✖️ Garder l'actuel", "d"]]} |  |
| analysis/tiers.py | `QUALITY_FLOOR` | 35.0 |  |
| analysis/tiers.py | `CEILING_BAND` | 5.0 |  |
| analysis/tiers.py | `KNEE_DROP` | 2.0 |  |
| analysis/tiers.py | `CEILING_MIN_GAIN` | 1.0 |  |
| analysis/tiers.py | `HOLD_BAND` | 0.25 |  |
| analysis/tiers.py | `HOLD_MIN_GAIN` | 0.5 |  |
| analysis/tiers.py | `STEP_FLOORS` | {"L1": 1000, "L2": 500, "L3": 250} |  |
| analysis/yield_pareto.py | `NEAR_SCORE` | 2.0 | within this of a frontier point's intelligence, or ... |
| analysis/yield_pareto.py | `NEAR_YIELD` | 0.8 | ... this share of its yield: still worth testing |
| guardian/advice.py | `TASK` | general | the owner's top text tier: understanding consequences is its job |
| guardian/advice.py | `LEVEL` | L3 | the owner's top text tier: understanding consequences is its job |
| guardian/advice.py | `BUDGET` | 1100 | seconds per run; fits the cycle's `timeout 1300 walter-router analyze` |
| guardian/advice.py | `MAX_CHECKS` | 12 | commands or web searches before concluding |
| guardian/advice.py | `MAX_PROPOSALS` | 3 |  |
| guardian/advice.py | `OWNER_DELAY` | 90 | after an owner's click: let a burst of clicks land before reading the state |
| guardian/advice.py | `UNIT` | walter-router-guardian-advice |  |
| guardian/advice.py | `OPS` | ["set_quota_fallback", "set_level", "set_preference", "set_lock", "note"] |  |
| guardian/advice.py | `LEVELS` | ["L1", "L2", "L3"] |  |
| guardian/advice.py | `CYCLE_SECTION` | <br>## Au cycle de 48 h<br> | # Au cycle de 48 h\n" |
| guardian/agent.py | `CALLER` | guardian-router | the agent's one identity (policy « guardian- » = maintenance) |
| guardian/agent.py | `RULES_FILE` | guardian-rules.md | instance config/router/<this>: the owner's rules for the agent |
| guardian/agent.py | `NAME` | Walter Router | how it signs what it sends the owner |
| guardian/checks.py | `RUN_MAX_AGE_H` | 54 | the cycle runs every 48 h |
| guardian/checks.py | `TEST_TIMEOUT` | 600 |  |
| guardian/checks.py | `CREDIT_STEPS_USD` | [5.0, 1.0] |  |
| guardian/checks.py | `REFERENCE_TEST` | tests/test_documentation.py::test_generated_reference_is_current_without_private_data_or_a_db_call |  |
| guardian/checks.py | `PADLOCK_MARGIN` | 0.5 | composite points: below, two models are tied and the one in use stays |
| guardian/checks.py | `CACHE_MIN_STEPS` | 20 | consecutive calls judged together: below, no opinion |
| guardian/checks.py | `CACHE_MIN_REREAD` | 0.6 | healthy ≈ 0.95 (20–23/11); broken 24/11 → 18/12: 0.2–0.4 |
| guardian/run.py | `MAX_ATTEMPTS` | 2 | repair-agent runs per incident before it is handed to the owner (coding/L3 since 20/11) |
| guardian/run.py | `RETRY_AFTER_H` | 5 | between two runs on the same incident: the next pass (every 6 h) tries again |
| guardian/run.py | `TEST_GRACE_H` | 6 | a failing test is often someone's work in progress: act only if it lasts |
| guardian/run.py | `MAX_REPAIRS_PER_PASS` | 3 |  |
| guardian/run.py | `EXTERNAL_NOTICE_H` | 48 | an outside outage is worth a message only when it lasts this long |
| guardian/run.py | `SOURCE_NAMES` | {"aa": "Artificial Analysis", "aa_decision": "AA Decision", "aa_eval": "Artificial Analysis (évaluations)", "aa_stt": "Artificial Analysis (voix)", "agentset": "Agentset", "arena": "Arena (LMArena)", "bridgebench": "BridgeBench", "da": "Design Arena", "mm": "Artificial Analysis (médias)", "mteb": "MTEB"} |  |
| guardian/run.py | `_CLOSED_OK` | ["fixed", "resolved"] |  |
| guardian/run.py | `DOCS_OWNER_AFTER_H` | 24 | a reference that cannot be regenerated for a day goes to the owner |
| health.py | `RUN_MAX_AGE_H` | 54 | the cycle runs every 48 h |
| instance.py | `NEUTRAL_OWNER` | l'utilisateur | only when no instance answers |
| interface/cost_modes.py | `SHOWN` | 10 | table rows before « Voir les autres » |
| interface/cost_modes.py | `MODES` | [["openrouter", "API OpenRouter"], ["quota", "Quota abonnement"], ["kie", "Kie.ai"]] |  |
| interface/cost_modes.py | `SAYS` | {"kie": "Prix OpenRouter ramené au tarif au token de Kie (estimation).", "openrouter": "Prix catalogue : ce que coûte une tâche payée au token sur OpenRouter.", "quota": "Prix du forfait divisé par les tâches que son quota permet, d'après nos mesures, si le quota est utilisé en entier."} |  |
| interface/cost_modes.py | `PLANS` | {"antigravity": "Google AI Pro", "claude-pro": "Claude Pro", "codex": "ChatGPT Plus"} |  |
| interface/cost_modes.py | `FAMILIES` | [["claude", "Claude"], ["gpt", "GPT"], ["gemini", "Gemini"], ["other", "Autres"]] |  |
| interface/cost_modes.py | `HEADS` | {"kie": [["Entrée / sortie", "Prix par million de tokens"], ["Cache lu", "Prix par million de tokens relus du cache ; — = non publié par Kie"], ["Contre OpenRouter", "Écart de prix au token"]], "openrouter": [["Entrée / sortie", "Prix par million de tokens"], ["Cache lu", "Prix par million de tokens relus du cache"]], "quota": [["Tâches / mois", "Pour un compte, quota utilisé en entier"], ["Contre l'API", "Combien de fois moins cher qu'au prix OpenRouter"], ["Forfait", ""]]} |  |
| interface/cost_modes.py | `CSS` | <br>.p-cost{--f-claude:#d95926;--f-gpt:#199e70;--f-gemini:#3987e5;--f-other:#7d7d7d;padding:12px 18px 8px;margin-bottom:12px}<br>.p-cost>header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 16px}.p-cost h3{font-size:14px;font-weight:500}<br>.portal .p-cost .small-seg{margin:0;background:var(--l3)}.cm-say{margin:8px 0 12px;color:var(--mute);font-size:12.5px}<br>.cm-fig{margin:0;position:relative}.cm-fig svg{display:block;width:100%;height:auto}.cm-fig svg.narrow{display:none}<br>.f-claude{fill:var(--f-claude);--f:var(--f-claude)}.f-gpt{fill:var(--f-gpt);--f:var(--f-gpt)}.f-gemini{fill:var(--f-gemini);--f:var(--f-gemini)}.f-other{fill:var(--f-other);--f:var(--f-other)}<br>.cm-p{stroke:var(--surface);stroke-width:2;opacity:.55}.cm-p.best{opacity:1}.cm-p.lvl{stroke:#fff}.cm-p.near{stroke:#fff;opacity:1}<br>.cm-line{fill:none;stroke:rgba(255,255,255,.38);stroke-width:1.5}.cm-t{fill:var(--ink2);font-size:11.5px;paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round}.cm-l{fill:#fff;font-weight:700}<br>.cm-fig .tk{fill:var(--mute);font-size:11px}<br>.cm-fig figcaption{display:flex;flex-wrap:wrap;gap:4px 16px;margin:8px 0 14px;font-size:12px;color:var(--ink2)}<br>.cm-fig figcaption i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--f)}<br>.cm-fig figcaption i.cm-ln{width:16px;height:2px;border-radius:1px;background:rgba(255,255,255,.5);vertical-align:3px}.cm-ax{margin-left:auto;color:var(--mute)}<br>.portal .cm-fig .tip{min-width:180px;font-size:12.5px;z-index:2}.cm-fig .tip b{display:block;margin-bottom:4px}.cm-fig .tip span{display:flex;justify-content:space-between;gap:16px;color:var(--mute)}.cm-fig .tip span em{font-style:normal;color:var(--ink)}<br>.portal .cm-tw{margin:0 -18px;padding:0 18px;overflow-x:auto}.portal .cm-tw table{width:100%;border-collapse:collapse;font-size:13px}<br>.portal .cm-tw th{color:var(--mute);font-weight:400;font-size:12px;text-align:left;padding:8px 10px;white-space:nowrap;border:0;background:none;text-transform:none;letter-spacing:0}<br>.portal .cm-tw td{padding:8px 10px;border:0;border-top:1px solid var(--rule);white-space:nowrap;vertical-align:middle;color:var(--ink2)}<br>.portal .cm-tw .num{text-align:right;font-variant-numeric:tabular-nums}.portal .cm-tw .strong{color:var(--ink);font-weight:600}<br>.portal .cm-tw th:first-child,.portal .cm-tw td:first-child{padding-left:0}.portal .cm-tw th:last-child,.portal .cm-tw td:last-child{padding-right:0}<br>.cm-n{display:flex;align-items:center;gap:8px}.cm-n .lg{width:15px;height:15px;flex:none}.cm-n b{color:var(--ink);font-weight:500}<br>.cm-tag{font-style:normal;font-size:11px;font-weight:600;color:#171717;background:#ececec;border-radius:5px;padding:0 5px;line-height:16px}<br>.cm-n small{color:var(--mute);font-size:12px}.cm-best,.cm-fig figcaption i.cm-best{width:auto;height:auto;background:none;font-style:normal;font-size:12px;line-height:1;color:var(--amber);flex:none}.cm-two{display:inline-flex;flex-direction:column;line-height:1.3}.cm-two small{color:var(--mute);font-size:11.5px}<br>.cm-tw tr.more{display:none}.cm-open .cm-tw tr.more{display:table-row}<br>.cm-more{display:block;width:calc(100% + 36px);margin:0 -18px -8px;padding:11px;background:none;border:0;border-top:1px solid var(--rule);color:var(--mute);font:inherit;font-size:13px;cursor:pointer}.cm-more:hover{color:var(--ink)}<br>.p-cost+.p-arena ul{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0 28px}.portal .p-cost+.p-arena li{border-top:1px solid var(--rule)}<br>@media(max-width:700px){.cm-fig svg.wide{display:none}.cm-fig svg.narrow{display:block}.cm-ax{margin-left:0}.p-cost .seg{width:100%}.portal .p-cost .seg button{flex:1;justify-content:center;padding:6px 4px;white-space:nowrap}<br>.p-cost+.p-arena ul{grid-template-columns:1fr}.portal .cm-tw{padding:0}.portal .cm-tw td:first-child,.portal .cm-tw th:first-child{position:sticky;left:0;background:var(--surface);padding-left:18px;z-index:1}<br>.portal .cm-tw td:last-child,.portal .cm-tw th:last-child{padding-right:18px}.cm-n{gap:5px}.cm-n small{display:none}.portal .cm-tw th,.portal .cm-tw td{padding-left:5px;padding-right:5px}.portal .cm-tw td:first-child,.portal .cm-tw th:first-child{padding-left:18px}}<br> |  |
| interface/cost_modes.py | `JS` | (()=>{const box=document.getElementById('p-cost');if(!box)return;<br>const go=m=>{box.querySelectorAll('[data-to]').forEach(b=>{const on=b.dataset.to===m;b.classList.toggle('on',on);b.setAttribute('aria-pressed',on)});box.querySelectorAll('[data-cm]').forEach(p=>p.hidden=p.dataset.cm!==m)};<br>box.querySelectorAll('[data-to]').forEach(b=>b.onclick=()=>{go(b.dataset.to);try{localStorage.setItem('cost-mode',b.dataset.to)}catch(e){}});<br>try{const m=localStorage.getItem('cost-mode');if(m&&box.querySelector('[data-to="'+m+'"]'))go(m)}catch(e){}<br>box.querySelectorAll('.cm-more').forEach(b=>b.onclick=()=>{const open=b.parentElement.classList.toggle('cm-open');b.textContent=open?'Réduire':'Voir les '+b.dataset.n+' autres'});<br>box.querySelectorAll('.cm-fig').forEach(fig=>{const tip=fig.querySelector('.tip');let last=null;<br>const off=()=>{if(last)last.classList.remove('near');last=null;tip.style.display='none'};<br>fig.querySelectorAll('svg').forEach(svg=>{const pts=[...svg.querySelectorAll('.cm-p')].map(c=>[c,+c.getAttribute('cx'),+c.getAttribute('cy')]);<br>svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),k=svg.viewBox.baseVal.width/r.width,x=(e.clientX-r.left)*k,y=(e.clientY-r.top)*k;<br>let c=null,d=24*k;pts.forEach(p=>{const q=Math.hypot(p[1]-x,p[2]-y);if(q<d){d=q;c=p}});if(!c)return off();if(c[0]===last)return;off();last=c[0];last.classList.add('near');<br>const h=JSON.parse(last.dataset.h);tip.textContent='';const t=document.createElement('b');t.textContent=h[0];tip.append(t);h.slice(1).forEach(l=>{const s=document.createElement('span'),v=document.createElement('em');s.textContent=l[0];v.textContent=l[1];s.append(v);tip.append(s)});<br>tip.style.display='block';const px=c[1]/k,py=c[2]/k,w=tip.offsetWidth;tip.style.left=Math.max(0,Math.min(px+14,r.width-w))+'px';tip.style.top=(px+14+w>r.width?py+16:py-10)+'px'});<br>svg.addEventListener('pointerleave',off)})})})(); |  |
| interface/library.py | `PROV` | {"antigravity": "Antigravity (AI Pro)", "arnict": "Arnict", "claude-pro": "Claude Pro", "codex": "Codex (abonnement)", "google-ai-studio": "Google AI Studio", "google-flow": "Flow", "kie": "Kie", "kie-codex": "Kie", "kie-gemini": "Kie", "liquidai": "Liquid", "nace": "Nace", "nanogpt": "NanoGPT", "openai-codex": "Codex (abonnement)", "openrouter": "OpenRouter", "venice": "Venice"} |  |
| interface/library.py | `MODES` | {"graphic_design": "t2i", "image_edit": "i2i", "image_to_video": "i2v", "logo": "t2i", "music": "music", "text_to_image": "t2i", "text_to_video": "t2v", "tts": "tts", "video_edit": "v2v"} |  |
| interface/library.py | `IMAGE_TOKENS` | [1056, 4160] | medium / high 1024x1024 output tokens (OpenAI gpt-image token tables) |
| interface/library.py | `ROLE_ORDER` | case p.role when 'default' then 0 when 'L1' then 0 when 'L2' then 1 when 'L3' then 2 else 5 end |  |
| interface/library.py | `SERVICE_UNITS` | {"per 1m tokens": "$/M tokens", "per hour": "$/h", "per minute": "$/min", "per search": "$/recherche"} |  |
| interface/library.py | `BENCH_TASK` | {"3d": ["3D", "3D"], "aa_3d": ["AA-3D", "AA-3D"], "backend": ["back-end", "back-end"], "critpt": ["CritPt (physique)", "CritPt (physics)"], "cyber": ["Cyber Index", "Cyber Index"], "dataviz": ["dataviz", "dataviz"], "decision": ["Decision Index", "Decision Index"], "document": ["documents", "documents"], "embeddings": ["qualité", "quality"], "frontend": ["front-end", "front-end"], "fullstack": ["full-stack", "full-stack"], "gamedev": ["jeux", "games"], "gpqa": ["GPQA Diamond", "GPQA Diamond"], "graphicdesign": ["graphisme", "graphic design"], "harvey_lab": ["Harvey LAB (juridique)", "Harvey LAB (legal)"], "healthbench": ["HealthBench", "HealthBench"], "healthbench_pro": ["HealthBench Professional", "HealthBench Professional"], "hle": ["Humanity's Last Exam", "Humanity's Last Exam"], "idx_economics": ["Economics Index", "Economics Index"], "idx_engineering": ["Engineering Index", "Engineering Index"], "idx_finance": ["Finance & Accounting Index", "Finance & Accounting Index"], "idx_legal": ["Legal Index", "Legal Index"], "idx_medical": ["Healthcare & Medical Index", "Healthcare & Medical Index"], "idx_strategy_ops": ["Strategy & Ops Index", "Strategy & Ops Index"], "image_edit": ["retouche d'image", "image editing"], "image_to_video": ["animation d'image", "image to video"], "intelligence": ["Intelligence Index", "Intelligence Index"], "lcr": ["long contexte (LCR)", "long context (LCR)"], "logo": ["logo", "logo"], "mmmu_pro": ["MMMU-Pro", "MMMU-Pro"], "mobileapps": ["applis mobiles", "mobile apps"], "music_instrumental": ["musique instrumentale", "instrumental music"], "music_vocals": ["musique chantée", "vocal music"], "overall": ["global", "overall"], "rerank": ["qualité", "quality"], "rerank_speed": ["vitesse", "speed"], "retrieval_fr": ["recherche en français", "French retrieval"], "scicode": ["SciCode", "SciCode"], "speech_to_speech": ["conversation vocale", "speech to speech"], "speed": ["vitesse", "speed"], "svg": ["SVG", "SVG"], "text": ["texte", "text"], "text_coding": ["code", "coding"], "text_creative": ["écriture créative", "creative writing"], "text_french": ["texte en français", "French text"], "text_to_image": ["image", "text to image"], "text_to_video": ["vidéo depuis texte", "text to video"], "trustworthiness": ["fiabilité", "trustworthiness"], "tts": ["voix", "text to speech"], "uicomponent": ["composants d'interface", "UI components"], "video_edit": ["édition vidéo", "video editing"], "vision": ["vision", "vision"], "webdev": ["développement web", "web development"], "website": ["sites web", "websites"], "wer": ["taux d'erreur (WER)", "word error rate"]} | bench_task -> (fr, en) |
| interface/notifications.py | `HIDDEN` | portal-notifications-hidden.json |  |
| interface/notifications.py | `DAYS` | 30 |  |
| interface/notifications.py | `LIMIT` | 20 | read messages kept in the list; those waiting for an answer are all there |
| interface/notifications.py | `DONE` | {"adopted": "Accepté", "dismissed": "Refusé"} |  |
| interface/page.py | `TABS` | [["home", "🏠", "Vue d'ensemble"], ["chat", "💬", "Texte"], ["image", "🖼️", "Image"], ["video", "🎬", "Vidéo"], ["audio", "🎧", "Audio & musique"], ["memory", "🔎", "Mémoire & recherche"], ["decisions", "🧭", "Décision"], ["subs", "💳", "Abonnements"], ["providers", "🔌", "Fournisseurs"]] |  |
| interface/page.py | `TAB_OF` | {"audio": "audio", "chat": "chat", "decisions": "decisions", "embedding": "memory", "image": "image", "music": "audio", "rerank": "memory", "transcription": "audio", "video": "video"} |  |
| interface/page.py | `LEVELS` | {"L1": ["Économique", "Quotidien : réponses courtes, résumés, petites rédactions"], "L2": ["Intermédiaire", "Analyse en plusieurs étapes, comparaison, rédaction soignée"], "L3": ["Haut de gamme", "Raisonnement profond, synthèse, enjeu important"]} |  |
| interface/page.py | `EFFORT` | {"high": "élevée", "low": "faible", "max": "maximale", "medium": "moyenne", "xhigh": "très élevée"} |  |
| interface/page.py | `ORIGIN` | {"calcul": "Calculé", "méthode des niveaux": "Méthode Pareto", "toi": "Ton choix"} |  |
| interface/page.py | `LOCK_SVG` | <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect class="body" x="4" y="11" width="16" height="10" rx="2.5"/><path class="shut" d="M7.5 11V7.5a4.5 4.5 0 0 1 9 0V11"/><path class="open" d="M7.5 11V6.5a4.5 4.5 0 0 1 8.6-1.9"/></svg> |  |
| interface/page.py | `LOCK_TITLE` | {"False": "Déverrouillé : le router passe seul au modèle qui le dépasse et te prévient sur Telegram. Cliquer pour verrouiller.", "True": "Verrouillé : s’il est dépassé dans sa catégorie, le changement attend ta validation sur Telegram. Cliquer pour déverrouiller."} |  |
| interface/page.py | `RUN_HTML` | <div class="run"><button id="runbtn" type="button">▶ Lancer le cycle complet</button><div id="runstate" class="mute small"></div></div> |  |
| interface/page.py | `LANG_HTML` | <div class="lang"><a href="/" data-lang="en">English</a><span class="sep">·</span><a href="/fr/" data-lang="fr" class="on">Français</a></div> |  |
| interface/page.py | `LANG_JS` | (function(){const want=localStorage.getItem('walterLang'),here=document.documentElement.lang;<br>if(want&&want!==here){location.replace((want==='fr'?'/fr/':'/')+location.hash);return}<br>document.querySelectorAll('.lang a').forEach(a=>a.addEventListener('click',()=>localStorage.setItem('walterLang',a.dataset.lang)))})(); |  |
| interface/page.py | `PORTAL_BRIDGE` | if(window.parent!==window){const O=location.origin,lab=document.querySelector('label.f .mute');<br>function navPost(){parent.postMessage({type:'walter-panel-nav',items:[...links].map(a=>({id:a.dataset.tab,label:a.dataset.label,count:a.dataset.count\|\|''})),<br>active:cur,filter:{label:'Mes choix ≠ n°1',count:lab?lab.textContent.replace(/[()]/g,''):'',on:d.checked},<br>run:{label:'Lancer le cycle complet',disabled:rb.disabled,state:rs.textContent}},O)}<br>const show0=show;show=t=>{show0(t);navPost()};<br>new MutationObserver(navPost).observe(rs,{childList:true,characterData:true,subtree:true});<br>new MutationObserver(navPost).observe(rb,{attributes:true,attributeFilter:['disabled']});<br>window.addEventListener('message',e=>{if(e.origin!==O\|\|e.source!==parent)return;const m=e.data\|\|{};<br>if(m.type==='walter-panel-go'&&m.id){show(m.id);history.replaceState(null,'','#'+m.id);scrollTo(0,0)}<br>else if(m.type==='walter-panel-search'){q.value=m.q\|\|'';filter()}<br>else if(m.type==='walter-panel-filter'){d.checked=!!m.on;filter();navPost()}<br>else if(m.type==='walter-panel-run'){if(!rb.disabled)rb.click()}<br>else if(m.type==='walter-panel-hello')navPost()});<br>navPost()} |  |
| interface/page.py | `ORIGIN_ICON` | {"email": "📧 mail", "measure": "📏 mesure", "owner": "✍️ toi", "web": "🌐 web"} |  |
| interface/page.py | `METRIC_FR` | {"limit_note": "limite", "messages_5h": "messages par 5 h", "messages_week": "messages par semaine", "plan_change": "événement", "price_usd_month": "prix par mois", "tokens_month": "tokens par mois", "usd_value_month": "valeur API par mois"} |  |
| interface/page.py | `EXCLUDED` | {"not included in Pro (usage credits at API price)": "non inclus dans Pro (crédits payés au prix API)"} |  |
| interface/portal_art.py | `MAKERS` | [["claude", "claude-color", "#d97757"], [["gpt", "realtime-1", "text-embedding"], "openai", "#e8e8e8"], [["gemini", "nano-banana", "lyria"], "gemini-color", "#4f8ef7"], ["mistral", "mistral-color", "#fa7a1e"], ["kimi", "moonshot", "#9aa4ff"], ["deepseek", "deepseek-color", "#4d6bfe"], ["grok", "grok", "#dddddd"], ["musicgen", "meta-color", "#3b82f6"], ["muse", "meta-color", "#3b82f6"], ["tencent", "hunyuan-color", "#4aa8ff"], ["mimo", "xiaomimimo", "#ff8a3d"], ["step", "stepfun-color", "#3ad1c8"], ["minimax", "minimax-color", "#f0476a"], [["qwen", "fun-realtime"], "qwen-color", "#7b6cf6"], ["glm", "zhipu-color", "#4f7cff"], [["seedance", "seedream"], "bytedance-color", "#4aa3ff"], ["pixverse", "pixverse-color", "#b06cff"], [["wan", "happywan", "happyhorse"], "alibabacloud-color", "#ff7a1a"], ["mai-", "microsoft-color", "#4aa3ff"], ["flux", "flux", "#dddddd"], ["kling", "kling-color", "#35d07f"], ["runway", "runway", "#dddddd"], ["stable", "stability-color", "#a06bff"], [["eleven", "scribe"], "elevenlabs", "#dddddd"], ["fish-audio", "fishaudio", "#dddddd"], ["suno", "suno", "#ff9d4d"], [["voyage", "rerank-2-5"], "voyage-color", "#3fb6a8"], [["rerank", "embed-"], "cohere-color", "#d18ee2"], ["jina", "jina", "#dddddd"], ["bge", "baai", "#6fa8ff"], ["d1", "liquid", "#dddddd"], ["mercury", "inception", "#dddddd"], ["heygen", null, "#5ec8d8"]] |  |
| interface/portal_art.py | `PROVIDER_LOGOS` | {"Antigravity": "gemini-color", "ChatGPT": "openai", "Claude": "claude-color", "Codex": "openai", "Flow": "google-color", "Gemini": "gemini-color", "Google": "gemini-color", "Liquid": "liquid", "OpenAI": "openai", "OpenRouter": "openrouter"} |  |
| interface/portal_art.py | `_PALE` | ["#e8e8e8", "#dddddd"] | e8e8e8", "#dddddd") |
| interface/portal_view.py | `EFFORT` | {"high": "élevée", "low": "faible", "max": "maximale", "medium": "moyenne", "xhigh": "très élevée"} |  |
| interface/portal_view.py | `EFFORT_DOTS` | {"high": 3, "low": 1, "max": 5, "medium": 2, "xhigh": 4} |  |
| interface/portal_view.py | `ORIGIN` | {"calcul": "Calculé d’après les classements", "méthode des niveaux": "Méthode Pareto", "toi": "Ton choix"} |  |
| interface/portal_view.py | `GROUPS` | {"audio": [["", ["tts", "stt", "stt_live", "speech_to_speech", "music"]]], "chat": [["Code et interfaces", ["coding", "fullstack", "mobile_app", "frontend", "ui_component", "gamedev", "3d", "svg", "dataviz", "cybersecurity"]], ["Savoirs et métiers", ["engineering", "science", "medical", "legal", "finance", "strategy"]], ["Textes, documents et images", ["writing", "document", "long_context", "vision", "voice_assist"]], ["Fonctionnement interne de Walter", ["memory_extraction", "memory_understanding", "memory_synthesis", "memory_vision", "summarization", "devboard_reading"]]], "image": [["", ["text_to_image", "image_edit", "graphic_design", "logo"]]], "video": [["Retouche", ["video_edit"]]]} |  |
| interface/portal_view.py | `SHORT` | {"3d": "3D", "coding": "Code et agents", "dataviz": "Graphiques", "decision": "Choix rapide", "decision_vision": "Choix rapide sur image", "devboard_reading": "Suivi des projets", "document": "Documents et PDF", "embeddings": "Recherche par le sens", "finance": "Finance", "frontend": "Site web", "fullstack": "Appli complète", "gamedev": "Jeu", "graphic_design": "Affiche et graphisme", "image_edit": "Retouche", "legal": "Droit", "logo": "Logo", "long_context": "Longs documents", "medical": "Santé", "memory_extraction": "Extraction mémoire", "memory_synthesis": "Synthèse mémoire", "memory_understanding": "Compréhension", "memory_vision": "Albums photo", "mobile_app": "Appli mobile", "rerank": "Tri des résultats", "science": "Sciences", "speech_to_speech": "Conversation en direct", "strategy": "Stratégie", "stt": "Transcription", "stt_live": "Dictée en direct", "summarization": "Résumé", "svg": "Dessin vectoriel", "text_to_image": "Création d’image", "tts": "Voix", "ui_component": "Composants", "video_edit": "Montage et retouche", "vision": "Analyse d’image", "voice_assist": "Aide en appel", "writing": "Écriture"} |  |
| interface/portal_view.py | `FAMILY` | {"Vidéo depuis texte": "Créer depuis un texte"} |  |
| interface/portal_view.py | `USES` | {"Action": ["Action", "v_action"], "Budget / brouillon": ["Brouillon", "v_draft"], "Premium / cinématique": ["Cinéma", "v_premium"], "UGC": ["Style réseaux sociaux", "v_ugc"], "Équilibré": ["Usage courant", "v_default"]} |  |
| interface/portal_view.py | `SHOWN` | 3 | models on a card, closed and open |
| interface/portal_view.py | `UNFOLDED` | 7 | models on a card, closed and open |
| interface/portal_view.py | `DAYS` | ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."] |  |
| interface/portal_view.py | `CARD_JS` | const rsWhen=(t,tz)=>{const o={};new Intl.DateTimeFormat('fr-FR',{timeZone:tz,weekday:'short',day:'2-digit',month:'2-digit',hour:'numeric',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(t)).forEach(x=>o[x.type]=x.value);<br>return o.weekday+' '+o.day+'/'+o.month+', '+Number(o.hour)+' h '+o.minute};<br>const rsIn=t=>{const d=(new Date(t)-Date.now())/864e5;return d<1?Math.max(0,Math.round(d*24))+' h':d.toLocaleString('fr-FR',{maximumFractionDigits:1})+' j'};<br>window.RS_CARD=(el,p)=>{const tz=el.closest('[data-tz]').dataset.tz,n=el.querySelector('[data-k="in"]'),w=el.querySelector('[data-k="when"]'),b=el.querySelector('[data-rs]'),r=p.resets;if(p.current.resets_at){if(w)w.textContent=rsWhen(p.current.resets_at,tz);if(n)n.textContent=rsIn(p.current.resets_at)}<br>if(b)b.innerHTML=!r?'<b class="none">aucun connu</b>':!r.count?'<b class="none">aucun</b>':'<b class="has">'+Number(r.count)+' disponible'+(r.count>1?'s':'')+'</b>'+(r.until?'<small>à utiliser avant '+rsWhen(r.until,tz)+'</small>':'')};<br>const pvLabel={low:'bas',empty:'épuisé'};<br>const pvLogo=p=>{const lg={openrouter:'openrouter',liquid:'liquid','google-ai-studio':'gemini-color'}[p.id];return lg?'<i class="lg lg-'+lg+'"></i>':'<i class="lg mono">'+pvE(p.name[0])+'</i>'};<br>window.PV_HOME=o=>{const box=document.getElementById('pv-home');if(box)box.innerHTML=o.providers.slice(0,3).map(p=>{const known=p.left_usd!=null;<br>return '<article class="p-card p-tile"><h4>'+pvLogo(p)+pvE(p.name)+'</h4><div class="p-big"><b>'+(known?usd(p.left_usd):'—')+'</b><span'+(p.state==='low'?' class="amber"':p.state==='empty'?' class="red"':'')+'>'+(known?(pvLabel[p.state]\|\|'de solde'):'solde non lu')+'</span></div>'<br>+'<dl class="p-kv"><div><dt>Dépensé en 7 jours</dt><dd>'+(p.spent_7d_usd?usd(p.spent_7d_usd):'0 $')+'</dd></div><div><dt>Tient encore</dt><dd>'+(p.days_left==null&&known&&!p.spent_7d_usd?'pas d’usage récent':pvDays(p.days_left))+'</dd></div></dl></article>'}).join('')};<br>window.PV_CARD=p=>{const why=p.error?'lecture impossible ('+p.error+')':(p.readable?[p.left_native,p.note].filter(Boolean).join(' · '):(p.note\|\|''));<br>const known=p.left_usd!=null,label=pvLabel[p.state];<br>return '<article class="p-card p-prov-card"><h4>'+pvLogo(p)+pvE(p.name)+'</h4><p class="role">'+pvE(p.role)+'</p>'<br>+'<div class="p-big'+(known?'':' none')+'"><b>'+(known?usd(p.left_usd):'Solde non lu')+'</b>'+(label?'<span class="'+(p.state==='empty'?'red':'amber')+'">'+label+'</span>':'')+'</div>'<br>+'<p class="why">'+(pvE(why)\|\|'&nbsp;')+'</p>'<br>+'<dl><div><dt>Dépensé en 7 jours</dt><dd>'+(p.spent_7d_usd?usd(p.spent_7d_usd):'0 $')+'</dd></div><div><dt>Tient encore</dt><dd>'+pvDays(p.days_left)+'</dd></div></dl></article>'}; |  |
| interface/providers.py | `LOW_USD` | 5.0 | same first step as the guardian's credit warning (guardian/checks.py CREDIT_STEPS_USD) |
| interface/providers.py | `SPEND_DAYS` | 7 |  |
| interface/providers.py | `LASTS_DAYS` | 60 | a balance under LOW_USD that still lasts this long at the current pace is not « bas » |
| interface/providers.py | `MAX_DAYS` | 366 | beyond a year the pace says nothing: shown « plus d’un an » |
| interface/providers.py | `TIMEOUT` | 15 |  |
| interface/providers.py | `PREPAID` | [["openrouter", "OpenRouter", ["openrouter"], "Modèles revendus (texte, image, vidéo), dernier recours payant"], ["kie", "Kie", ["kie", "kie-codex", "kie-gemini", "kie-media"], "Claude, GPT, Gemini et médias (image, vidéo, musique) à prix réduit"], ["nanogpt", "NanoGPT", ["nanogpt"], "Modèles non censurés"], ["nace", "Nace", ["nace"], "Décision Drex Max (secours du poste décision)"], ["liquid", "Liquid", ["liquid"], "Décision D1.2 Ultra (poste décision)"], ["google-ai-studio", "Google AI Studio", ["google-ai-studio"], "Appels vocaux Telegram (Gemini Live)"]] |  |
| interface/providers.py | `SUBSCRIPTION_PROVIDER` | {"anthropic-pro": "Claude", "anthropic-pro-2": "Claude", "google-ai-pro": "Antigravity (Google)", "openai-plus": "Codex (ChatGPT)"} |  |
| interface/providers.py | `UNREADABLE` | {"google-ai-studio": "facturé par Google, solde non exposé par l’API", "liquid": "Liquid n’expose pas son solde par API"} |  |
| interface/translate.py | `PHRASES` | {" $ achetés au total": " $ bought in total", " $ par mois": " $ per month", " $ réservés": " $ held", " % de lectures en cache ; tokens par mois = valeur ÷ prix moyen du million sur ce mélange.": " % cache reads; tokens per month = value ÷ average price per million on that mix.", " : valeur du forfait entièrement utilisé, sur un usage agentique de ": ": value of the plan fully used, on an agentic workload with ", " ; cycle complet automatique toutes les 48 heures, page republiée après chacune de tes réponses.": "; full cycle every 48 hours, page republished after each of your answers.", " Md": " B", " crédits": " credits", " de valeur API": " of API value", " de valeur API sur ": " of API value on ", " encore disponibles.": " still available.", " jours": " days", " payés, ": " paid, ", " points de compteur": " meter points", " récupérés pour ": " recovered for ", " · puis ": " · then ", " × le prix de la semaine": " × the week’s price", " — semaine en cours : ": " — current week: ", "$/img estimé": "$/img estimated", "$/recherche": "$/search", "$/requête": "$/request", "(abonnement)": "(subscription)", "(compte ": "(account ", "(gratuit)": "(free)", "(même modèle)": "(same model)", "(pas de fournisseur branché)": "(no provider wired)", "(proposé par aucun de nos fournisseurs)": "(offered by none of our providers)", "(si payant)": "(if paid)", "(utilisé par le Router)": "(used by the Router)", ", échelle logarithmique": ", log scale", "1 crédit = ": "1 credit = ", "7 jours glissants": "rolling 7 days", "AA ne teste pas encore la vision : classé sur l'index texte, parmi ceux qui lisent les images": "AA does not test vision yet: ranked on the text index, among models that read images", "Abonnement": "Subscription", "Abonnements": "Subscriptions", "Abonnements cette semaine": "Subscriptions this week", "Abonnements indisponibles : ": "Subscriptions unavailable: ", "Abscisse : ": "X axis: ", "Aide texte pendant un appel vocal": "Text helper during a phone call", "Analyse d'image": "Image analysis", "Analyse de document / PDF": "Document / PDF analysis", "Analyse en plusieurs étapes, comparaison, rédaction soignée": "Multi-step analysis, comparison, careful writing", "Analyse multimodale d'albums mémoire": "Multimodal memory album analysis", "Animer une image": "Animate an image", "Appels vocaux Telegram (Gemini Live)": "Telegram voice calls (Gemini Live)", "Application full-stack (agent)": "Full-stack app (agent)", "Application mobile (agent)": "Mobile app (agent)", "Arena retouche d'image": "Arena image editing", "Arnict n’expose pas son solde par API": "Arnict exposes no balance through its API", "Au rythme actuel": "At the current pace", "Aucun modèle": "No model", "Audio & musique": "Audio & music", "Bibliothèque des modèles": "Model library", "Bibliothèque des modèles — Walter Router": "Model library — Walter Router", "Budget / brouillon": "Budget / draft", "Calcul": "Calculation", "Calculé": "Computed", "Capacité du forfait utilisé à 100 %": "Plan capacity at 100 % use", "Ce que tes forfaits valent au prix API : notre mesure sur ton compte et les chiffres publiés par SemiAnalysis. Information seulement, le routage ne change pas.": "What your plans are worth at API prices: our measurement on your account and the figures published by SemiAnalysis. Information only, routing is unchanged.", "Ce qu’il reste sur chaque compte prépayé, ce que Walter y a dépensé ces 7 derniers jours et combien de temps le solde tient à ce rythme. Soldes lus en direct sur le compte de chaque fournisseur (lecture gratuite) à l’ouverture de cet onglet.": "What is left on each prepaid account, what Walter spent there over the last 7 days and how long the balance lasts at that pace. Balances read live on each provider’s account (a free read) when this tab opens.", "Classement inaccessible : ": "Leaderboard unreachable: ", "Classements recalculés le ": "Leaderboards recomputed on ", "Claude, GPT et médias (image, vidéo, musique) à prix réduit": "Claude, GPT and media (image, video, music) at a discount", "Code / back-end / agentique": "Code / back-end / agentic", "Codex (abonnement) inclus": "Codex (subscription) included", "Codex (secours)": "Codex (fallback)", "Composant d'interface": "UI component", "Compréhension et dossiers vivants": "Understanding and living dossiers", "Compteur Claude estimé = entrée + écriture en cache + 5 × sortie, lectures en cache gratuites, sur une capacité tirée de SemiAnalysis tant qu’il n’est pas calibré. ": "Estimated Claude meter = input + cache writes + 5 × output, cache reads free, over a capacity taken from SemiAnalysis until it is calibrated. ", "Compteur et consommation des 7 derniers jours": "Meter and usage over the last 7 days", "Compteur hebdo": "Weekly meter", "Consommation indisponible : ": "Usage unavailable: ", "Conversation vocale temps réel": "Real-time voice conversation", "Conversion sur ModelDial : quota mesuré du forfait sur le modèle de référence (celui des niveaux L1 à L3 quand le forfait les sert). Le compteur est commun à tous les modèles du forfait : la valeur est une lecture sur ce modèle, pas une somme. Compteurs relus après chaque tour d’agent et toutes les 30 minutes.": "Converted with ModelDial: the plan’s measured quota on the reference model (the L1–L3 model when the plan serves it). The meter is shared by every model of the plan: the value is a reading on that model, not a sum. Meters re-read after each agent turn and every 30 minutes.", "Coût AA officiel": "Official AA cost", "Coût du million": "Cost per million", "Coût du million à ton rythme": "Cost per million at your pace", "Coût du million à ton rythme = prix de la semaine ÷ tokens de la semaine. ": "Cost per million at your pace = the week’s price ÷ the week’s tokens. ", "Coût réel": "Real cost", "Cybersécurité": "Cybersecurity", "Décision": "Decision", "Décision D1.2 Ultra (poste décision)": "D1.2 Ultra decision (decision poste)", "Décision Drex Max (secours du poste décision)": "Drex Max decision (fallback of the decision poste)", "Dépensé (7 j)": "Spent (7 d)", "Ensuite : ": "Then: ", "Extraction mémoire structurée": "Structured memory extraction", "Finance / comptabilité / économie": "Finance / accounting / economics", "Flow à la main": "Flow, by hand", "Forfait entier": "Whole plan", "Fournisseurs": "Providers", "Fournisseurs (ordre, prix)": "Providers (order, price)", "Frontière de Pareto": "Pareto frontier", "Gemini AI Pro (crédits Flow)": "Gemini AI Pro (Flow credits)", "Graphisme / affiche": "Graphic design / poster", "Haut de gamme": "High end", "Indice AA": "AA index", "Indice AA en fonction du coût réel par tâche": "AA index vs real cost per task", "Ingénierie": "Engineering", "Intermédiaire": "Intermediate", "Jeu (canvas / HTML5)": "Game (canvas / HTML5)", "Juridique / droit": "Legal", "Kie (payant)": "Kie (paid)", "Le router conserve sa dernière lecture valable pendant 21 jours.": "The router keeps its last valid reading for 21 days.", "Lecture du développement (tableau)": "Development reading (board)", "Liquid n’expose pas son solde par API": "Liquid exposes no balance through its API", "Logo / identité visuelle": "Logo / visual identity", "Long contexte (très longs documents)": "Long context (very long documents)", "Lus en cache": "Cache reads", "Mes choix ≠ n°1": "My picks ≠ #1", "Modèle": "Model", "Modèle de décision (routage d'intention, tri)": "Decision model (intent routing, triage)", "Modèle de décision avec image (navigation, traitement d'images en masse)": "Decision model with images (browsing, bulk image processing)", "Modèle retenu": "Selected model", "Modèles exécutables": "Runnable models", "Modèles non censurés": "Uncensored models", "Modèles revendus (texte, image, vidéo), dernier recours payant": "Resold models (text, image, video), last paid resort", "Modèles suivis": "Models tracked", "Musique": "Music", "Mémoire & recherche": "Memory & search", "Méthode Pareto": "Pareto method", "Météo": "Weather", "Niveau": "Level", "Niveaux actifs : ta méthode sur la frontière AA, abonnements à leur prix de revient ModelDial": "Active levels: your method on the AA frontier, subscriptions at their ModelDial cost price", "Niveaux retenus": "Selected levels", "Notre mesure": "Our measurement", "Notre mesure ChatGPT = valeur API consommée entre deux lectures du compteur ÷ points gagnés, ramenée à 100 % (un plancher : l’usage hors de la VM fait monter le compteur sans tokens vus ici). ": "Our ChatGPT measurement = API value used between two meter readings ÷ points gained, scaled to 100 % (a floor: usage outside the VM moves the meter without tokens seen here). ", "N°1 Design Arena, si différent": "Design Arena #1, if different", "Optimum de Pareto calculé par ta méthode sur la frontière AA": "Pareto optimum computed with your method on the AA frontier", "Origine": "Origin", "Origine : « Ton choix » = modèle fixé par toi ; « Calculé » = meilleur modèle exécutable selon les classements\npondérés ; « Méthode Pareto » = niveaux L1, L2, L3. Un trait orange en marge signale un choix de ta part différent du n°1 mesuré, avec la raison.": "Origin: “Your pick” = model you set; “Computed” = best runnable model on the weighted leaderboards; “Pareto method” = levels L1, L2, L3. An orange bar in the margin marks a pick of yours that differs from the measured #1, with the reason.", "Page générée le ": "Page generated on ", "Part du quota hebdomadaire utilisée (compteur réel), valeur API que cela représente et ce qu’il reste à prendre avant la remise à zéro": "Share of the weekly quota used (real meter), the API value it represents and what is left to take before the reset", "Pas de données AA.": "No AA data.", "Pour ChatGPT Plus, les tokens observés proviennent des sessions Codex de la VM et du journal de Walter Router. ": "For ChatGPT Plus, observed tokens come from the VM's Codex sessions and the Walter Router journal. ", "Premium / cinématique": "Premium / cinematic", "Prix": "Price", "Prix : texte en dollars par million de tokens (entrée/sortie), image par image, vidéo par seconde (plage selon la résolution) ;\n« estimé » lorsque le fournisseur facture au token.": "Prices: text in dollars per million tokens (input/output), images per image, video per second (range by resolution); “estimated” when the provider bills per token.", "Prix de référence publié par Artificial Analysis": "Reference price published by Artificial Analysis", "Proposition du dernier calcul : ": "Latest computation proposes: ", "Quelques modèles texte": "A few text models", "Quota épuisé": "Quota spent", "Quotidien : réponses courtes, résumés, petites rédactions": "Everyday: short answers, summaries, small writing", "Raisonnement profond, synthèse, enjeu important": "Deep reasoning, synthesis, high stakes", "Rang": "Rank", "Rang du modèle retenu sur le classement Design Arena de chaque tâche": "Rank of the selected model on each task's Design Arena leaderboard", "Recalculé avec le prix du fournisseur utilisé": "Recomputed with the price of the provider in use", "Recherche web": "Web search", "Rechercher": "Search", "Reclassement de résultats (rerank)": "Result reranking", "Remise à zéro": "Resets", "Reste cette semaine": "Left this week", "Reste à prendre": "Left to take", "Retouche / édition d'image": "Image retouching / editing", "Rédaction / qualité d'écriture": "Writing quality", "Résumé / compression de contexte": "Summarisation / context compression", "SVG / vectoriel": "SVG / vector", "Santé / médical": "Health / medical", "Sciences / recherche avancée": "Science / advanced research", "Score /100 : moyenne pondérée des classements indiqués sous chaque tâche": "Score /100: weighted average of the leaderboards listed under each task", "Secours": "Fallback", "Semaines précédentes": "Previous weeks", "SemiAnalysis, rapport du ": "SemiAnalysis, report of ", "Site web / landing": "Website / landing page", "Soldes indisponibles : ": "Balances unavailable: ", "Stratégie / conseil / opérations": "Strategy / consulting / operations", "Synthèse cognitive transversale": "Cross-cutting cognitive synthesis", "Texte": "Text", "Texte général (niveaux L1/L2/L3)": "General text (levels L1/L2/L3)", "Tokens par mois": "Tokens per month", "Ton choix": "Your pick", "Transcription (parole vers texte)": "Transcription (speech to text)", "Transcription en direct (dictée)": "Live transcription (dictation)", "Tâche": "Task", "Utilisé": "Used", "Utilisé par": "Used by", "Valeur API": "API value", "Valeur API = tokens réellement consommés, au prix catalogue de l’éditeur. ": "API value = tokens actually used, at the vendor’s list price. ", "Valeur API par mois": "API value per month", "Valeur API restante": "API value left", "Valeur API récupérée": "API value recovered", "Vectorisation (embeddings)": "Embeddings", "Vidéo": "Video", "Vidéo depuis texte": "Text to video", "Visualisation de données": "Data visualisation", "Voix (lecture)": "Voice (text to speech)", "Vue d'ensemble": "Overview", "accès fermé par Venice": "access closed by Venice", "aucun modèle exécutable": "no runnable model", "avant la remise à zéro": "before the reset", "classement inaccessible": "leaderboard unreachable", "classements inaccessibles": "leaderboards unreachable", "combinaisons modèle × niveau de réflexion exécutables": "runnable model × reasoning-level combinations", "compteur non lisible : consommation non mesurée": "meter not readable: usage not measured", "coût officiel par tâche AA (prix de référence)": "official cost per AA task (reference price)", "coût réel par tâche AA (meilleur fournisseur)": "real cost per AA task (best provider)", "du prix API": "of the API price", "en cours : il faut 3 points de compteur dans une même semaine": "in progress: needs 3 meter points within one week", "estimé": "estimated", "estimé, à calibrer": "estimated, to calibrate", "facturé par Google, solde non exposé par l’API": "billed by Google, no balance exposed through the API", "non inclus dans Pro (crédits payés au prix API)": "not included in Pro (credits paid at API price)", "non lu": "not read", "n°1 mesuré : ": "measured #1: ", "offert (prix catalogue ": "free offer (list price ", "par mois": "per month", "pas de fournisseur branché": "no provider wired", "pas encore classée sur ce benchmark": "not ranked on this benchmark yet", "prix de revient": "cost price", "réel": "real", "réflexion faible": "reasoning: low", "réflexion maximale": "reasoning: maximum", "réflexion moyenne": "reasoning: medium", "réflexion très élevée": "reasoning: very high", "réflexion élevée": "reasoning: high", "tâches de fond": "background jobs", "version supérieure de ": "newer version of ", "via Codex (abonnement)": "via Codex (subscription)", "Économique": "Economy", "Édition de vidéo": "Video editing", "Équilibré": "Balanced", "État": "Status", "× le prix": "× the price", "à calibrer avec le pourcentage hebdomadaire affiché par claude.ai": "to calibrate with the weekly percentage shown by claude.ai", "— (un seul fournisseur)": "— (single provider)", "▶ Lancer le cycle complet": "▶ Run the full cycle", "🎨 Spécialisations Design Arena": "🎨 Design Arena specialisations", "💳 Abonnements cette semaine": "💳 Subscriptions this week", "📈 Indice d'intelligence et coût par tâche": "📈 Intelligence index and cost per task", "🔌 Fournisseurs": "🔌 Providers", "🧠 Niveaux de réflexion": "🧠 Reasoning levels"} |  |
| interface/translate.py | `FRENCH_MARKERS` | ["Fournisseur", "Secours", "Abonnement", "Modèle", "Tâche", "réflexion", "Calculé", "mesuré", "Économique", "Vidéo", "Coût", "Rechercher", "Lancer", "généré", "estimé", "Équilibré"] |  |
| interface/translate.py | `JS` | {"' $ et ne tient pas deux mois au rythme actuel\"'": "' $ and not lasting two months at the current pace\"'", "' $ par tâche'": "' $ per task'", "' (échec)'": "' (failed)'", "' jours'": "' days'", "' title=\"Moins de '": "' title=\"Under '", "'Dernière vérification enregistrée ; lecture en direct en cours… '": "'Last stored check; live read in progress… '", "'Déverrouiller ce modèle ? Le router passera seul au modèle qui le dépasse dans sa catégorie, sans attendre ta validation ; tu seras prévenu sur Telegram.'": "'Unlock this model? The router will switch by itself to the model overtaking it in its category, without waiting for your approval; you will be told on Telegram.'", "'Déverrouillé : le router suivra seul le meilleur modèle de cette catégorie.'": "'Unlocked: the router will follow the best model of this category by itself.'", "'Déverrouillé : le router vient de passer au modèle qui le dépassait. La page se met à jour…'": "'Unlocked: the router has just switched to the model overtaking it. The page is updating…'", "'Enregistré, la page se met à jour…'": "'Saved, the page is updating…'", "'Envoi…'": "'Sending…'", "'Indice '": "'Index '", "'Refusé'": "'Refused'", "'Résilier ce plan ? Il sortira de tes abonnements (gardé dans l’historique).'": "'Cancel this plan? It leaves your plans (kept in the history).'", "'Soldes lus en direct le '": "'Balances read live on '", "'Verrouillé : un changement attendra ta validation sur Telegram.'": "'Locked: a change will wait for your approval on Telegram.'", "'compteur non lisible : quota non mesuré'": "'meter not readable: quota not measured'", "'démarrage'": "'starting'", "'fr-FR'": "'en-GB'", "'lecture impossible ('": "'read failed ('", "'moins d’un jour'": "'under a day'", "'plus d’un an'": "'over a year'", "'Échec de l’envoi'": "'Sending failed'", "Cycle en cours — ": "Cycle running — ", "Dernier cycle complet : ": "Last full cycle: ", "Lancement…": "Starting…", "Lancer maintenant le cycle complet ? Collecte des classements, recalcul, analyse par le modèle économique, notifications et republication de cette page (20 à 60 minutes).": "Run the full cycle now? Leaderboard collection, recomputation, analysis by the economy model, notifications and republication of this page (20 to 60 minutes).", "Statut indisponible": "Status unavailable", "data-l=\"Au rythme actuel\"": "data-l=\"At the current pace\"", "data-l=\"Dépensé (7 j)\"": "data-l=\"Spent (7 d)\"", "data-l=\"Remise à zéro\"": "data-l=\"Resets\"", "data-l=\"Reste cette semaine\"": "data-l=\"Left this week\"", "data-l=\"Reste\"": "data-l=\"Left\"", "data-l=\"Valeur API restante\"": "data-l=\"API value left\"", "data-l=\"État\"": "data-l=\"Status\"", "ok:'Correct',low:'Bas',empty:'Épuisé',unreadable:'Non lisible',unknown:'Lecture impossible'": "ok:'Fine',low:'Low',empty:'Empty',unreadable:'Not readable',unknown:'Read failed'", "Échec du lancement": "Launch failed"} |  |
| interface/translate.py | `STEPS` | {"1/4 recherche et analyse": "1/4 research and analysis", "2/4 agent de recherche (modèle économique)": "2/4 research agent (economy model)", "3/4 analyse finale et notifications": "3/4 final analysis and notifications", "4/4 Hermes et page": "4/4 Hermes and page"} |  |
| interface/translate.py | `BOARD_TASKS_EN` | {"animation d'image": "image animation", "embeddings latence": "embeddings latency", "fidélité (100 − WER)": "accuracy (100 − WER)", "musique": "music", "recherche en français": "French retrieval", "rerank latence": "rerank latency", "retouche d'image": "image editing", "texte": "text", "vidéo depuis texte": "text to video", "vitesse": "speed", "voix": "voice"} |  |
| interface/translate.py | `_SOURCES` | ["AA", "AA Decision", "AA STT", "Design Arena", "Arena", "BridgeBench", "Agentset", "MTEB"] |  |
| llm/antigravity_oauth.py | `GRANT` | antigravity-subscription |  |
| llm/antigravity_oauth.py | `UPSTREAM` | https://daily-cloudcode-pa.googleapis.com/v1internal: |  |
| llm/antigravity_oauth.py | `PROJECT` | aicode-consumers |  |
| llm/antigravity_oauth.py | `LEVELS` | ["low", "medium", "high", "xhigh"] |  |
| llm/antigravity_oauth.py | `EFFORT_OF` | {"high": "high", "low": "low", "max": "xhigh", "medium": "medium", "minimal": "low", "non-reasoning": "low", "none": "low", "xhigh": "xhigh"} |  |
| llm/antigravity_oauth.py | `_MIN_OUTPUT_TOKENS` | {"high": 12000, "low": 6000, "medium": 8192, "xhigh": 32768} |  |
| llm/antigravity_subscription.py | `PROVIDER` | antigravity |  |
| llm/antigravity_subscription.py | `DENY_ALL` | {"permissions": {"deny": ["read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "command(*)", "mcp(*)", "unsandboxed(*)"]}} |  |
| llm/antigravity_subscription.py | `EFFORTS` | ["low", "medium", "high", "xhigh"] | xhigh: Gemini 4 Neon/Hydrogen (2026-12-04) |
| llm/antigravity_subscription.py | `EFFORT_OF` | {"high": "high", "low": "low", "max": "xhigh", "medium": "medium", "minimal": "low", "non-reasoning": "low", "none": "low", "xhigh": "xhigh"} |  |
| llm/antigravity_subscription.py | `NO_TOOLS` | Answer directly in text from your own knowledge. You have no tools: do not try to read or write files, run commands or open pages. |  |
| llm/antigravity_subscription.py | `METER_EVERY_S` | 60 | at most one quota re-read per minute, however many calls |
| llm/claude_login.py | `CLIENT` | 9d1c250a-e61b-44d9-88ed-5944d1962f5e | the official CLI's public client |
| llm/claude_login.py | `REDIRECT` | https://platform.claude.com/oauth/code/callback |  |
| llm/claude_login.py | `AUTHORIZE` | https://claude.ai/oauth/authorize |  |
| llm/claude_login.py | `TOKEN` | https://platform.claude.com/v1/oauth/token |  |
| llm/claude_login.py | `PROFILE` | https://api.anthropic.com/api/oauth/profile |  |
| llm/claude_login.py | `SCOPES` | user:profile user:inference |  |
| llm/claude_login.py | `PLANS` | {"claude_max": "max", "claude_pro": "pro", "claude_team": "team"} |  |
| llm/claude_subscription.py | `PROVIDER` | claude-pro |  |
| llm/claude_subscription.py | `GRANT` | claude-subscription |  |
| llm/claude_subscription.py | `UPSTREAM` | https://api.anthropic.com/v1/messages |  |
| llm/decision.py | `TYPES` | ["noul", "choice", "score", "number", "date", "text", "spans", "box", "boxes"] |  |
| llm/decision.py | `MAX_QUESTIONS` | 32 |  |
| llm/decision.py | `MAX_INSTRUCTIONS` | 6000 |  |
| llm/decision.py | `DEFAULT_POLICY` | {"assign": null, "escalate_below": null, "failover_after_ms": null, "hedge_after_ms": null, "max_timeout_s": null, "media_fallback": null, "memo_ttl_s": 0, "sampling": null, "settle_after_ms": null} | undeclared: no reuse |
| llm/decision.py | `MEMO_SIZE` | 512 |  |
| llm/decision.py | `DATE_ORDERS` | ["dmy", "mdy", "ymd"] |  |
| llm/decision.py | `WALTER_ONLY` | ["order", "resolve"] | read by Walter, never sent to a provider |
| llm/decision.py | `RESOLVE` | ["date"] | `resolve: "date"` on spans: each passage read as a calendar date by Walter (resolve_date) |
| llm/decision.py | `MEDIA_TYPES` | ["image", "audio"] |  |
| llm/decision.py | `MAX_MEDIA` | 8 |  |
| llm/decision.py | `NOT_FOUND` | 0.5 | a value or an option under this probability is absent (Liquid's own threshold) |
| llm/decision.py | `_WEEKDAYS` | {"dimanche": 6, "friday": 4, "jeudi": 3, "lundi": 0, "mardi": 1, "mercredi": 2, "monday": 0, "samedi": 5, "saturday": 5, "sunday": 6, "thursday": 3, "tuesday": 1, "vendredi": 4, "wednesday": 2} |  |
| llm/decision.py | `_MONTHS` | {"aout": 8, "août": 8, "apr": 4, "april": 4, "aug": 8, "august": 8, "avr": 4, "avril": 4, "dec": 12, "december": 12, "decembre": 12, "déc": 12, "décembre": 12, "feb": 2, "february": 2, "fev": 2, "fevrier": 2, "fév": 2, "févr": 2, "février": 2, "jan": 1, "january": 1, "janv": 1, "janvier": 1, "juil": 7, "juillet": 7, "juin": 6, "jul": 7, "july": 7, "jun": 6, "june": 6, "mai": 5, "mar": 3, "march": 3, "mars": 3, "may": 5, "nov": 11, "november": 11, "novembre": 11, "oct": 10, "october": 10, "octobre": 10, "sep": 9, "sept": 9, "september": 9, "septembre": 9} |  |
| llm/decision.py | `_OFFSETS` | [["après-demain", 2], ["apres-demain", 2], ["après demain", 2], ["day after tomorrow", 2], ["avant-hier", -2], ["avant hier", -2], ["demain", 1], ["tomorrow", 1], ["hier", -1], ["yesterday", -1], ["aujourd'hui", 0], ["aujourd’hui", 0], ["today", 0], ["ce soir", 0], ["ce matin", 0], ["tonight", 0], ["cet après-midi", 0], ["this afternoon", 0], ["this evening", 0]] |  |
| llm/decision.py | `_NUMBERS` | {"a": 1, "cinq": 5, "deux": 2, "dix": 10, "eight": 8, "fifteen": 15, "five": 5, "four": 4, "huit": 8, "neuf": 9, "nine": 9, "one": 1, "quatre": 4, "quinze": 15, "sept": 7, "seven": 7, "six": 6, "ten": 10, "three": 3, "trois": 3, "two": 2, "un": 1, "une": 1} |  |
| llm/decision.py | `_UNIT_DAYS` | {"day": 1, "jour": 1, "mois": 30, "month": 30, "semaine": 7, "week": 7} |  |
| llm/decision.py | `_UNIT` | (jours?\|days?\|semaines?\|weeks?\|mois\|months?) |  |
| llm/decision.py | `_LAST` | (?:dernier\|dernière\|passé\|passée\|last\|previous) |  |
| llm/decision.py | `_NEXT` | (?:prochain\|prochaine\|next\|coming) |  |
| llm/gateway.py | `ROUTER` | walter-router | Walter Router CLI on the PATH |
| llm/gateway.py | `UA` | Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36 |  |
| llm/gateway.py | `DEFAULT_TASK` | coding |  |
| llm/gateway.py | `CODEX_GRANT` | codex-subscription |  |
| llm/gateway.py | `KEY_TTL` | 600 |  |
| llm/gateway.py | `ROUTE_TTL` | 180 |  |
| llm/gateway.py | `KIE_GPT` | ["gpt-"] |  |
| llm/gateway.py | `PAID` | ["arnict", "kie", "nanogpt", "openrouter", "venice"] | providers billed per call (subscriptions are not) |
| llm/gateway.py | `RATE_LIMIT_WAITS` | [4, 12] |  |
| llm/gateway.py | `KEY_WAIT_S` | 60 |  |
| llm/gateway.py | `CANDIDATE_CONF` | {"antigravity": "antigravity_subscription", "claude-pro": "claude_subscription"} |  |
| llm/gateway.py | `EXACT` | exact: | a model named by the owner, validated by Walter Router (lot E5) |
| llm/gateway.py | `_DECISION_CHAIN` | __decision_chain__ |  |
| llm/gateway.py | `SIGNALS_TTL` | 60.0 |  |
| llm/gateway.py | `ANTHROPIC_CACHE_POINTS` | [{"location": "message", "role": "system"}, {"index": -1, "location": "message"}] |  |
| llm/gateway.py | `ANTHROPIC_MAX_MARKS` | 4 |  |
| llm/gateway.py | `DOT_OPS` | ["answer", "file", "info", "messages", "send"] |  |
| llm/gateway.py | `QUOTA_SWITCH` | 100.0 | same threshold as the Router's execution.routes (the provider's real limit), for the trace only |
| llm/realtime.py | `TASK` | speech_to_speech |  |
| llm/realtime.py | `STT_TASK` | stt_live |  |
| llm/realtime.py | `IN_RATE` | 16000 |  |
| llm/realtime.py | `OUT_RATE` | 24000 |  |
| llm/realtime.py | `RESUME_BUFFER_S` | 4.0 |  |
| llm/realtime.py | `SETUP_TIMEOUT_S` | 10.0 |  |
| llm/realtime.py | `MAX_TOOLS` | 16 |  |
| llm/realtime.py | `WEB_PROVIDER` | chatgpt-web |  |
| llm/resolver.py | `FLOOR` | 0.6 | below it an answer is « uncertain » (Walter Decision's calibration: choice confidence / noul distance) |
| llm/resolver.py | `HAS_MIN` | 0.5 | a several-options answer « has » an option at this probability (the consumers' NEED_MIN) |
| llm/structured.py | `OPENROUTER_DECISIONS` | https://openrouter.ai/api/alpha/decisions |  |
| llm/structured.py | `OPENROUTER_EXTRACTIONS` | https://openrouter.ai/api/alpha/extractions | values, estimates, passages (d1.2, 17/11) |
| llm/structured.py | `OPENROUTER_RERANK` | https://openrouter.ai/api/v1/rerank |  |
| llm/structured.py | `OPENROUTER_CREDITS` | https://openrouter.ai/api/v1/credits |  |
| llm/structured.py | `CF_RUN` | https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/cloudflare/{model} |  |
| llm/structured.py | `CF_PRICE` | {"clef": 0.24, "clef-flash": 0.09} | USD per M input tokens (Workers AI catalogue, 2026-10-03) |
| llm/structured.py | `NACE_SYSTEMONE` | https://console.nace.ai/v1/systemone |  |
| llm/structured.py | `NACE_PRICE` | {"drex-max-v1.1": 0.03} | USD per M input tokens, output not billed (Nace docs, launch price, 2026-11-13) |
| llm/structured.py | `LIQUID_SYSTEMONE` | https://api.liquid.ai/decisions/v1/systemone |  |
| llm/structured.py | `LIQUID_PRICE` | {"d1.2": 0.02, "d1.2-ultra": 0.042} | USD per M input tokens, output not billed (Liquid docs, 2026-11) |
| llm/structured.py | `MAX_SAMPLES` | 5 |  |
| llm/structured.py | `MAX_DOCUMENTS` | 1000 |  |
| llm/structured.py | `DEFAULT_TIMEOUT` | 30.0 |  |
| llm/structured.py | `STRAGGLER_S` | 0.4 | samples > 1: once a majority has answered, the late ones get this long (body `straggler_s`) |
| llm/structured.py | `PROVIDER_KEYS` | {"cloudflare": ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_AI_TOKEN"], "liquid": ["LIQUID_API_KEY"], "nace": ["NACE_API_KEY"], "openrouter": ["OPENROUTER_API_KEY"]} |  |
| llm/structured.py | `UNAVAILABLE_S` | 600.0 |  |
| llm/structured.py | `OCCASIONS` | ["turn", "incoming", "outgoing", "document", "result"] |  |
| llm/structured.py | `SAMPLING` | ["mean", "first"] |  |
| llm/structured.py | `ASIDE_ERROR_S` | 60.0 | a native route whose every call failed (5xx, timeout): asked again after this |
| llm/transcription.py | `OPENROUTER_TRANSCRIPTIONS` | https://openrouter.ai/api/v1/audio/transcriptions |  |
| llm/transcription.py | `RETRY_WAITS` | [1.5, 3.0, 4.0] |  |
| llm/transcription.py | `ACCEPTED_FORMATS` | ["flac", "mp3", "ogg", "wav"] |  |
| llm/transcription.py | `CONVERT_TIMEOUT_S` | 120 |  |
| plan/codex_account.py | `BASE` | https://chatgpt.com/backend-api |  |
| plan/codex_account.py | `GRANT` | codex-subscription |  |
| plan/codex_account.py | `CLIENT_VERSIONS` | ["99.0.0", "0.0.0"] |  |
| plan/codex_account.py | `WINDOW_BY_SECONDS` | {"18000": "session", "604800": "weekly"} |  |
| plan/codex_account.py | `WINDOW_BY_POSITION` | [["primary_window", "session"], ["secondary_window", "weekly"]] |  |
| plan/mail.py | `API` | https://gmail.googleapis.com/gmail/v1/users/me |  |
| plan/mail.py | `GRANT` | google-memory |  |
| plan/mail.py | `VENDORS` | {"anthropic.com": "Anthropic", "cursor.com": "Cursor", "elevenlabs.io": "ElevenLabs", "google.com": "Google", "kie.ai": "Kie", "midjourney.com": "Midjourney", "mistral.ai": "Mistral", "openai.com": "OpenAI", "openrouter.ai": "OpenRouter", "perplexity.ai": "Perplexity", "runwayml.com": "Runway", "suno.com": "Suno", "x.ai": "xAI"} |  |
| plan/mail.py | `WORDS` | (receipt OR invoice OR reçu OR facture OR subscription OR abonnement OR renewal OR renouvellement OR upgrade OR cancel OR annulation OR welcome OR bienvenue OR essai OR trial OR "your plan" OR "votre forfait") |  |
| plan/mail.py | `PRODUCT` | {"Anthropic": "Claude", "Google": "Google AI", "OpenAI": "ChatGPT", "xAI": "SuperGrok"} |  |
| plan/mail.py | `PAY_AS_YOU_GO` | ["Kie", "OpenRouter"] | credit top-ups, not plans |
| plan/mail.py | `GOOGLE_BILLING` | ["googleplay-noreply@google.com", "payments-noreply@google.com", "googleone-noreply@google.com"] |  |
| plan/measure.py | `DOMINANT` | 0.85 |  |
| plan/measure.py | `POLLUTED` | 0.5 |  |
| plan/measure.py | `DAYS` | 28 |  |
| plan/measure.py | `CONTROLLED_DAYS` | 60 |  |
| plan/modeldial.py | `URL` | https://modeldial.com/subscriptions |  |
| plan/modeldial.py | `SOURCE` | ModelDial — 订阅额度 (measured subscription quotas) |  |
| plan/modeldial.py | `TOKENS_UNIT` | 100000000.0 | 亿 |
| plan/news.py | `SENDERS` | {"Anthropic": ["anthropic.com"], "Google": ["googleone-noreply@google.com", "gemini-noreply@google.com"], "Mistral": ["mistral.ai"], "OpenAI": ["openai.com"], "Perplexity": ["perplexity.ai"], "xAI": ["x.ai"]} |  |
| plan/news.py | `NEWS_DAYS` | 21 |  |
| plan/promotions.py | `FILE` | promotions.json |  |
| plan/promotions.py | `STATE` | promotions-state.json | what was said and what was seen used (state/router/) |
| plan/promotions.py | `KINDS` | ["raised_limits", "reset"] |  |
| plan/promotions.py | `NEARLY_EMPTY` | 88.0 | weekly use from which a reset is worth pressing now |
| plan/promotions.py | `WORTH` | 10.0 | a reset clearing less than this is not worth a message |
| plan/promotions.py | `MAX_FACTOR` | 10.0 |  |
| plan/quota_watch.py | `SOURCE_SUBS` | {"claude_code": "anthropic-pro", "codex": "openai-plus"} |  |
| plan/quota_watch.py | `MIN_AGE_S` | {"anthropic-pro": 300, "google-ai-pro": 60, "openai-plus": 120} |  |
| plan/spend.py | `SUBSCRIPTION_PROVIDERS` | ["antigravity", "claude-pro", "codex"] |  |
| plan/spend.py | `EXCEPTIONAL_BUDGETS` | ["backfill", "history", "investigation"] |  |
| plan/spend.py | `KINDS` | ["subscription", "specialised", "fallback", "exceptional", "tests"] |  |
| plan/spend.py | `LABELS` | {"exceptional": "enquêtes et traitements historiques", "fallback": "secours payants", "specialised": "services spécialisés", "subscription": "abonnements (quota, pas d'argent)", "tests": "essais"} |  |
| plan/subscriptions.py | `KINDS` | ["input", "cache_read", "cache_write", "cache_write_1h", "output"] |  |
| plan/subscriptions.py | `MIN_POINTS` | 3 | meter points between two readings before we trust a capacity (Codex reports whole percents) |
| plan/subscriptions.py | `POOL_DAYS` | 28 |  |
| plan/watch.py | `METRICS` | ["usd_value_month", "tokens_month", "messages_5h", "messages_week", "price_usd_month", "limit_note"] |  |
| plan/watch.py | `PROMPT` | ## Mission : veille des abonnements<br><br>Ici, tu fais la veille des abonnements IA de {owner}. Ses plans actuels (JSON) :<br>{plans}<br><br>Faits déjà connus (ne les redonne pas sauf s'ils ont changé) :<br>{known}<br><br>Sources que {owner} a écartées (ne les cite jamais, ne t'en sers pas) : {excluded}<br><br>Cherche sur le web (au plus 10 recherches, pages officielles d'abord : aide, tarifs, notes de version de l'éditeur ;<br>puis analyses sérieuses et datées : SemiAnalysis / Tokenomics, autres mesures publiées de la valeur d'un plan au prix<br>de l'API ou du nombre de tokens / messages par fenêtre). Pour CHAQUE plan : prix actuel, limites publiées (fenêtre de<br>5 h, hebdomadaire, modèles inclus), valeur mensuelle au prix API par modèle si quelqu'un l'a mesurée.<br><br>Réponds UNIQUEMENT par un tableau JSON, sans texte autour. Chaque élément :<br>{{"sub_id": "<id du plan ou null>", "vendor": "...", "plan": "...", "model_id": "<id router du modèle ou null>",<br>  "metric": "usd_value_month \| tokens_month \| messages_5h \| messages_week \| price_usd_month \| limit_note",<br>  "value": <nombre ou null>, "unit": "...", "source_name": "...", "source_url": "https://...",<br>  "published": "AAAA-MM-JJ ou null", "quote": "<phrase exacte de la source, 300 caractères max>"}}<br>N'invente rien : un fait sans URL vérifiée n'est pas rendu. Tableau vide si rien de nouveau. | # Mission : veille des abonnements |
| plan/work.py | `UNSERVED` | ["http", "transport"] | no model answered: says nothing of the model that was asked |
| plan/work.py | `OVERLAP` | 500 | event ids read again: one written late may carry a lower id (counted once anyway) |
| research/agent/review.py | `MY_PROVIDERS` | ["openrouter", "kie", "codex", "arnict", "google-flow"] |  |
| research/agent/review.py | `INTERFACES` | ["chat", "image", "video", "audio", "music", "decisions", "rerank", "transcription", "embedding"] |  |
| research/agent/review.py | `BOARD_TOP` | 5 | the leaders of each poste's reference board |
| research/agent/review.py | `AA_TOP` | 15 | the leaders of AA Intelligence (the general text index) |
| research/benchmarks/aa.py | `AA_MODEL_URL` | https://artificialanalysis.ai/models/{} |  |
| research/benchmarks/aa.py | `ANCHORS` | ["gpt-6-luna", "gpt-5-6-luna", "claude-opus-5-5", "deepseek-v4-pro"] |  |
| research/benchmarks/aa.py | `AA_LEADERBOARD_URL` | https://artificialanalysis.ai/leaderboards/models |  |
| research/benchmarks/aa.py | `AA_API_URL` | https://artificialanalysis.ai/api/v2/language/models/free |  |
| research/benchmarks/aa.py | `MAX_API_PAGES` | 20 |  |
| research/benchmarks/aa.py | `AA_METHODOLOGY_URL` | https://artificialanalysis.ai/methodology/intelligence-benchmarking |  |
| research/benchmarks/aa.py | `MIN_PRICED` | 40 |  |
| research/benchmarks/aa.py | `MAX_DISAGREEMENT` | 0.25 |  |
| research/benchmarks/aa.py | `SCORE_TOLERANCE` | 0.05 |  |
| research/benchmarks/aa.py | `API_RESOLUTIONS` | [0.01, 0.1, 1.0] |  |
| research/benchmarks/aa.py | `AA_INDEXES_URL` | https://artificialanalysis.ai/indexes |  |
| research/benchmarks/aa_data.py | `AA_ORIGIN` | https://artificialanalysis.ai |  |
| research/benchmarks/aa_data.py | `MIN_CATALOGUE` | 300 |  |
| research/benchmarks/aa_decision.py | `AA_DECISION_URL` | https://artificialanalysis.ai/evaluations/artificial-analysis-decision-index |  |
| research/benchmarks/aa_evaluations.py | `EVAL_URL` | https://artificialanalysis.ai/evaluations/{} |  |
| research/benchmarks/aa_evaluations.py | `INDEX_URL` | https://artificialanalysis.ai/indexes/{} |  |
| research/benchmarks/aa_evaluations.py | `INDEXES` | {"idx_economics": "economics", "idx_engineering": "engineering", "idx_finance": "finance-and-accounting", "idx_legal": "legal", "idx_medical": "healthcare-and-medical", "idx_strategy_ops": "strategy-and-ops"} |  |
| research/benchmarks/aa_evaluations.py | `PAGE_ONLY` | ["healthbench", "healthbench_pro", "cyber"] |  |
| research/benchmarks/aa_evaluations.py | `PAGE_SCORE` | ["cyber"] |  |
| research/benchmarks/aa_stt.py | `AA_STT_URL` | https://artificialanalysis.ai/speech-to-text |  |
| research/benchmarks/aa_stt.py | `AA_STT_TABLES` | ["STT AA-WER vs Price", "STT AA-WER vs Speed Factor", "STT Speed Factor vs Price"] |  |
| research/benchmarks/agentset.py | `AGENTSET_URLS` | {"embeddings": "https://agentset.ai/embeddings", "rerank": "https://agentset.ai/rerankers"} |  |
| research/benchmarks/arena.py | `ARENA_URL` | https://arena.ai/leaderboard/ |  |
| research/benchmarks/arena.py | `ARENA_BOARDS` | {"agent": "agent", "chat/document": "document", "chat/search": "search", "chat/text": "text", "chat/text/coding": "text_coding", "chat/text/creative-writing": "text_creative", "chat/vision": "vision", "code/image-to-webdev": "image_to_webdev", "code/webdev": "webdev", "image/image-edit/single-image": "image_edit", "image/text-to-image": "text_to_image", "text/french": "text_french", "video/image-to-video": "image_to_video", "video/text-to-video": "text_to_video", "video/video-edit": "video_edit"} |  |
| research/benchmarks/arena.py | `BOARD_NAMES` | {"document": "document-overall-raw", "image_edit": "image_edit-overall-raw", "image_to_video": "image_to_video-overall-raw", "image_to_webdev": "image_to_webdev-overall-raw", "search": "search-overall-raw", "text": "text-overall-style_control", "text_coding": "text-coding-style_control", "text_creative": "text-creative_writing-style_control", "text_french": "text-french-style_control", "text_to_image": "text_to_image-overall-raw", "text_to_video": "text_to_video-overall-raw", "video_edit": "video_to_video-overall-raw", "vision": "vision-overall-style_control", "webdev": "webdev-overall-raw"} |  |
| research/benchmarks/arena.py | `BROWSER_TIMEOUT` | 90 | one public page, including navigation and bounded CLI reads |
| research/benchmarks/arena.py | `BROWSER_BUDGET` | 600 | shared across the collection; no per-board timeout multiplication without a ceiling |
| research/benchmarks/arena.py | `FALLBACK_ENGINE` | chromium | Freebox exit, always open (Camoufox goes out through the owner's Mac and closes, |
| research/benchmarks/arena.py | `CHALLENGE_WAIT` | 30 | seconds for Cloudflare's « Un instant… » page to give way to the leaderboard |
| research/benchmarks/arena.py | `_CHALLENGE` | /^(un instant\|just a moment\|attention required)/i.test(document.title) |  |
| research/benchmarks/bridgebench.py | `BRIDGEBENCH_URL` | https://www.bridgebench.ai/leaderboard |  |
| research/benchmarks/design_arena.py | `DA_BASE` | https://www.designarena.ai |  |
| research/benchmarks/design_arena.py | `CATEGORIES` | ["allcategories", "website", "uicomponent", "gamedev", "dataviz", "3d", "svg", "graphicdesign", "logo"] |  |
| research/benchmarks/design_arena.py | `AGENT_CATEGORIES` | ["fullstack", "agon_webapps", "mobileapps", "nativeapps", "agentic_3d", "agon_dataviz", "agon_html"] |  |
| research/benchmarks/design_arena.py | `PAUSE_S` | 0.5 | crowdsourced API: one call at a time |
| research/benchmarks/mteb.py | `MTEB_API` | https://api.github.com/repos/embeddings-benchmark/results/contents/results |  |
| research/benchmarks/mteb.py | `MTEB_RAW` | https://raw.githubusercontent.com/embeddings-benchmark/results/main/results |  |
| research/benchmarks/mteb.py | `MTEB_FR` | {"retrieval_fr": ["MIRACLRetrievalHardNegatives", "fr"]} |  |
| research/benchmarks/mteb.py | `OPENROUTER_EMBEDDINGS_URL` | https://openrouter.ai/api/v1/models?output_modalities=embeddings |  |
| research/categories/__init__.py | `NAMES` | ["text", "image", "video", "audio", "memory", "decision", "prices", "hosts", "plans"] |  |
| research/categories/audio.py | `LABEL` | ["Audio et musique", "Audio and music"] |  |
| research/categories/audio.py | `ICON` | 🎧 |  |
| research/categories/audio.py | `SOURCES` | {"aa_stt": null, "mm": ["music", "speech_to_speech", "tts"]} |  |
| research/categories/decision.py | `LABEL` | ["Décision", "Decision"] |  |
| research/categories/decision.py | `ICON` | 🧭 |  |
| research/categories/decision.py | `SOURCES` | {"aa_decision": null} |  |
| research/categories/hosts.py | `LABEL` | ["Hébergeurs", "Hosts"] |  |
| research/categories/hosts.py | `ICON` | 🏷️ |  |
| research/categories/hosts.py | `SOURCES` | {"or_endpoints": null} |  |
| research/categories/image.py | `LABEL` | ["Image", "Image"] |  |
| research/categories/image.py | `ICON` | 🖼️ |  |
| research/categories/image.py | `SOURCES` | {"arena": ["image_edit", "text_to_image"], "da": ["graphicdesign", "logo"], "mm": ["image"]} |  |
| research/categories/memory.py | `LABEL` | ["Mémoire et recherche", "Memory and search"] |  |
| research/categories/memory.py | `ICON` | 🔎 |  |
| research/categories/memory.py | `SOURCES` | {"agentset": null, "mteb": null} |  |
| research/categories/plans.py | `LABEL` | ["Abonnements", "Subscriptions"] |  |
| research/categories/plans.py | `ICON` | 💳 |  |
| research/categories/plans.py | `SOURCES` | {} |  |
| research/categories/plans.py | `EXTRA` | subscriptions | not a snapshot source: the plan module (walter_router.plan) runs: meters, mails, web, news, cost price |
| research/categories/prices.py | `LABEL` | ["Prix des fournisseurs", "Provider prices"] |  |
| research/categories/prices.py | `ICON` | 💲 |  |
| research/categories/prices.py | `SOURCES` | {"codex": null, "declared": null, "hermes_providers": null, "kie": null, "openrouter": null} |  |
| research/categories/text.py | `LABEL` | ["Texte et spécialités", "Text and specialised domains"] |  |
| research/categories/text.py | `ICON` | 📝 |  |
| research/categories/text.py | `SOURCES` | {"aa": null, "aa_eval": null, "arena": ["agent", "document", "image_to_webdev", "search", "text", "text_coding", "text_creative", "text_french", "vision", "webdev"], "bridgebench": null, "da": ["3d", "agents", "allcategories", "dataviz", "gamedev", "svg", "uicomponent", "website"]} |  |
| research/categories/video.py | `LABEL` | ["Vidéo", "Video"] |  |
| research/categories/video.py | `ICON` | 🎬 |  |
| research/categories/video.py | `SOURCES` | {"arena": ["image_to_video", "text_to_video", "video_edit"], "mm": ["video"]} |  |
| research/prices/kie.py | `KIE_URL` | https://api.kie.ai/client/v1/model-pricing/page |  |
| research/prices/openrouter.py | `MEDIA_INTERFACES` | ["image", "video", "audio", "music"] |  |
| research/prices/openrouter.py | `_OR_OUTPUTS` | {"audio": "audio", "embeddings": "embedding", "image": "image", "rerank": "rerank", "speech": "audio", "transcription": "transcription", "video": "video"} |  |
| research/prices/openrouter.py | `OPENROUTER_URL` | https://openrouter.ai/api/v1/models?output_modalities=all |  |
| research/prices/openrouter_endpoints.py | `ENDPOINTS_URL` | https://openrouter.ai/api/v1/models/{}/endpoints |  |
| research/prices/openrouter_endpoints.py | `PAUSE_S` | 0.15 |  |
| research/sources.py | `PARTIAL` | {"arena": "boards", "da": "categories", "mm": "modules"} |  |
| serve/agent_view.py | `KEEP` | ["task", "mode", "role", "role_label", "matched_signals", "model_id", "variant", "display_name", "provider", "level", "objective", "quality", "quality_unit", "real_cost", "cost_unit", "why", "warning", "require", "score_from_base", "unrestricted_signals", "role_source"] |  |
| serve/allocation.py | `CACHE_AFFINITY_TTL_S` | 900.0 | upper bound for eviction when custom TTLs are used |
| serve/allocation.py | `CACHE_AFFINITY_MAX_ENTRIES` | 2048 |  |
| serve/allocation.py | `CACHE_STICKY_MULTIPLIER` | 1.65 | default warm-cache advantage when token count is unknown |
| serve/allocation.py | `BURST_COOLDOWN_S` | 180.0 | 3 minutes detour after a 429 burst refusal |
| serve/allocation.py | `EXHAUSTED_COOLDOWN_S` | 600.0 | 10 minutes detour after a 503 QUOTA_EXHAUSTED refusal |
| serve/allocation.py | `DEFAULT_RETRY_S` | 900.0 | fallback Retry-After when no reset timestamp is available |
| serve/brief.py | `MAX_CHARS` | 4000 |  |
| serve/brief.py | `ANALYSIS` | ["vision", "document", "long_context"] | chat tasks that read what they are given |
| serve/brief.py | `GENERATION` | [["Images", ["image"]], ["Video", ["video"]], ["Audio", ["audio", "music"]]] |  |
| serve/cards.py | `SAFE` | {"at": null, "cache": {"min_tokens": 1024, "mode": "none", "read_factor": 1.0, "shared_prefix": "none", "ttl_s": 0, "write_factor": 1.0}, "context": {"effective": 64000, "hard": 100000}, "source": "model_cards.json unreadable", "status": "assumed"} |  |
| serve/choose.py | `LEVELS` | ["L1", "L2", "L3"] |  |
| serve/choose.py | `POLICY` | coalesce(pr.content_policy, c.content_policy) |  |
| serve/choose.py | `INPUTS` | {"video_input": ["video"], "vision": ["image"]} | requirement -> inputs every route of the choice must read |
| serve/engine.py | `ENGINE_TASKS` | ["coding", "general", "document", "summarization"] | engine models = walter-llm postes |
| serve/engine.py | `TASK_OF` | {"code": "coding", "front": "coding"} | router task → engine poste when names differ |
| serve/execution.py | `HERMES_PROVIDERS` | {"arnict": "arnict", "codex": "openai-codex", "kie": "kie", "openrouter": "openrouter"} |  |
| serve/execution.py | `NATIVE_ONLY` | ["antigravity", "nanogpt", "venice"] | providers walter-llm runs itself, with no Hermes provider |
| serve/execution.py | `KIE_CODEX_MODELS` | ["gpt-5-4", "gpt-5-5", "gpt-5-6-luna", "gpt-5-6-sol", "gpt-5-6-terra", "gpt-6-1-sol", "gpt-6-1-terra", "gpt-6-2-astra", "gpt-6-2-sol", "gpt-6-astra", "gpt-6-sol"] |  |
| serve/execution.py | `KIE_CODEX_STATE` | kie-codex-models.json |  |
| serve/execution.py | `KIE_GEMINI_MODELS` | ["gemini-4-carbon", "gemini-4-hydrogen", "gemini-4-neon"] |  |
| serve/execution.py | `MIN_CREDIT_USD` | 0.0 | owner, 2026-11-21: OpenRouter is used to its last cent; the guardian warns at CREDIT_STEPS_USD |
| serve/execution.py | `SLOW_MS` | 30000 | a free check slower than this = degraded (Kie Claude took 64 s for 5 tokens on 2026-10-02) |
| serve/execution.py | `REASONING` | {"high": "high", "low": "low", "max": "max", "medium": "medium", "minimal": "minimal", "non-reasoning": "none", "xhigh": "xhigh"} |  |
| serve/execution.py | `UA` | Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36 |  |
| serve/execution.py | `PROVIDER_RANK` | {"arnict": 1, "kie": 1, "kie-codex": 1, "kie-gemini": 1, "openrouter": 3} |  |
| serve/execution.py | `KIE_MAX_PREMIUM` | 1.25 |  |
| serve/execution.py | `UNRELIABLE_MIN_RUNS` | 3 |  |
| serve/execution.py | `UNRELIABLE_FAIL_RATE` | 0.5 |  |
| serve/execution.py | `RELIABILITY_DAYS` | 14 |  |
| serve/execution.py | `QUOTA_SWITCH` | 100.0 | weekly meter %: a subscription route goes after the paid ones only at its provider's real limit |
| serve/execution.py | `ACCOUNT_SWITCH_GAIN` | 1.25 |  |
| serve/execution.py | `_TIMEOUT` | 90 |  |
| serve/intent.py | `URL` | https://openrouter.ai/api/alpha/decisions |  |
| serve/intent.py | `MODEL` | ~typesafe/jev-latest |  |
| serve/intent.py | `TYPED_COMPLEMENTS` | ["liquid/d1.2-ultra", "liquid/d1.2"] |  |
| serve/intent.py | `NATIVE_TYPED` | ["liquidai/d1.2-ultra", "liquidai/d1.2"] |  |
| serve/intent.py | `FREE_FALLBACKS` | ["cloudflare/clef"] | free, off OpenRouter: survives an exhausted OpenRouter credit |
| serve/intent.py | `ACCEPTED_PREFIXES` | ["typesafe/jev-", "inception/mercury-decide", "cloudflare/clef", "nace/", "liquidai/"] |  |
| serve/intent.py | `NACE_SYSTEMONE` | https://console.nace.ai/v1/systemone | Nace's own Decisions API (Drex Max), key NACE_API_KEY |
| serve/intent.py | `LIQUID_SYSTEMONE` | https://api.liquid.ai/decisions/v1/systemone | Liquid's own (d1.2 family), key LIQUID_API_KEY |
| serve/intent.py | `CF_RUN` | https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/{model} |  |
| serve/intent.py | `MIN_CONFIDENCE` | 0.35 | eval 2026-10-02: a correct task came back at 0.48 |
| serve/intent.py | `LEVELS` | {"L1": "Everyday: short answer, simple summary, quick fact, small rewrite", "L2": "Harder: multi-step analysis, comparison, careful writing, planning", "L3": "Hardest or high stakes: deep research synthesis, complex reasoning, important decision"} |  |
| serve/intent.py | `UNRESTRICTED` | {"no": "Standard content any mainstream model accepts", "yes": "Needs an uncensored model: explicit adult content or content mainstream models refuse"} |  |
| serve/intent.py | `VIDEO_TASKS` | ["text_to_video", "image_to_video"] |  |
| serve/media_exec.py | `KIE` | https://api.kie.ai |  |
| serve/media_exec.py | `OPENROUTER` | https://openrouter.ai/api/v1 |  |
| serve/media_exec.py | `KIE_USD_PER_CREDIT` | 0.005 | 6 credits = 0.03 $ (Sunburst 1K, 2026-10-02) |
| serve/media_exec.py | `TIMEOUTS` | {"audio": 300, "image": 360, "music": 600, "video": 1200} |  |
| serve/media_exec.py | `OPENROUTER_MODES` | {"image": ["t2i"], "video": ["t2v", "i2v", "r2v"]} | what run_openrouter sends (no input image) |
| serve/media_exec.py | `FALLBACK_COST_X` | 2.0 |  |
| serve/media_exec.py | `CODEX_RESPONSES` | https://chatgpt.com/backend-api/codex/responses |  |
| serve/media_exec.py | `CODEX_IMAGE_MODEL` | codex-image | what the executions journal records as model: the backend names none |
| serve/named.py | `PROVIDERS` | {"arnict": "arnict", "chatgpt": "codex", "codex": "codex", "flow": "google-flow", "google-flow": "google-flow", "kie": "kie", "kie-codex": "kie", "kie-gemini": "kie", "kie.ai": "kie", "nano-gpt": "nanogpt", "nanogpt": "nanogpt", "openai-codex": "codex", "openrouter": "openrouter", "venice": "venice"} |  |
| serve/named.py | `DEFAULT_TASK` | {"audio": "tts", "chat": "general", "image": "text_to_image", "music": "music", "video": "text_to_video"} |  |
| serve/oneshot.py | `TOKEN_FILE` | @instance/bootstrap/llm/walter-router.env |  |
| serve/oneshot.py | `ECONOMIC` | general/L1 |  |
| serve/oneshot.py | `STT_PROMPT` | Transcris exactement cette note vocale, dans sa langue, sans rien ajouter ni résumer. S'il n'y a aucune parole, réponds seulement [silence]. |  |
| serve/oneshot.py | `AUDIO_FORMATS` | {".aac": "aac", ".flac": "flac", ".m4a": "m4a", ".mp3": "mp3", ".mp4": "mp4", ".oga": "ogg", ".ogg": "ogg", ".opus": "ogg", ".wav": "wav", ".webm": "webm"} |  |
| serve/run.py | `ALLOWED_TOOLSETS` | ["web", "walter-web", "file", "terminal", "vision", "skills", "code_execution", "memory"] |  |
| serve/run.py | `DEFAULT_TOOLSETS` | ["walter-web", "skills", "memory"] |  |
| serve/run.py | `TOOL_FAMILY_TOOLSETS` | {"research": ["walter-web", "skills"], "weather": ["walter-web"]} | mode "tool" tasks |
| serve/run.py | `MEDIA` | ["image", "video", "music", "audio"] |  |
| serve/web.py | `DEFAULT_CONVERSATION` | walter-router |  |
| serve/web.py | `MAX_FILES` | 10 |  |
| serve/web.py | `KEYS` | ["service", "message", "model", "files", "conversation", "request_id", "timeout_s"] |  |

## Variables d’environnement lues ou initialisées

| Variable | Source | Accès | Défaut (expression de code) | Effet |
|---|---|---|---|---|
| `PYTEST_CURRENT_TEST` | guardian/advice.py | get | aucun | Posée par pytest : le conseiller ne se lance jamais depuis un test. |
| `WALTER_ROUTER_ADVISOR` | guardian/advice.py | get | aucun | « off » : le cycle et les clics ne lancent pas le conseiller du Router. |
| `WALTER_ENGINE_API_URL` | guardian/agent.py | get | 'http://127.0.0.1:8895' | Engine API où le conseiller du Router délègue son analyse (défaut 127.0.0.1:8895). |
| `CHATGPT_TOKEN_DIR` | llm/gateway.py | setdefault | str(CHATGPT_DIR) | Réglage du transport de l'abonnement ; l'authentification reste fournie par son grant. |
| `CHATGPT_DEFAULT_INSTRUCTIONS` | llm/gateway.py | setdefault | "You are a precise assistant for W.Alter's background jobs. Follow the system and user instructions exactly; answer in the language of the request." | Instructions de base du transport d'abonnement, indépendantes du goal de la sous-tâche. |
| `WALTER_MEMORY_GATEWAY_URL` | llm/gateway.py | get | 'http://127.0.0.1:8890' | URL loopback de la passerelle Walter Memory utilisée par walter-llm pour résoudre les runs actifs sans subprocess. |
| `WALTER_RUN_CHANNEL` | llm/gateway.py | get | aucun | test = run d'essai (posé par walter-scenario / walter-lab) : dépense payante plafonnée par walter-llm (test_budget), au-delà validation du propriétaire. |
| `WALTER_MEMORY_GATEWAY_TOKEN` | llm/gateway.py | get | aucun | Jeton Bearer local d'accès à la passerelle Walter Memory ; valeur privée hors documentation. |
| `WALTER_LLM_PORT` | llm/gateway.py | get | '8894' | Port HTTP loopback de la passerelle (défaut logiciel 8894). |
| `XDG_CACHE_HOME` | plan/measure.py | get | aucun | Dossier des caches locaux (défaut ~/.cache) ; le Router y garde une heure la mesure du quota par modèle. |
| `CLAUDE_PROJECTS` | plan/subscriptions.py | get | aucun | Source locale de métriques des sessions Claude pour estimer un abonnement. |
| `CODEX_SESSIONS` | plan/subscriptions.py | get | aucun | Source locale de métriques des sessions Codex pour estimer un abonnement. |
| `WALTER_FLARESOLVERR` | research/web.py | get | 'http://127.0.0.1:8191/v1' | Adresse du service de lecture des sources qui le nécessitent. |
| `WALTER_RUN_ID` | serve/engine.py | get | aucun | Run Walter (runs.runs) servi par l'exécution ; posé par l'adaptateur du harness, inscrit dans models.exec_log. |
| `WALTER_RUN_ID` | serve/engine.py | get | aucun | Run Walter (runs.runs) servi par l'exécution ; posé par l'adaptateur du harness, inscrit dans models.exec_log. |
| `WALTER_SESSION_ID` | serve/engine.py | get | aucun | Session walter_logs de l'appelant ; parent de la session du sous-agent walter_run. |
| `WALTER_DELEGATION_DEPTH` | serve/engine.py | get | aucun | Profondeur de délégation de l'appelant (0 = le propriétaire) transmise au moteur par une délégation Engine API ; posée par le moteur pour ses sous-tâches. |
| `WALTER_RUN_ID` | serve/execution.py | get | aucun | Run Walter (runs.runs) servi par l'exécution ; posé par l'adaptateur du harness, inscrit dans models.exec_log. |
| `WALTER_TASK_ID` | serve/execution.py | get | aucun | Tâche de sous-agent (runs.tasks) servie par l'exécution walter_run ; inscrite dans models.exec_log. |
| `CLOUDFLARE_ACCOUNT_ID` | serve/intent.py | secret_value | aucun | Identifiant du compte pour la voie de décision configurée ; valeur privée hors documentation. |
| `CLOUDFLARE_AI_TOKEN` | serve/intent.py | secret_value | aucun | Nom d'un accès secret pour la voie de décision ; ne pas afficher sa valeur. |
| `OPENROUTER_API_KEY` | serve/intent.py | secret_value | aucun | Nom d'accès fournisseur ; la passerelle utilise Walter Secrets. |
| `CLOUDFLARE_API_KEY` | serve/intent.py | secret_value | aucun | Nom d'un accès secret utilisé par un adaptateur ; ne pas afficher sa valeur. |
| `CLOUDFLARE_EMAIL` | serve/intent.py | secret_value | aucun | Identité de compte pour l'adaptateur Cloudflare ; donnée d'instance. |
| `CLOUDFLARE_EMAIL` | serve/intent.py | secret_value | aucun | Identité de compte pour l'adaptateur Cloudflare ; donnée d'instance. |
| `CLOUDFLARE_API_KEY` | serve/intent.py | secret_value | aucun | Nom d'un accès secret utilisé par un adaptateur ; ne pas afficher sa valeur. |
| `KIE_API_KEY` | serve/media_exec.py | secret_value | aucun | Nom d'accès fournisseur ; la passerelle utilise Walter Secrets, pas une clé transmise au modèle. |
| `WALTER_RUN_CHANNEL` | serve/media_exec.py | get | aucun | test = run d'essai (posé par walter-scenario / walter-lab) : dépense payante plafonnée par walter-llm (test_budget), au-delà validation du propriétaire. |
| `OPENROUTER_API_KEY` | serve/media_exec.py | secret_value | aucun | Nom d'accès fournisseur ; la passerelle utilise Walter Secrets. |
| `OPENROUTER_API_KEY` | serve/media_exec.py | secret_value | aucun | Nom d'accès fournisseur ; la passerelle utilise Walter Secrets. |
| `WALTER_LLM_URL` | serve/oneshot.py | get | 'http://127.0.0.1:8894' | URL loopback de la passerelle walter-llm pour les commandes Telegram des services web conversationnels (défaut http://127.0.0.1:8894). |
| `WALTER_LLM_TOKEN` | serve/oneshot.py | get | aucun | Jeton local d'agent pour la passerelle walter-llm, propre à chaque runtime (@instance/bootstrap/llm/<agent>.env 0600 ; jamais affiché). |
| `WALTER_RUN_ID` | serve/oneshot.py | get | aucun | Run Walter (runs.runs) servi par l'exécution ; posé par l'adaptateur du harness, inscrit dans models.exec_log. |
| `WALTER_ROUTER_DATABASE_URL` | store/db.py | get | aucun | DSN PostgreSQL ; secret via .pgpass, jamais dans une URL publiée. |
| `WALTER_DATABASE_URL_FILE` | store/db.py | get | '/etc/walter/database.url' | Fichier de l'hôte qui déclare l'adresse PostgreSQL de Walter (défaut /etc/walter/database.url, sans mot de passe) ; lu quand WALTER_ROUTER_DATABASE_URL est absent. |

## Clés des fichiers de configuration livrés

Ces valeurs sont les défauts logiciels, jamais un export des réglages privés de l’instance. Les tableaux sont parcourus avec `[]` ; des clés répétées représentent plusieurs entrées.

| Fichier | Clé | Type | Défaut livré |
|---|---|---|---|
| config/aliases_auto.json | `_doc` | str | Name links added by the 48 h analysis agent (or the owner) through `walter-router alias-add`, each with its evidence. Merged into aliases.json "*" at load. Remove with `walter-router alias-remove <key>`. |
| config/aliases_auto.json | `aliases.gemini-3-1-flash-image.added_at` | str | 2026-10-12T03:40:00+00:00 |
| config/aliases_auto.json | `aliases.gemini-3-1-flash-image.model_id` | str | gemini-3-1-flash-image-gen |
| config/aliases_auto.json | `aliases.gemini-3-1-flash-image.origin` | str | agent |
| config/aliases_auto.json | `aliases.gemini-3-1-flash-image.reason` | str | Google's Gemini API documents gemini-3.1-flash-image as Gemini 3.1 Flash Image; Google's official Gemini notebook describes the same model as image generation/editing. The -gen suffix is descriptive, not a distinct version. https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-image ; https://github.com/GoogleCloudPlatform/generative-ai/blob/main/gemini/getting-started/intro_gemini_3_1_flash_image_gen.ipynb |
| config/aliases_auto.json | `aliases.gpt-3-5-turbo.added_at` | str | 2026-10-04T03:38:46+00:00 |
| config/aliases_auto.json | `aliases.gpt-3-5-turbo.model_id` | str | gpt-35-turbo |
| config/aliases_auto.json | `aliases.gpt-3-5-turbo.origin` | str | agent |
| config/aliases_auto.json | `aliases.gpt-3-5-turbo.reason` | str | Microsoft Azure désigne gpt-35-turbo comme le modèle GPT-3.5 Turbo ; identifiant Azure raccourci du même modèle. https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure |
| config/aliases_auto.json | `aliases.kling-v3-0-pro.added_at` | str | 2026-10-06T03:39:52+00:00 |
| config/aliases_auto.json | `aliases.kling-v3-0-pro.model_id` | str | kling-v3-pro |
| config/aliases_auto.json | `aliases.kling-v3-0-pro.origin` | str | agent |
| config/aliases_auto.json | `aliases.kling-v3-0-pro.reason` | str | Les pages provider décrivent Kling V3.0 Pro et Kling v3 Pro comme le même niveau Pro de la génération V3 ; différence de notation 3.0/V3 uniquement. https://runware.ai/docs/models/klingai-video-3-0-pro.md ; https://www.atlascloud.ai/models/kwaivgi/kling-v3.0-pro/image-to-video |
| config/aliases_auto.json | `aliases.mistral-small-3-1-24b-instruct.added_at` | str | 2026-10-08T03:40:25+00:00 |
| config/aliases_auto.json | `aliases.mistral-small-3-1-24b-instruct.model_id` | str | mistral-small-3-1-24b-instruct-2503 |
| config/aliases_auto.json | `aliases.mistral-small-3-1-24b-instruct.origin` | str | agent |
| config/aliases_auto.json | `aliases.mistral-small-3-1-24b-instruct.reason` | str | La fiche officielle identifie Mistral Small 3.1 v25.03, sorti en mars 2025, et ses variantes base/instruct ; le suffixe 2503 date ce même modèle instruct. https://docs.mistral.ai/models/model-cards/mistral-small-3-1-25-03 |
| config/aliases_auto.json | `aliases.mixtral-8x22b-instruct.added_at` | str | 2026-10-08T03:40:24+00:00 |
| config/aliases_auto.json | `aliases.mixtral-8x22b-instruct.model_id` | str | mistral-8x22b-instruct |
| config/aliases_auto.json | `aliases.mixtral-8x22b-instruct.origin` | str | agent |
| config/aliases_auto.json | `aliases.mixtral-8x22b-instruct.reason` | str | La documentation officielle Mistral identifie le modèle comme Mixtral 8x22B Instruct ; l’ID non classé omet le préfixe Mixtral, il ne s’agit pas d’un autre modèle Mistral 8x22B. https://legal.mistral.ai/ai-governance/models/mixtral-8-22b |
| config/aliases_auto.json | `aliases.qwen-3-8b.added_at` | str | 2026-10-08T03:40:24+00:00 |
| config/aliases_auto.json | `aliases.qwen-3-8b.model_id` | str | qwen-3-8 |
| config/aliases_auto.json | `aliases.qwen-3-8b.origin` | str | agent |
| config/aliases_auto.json | `aliases.qwen-3-8b.reason` | str | La carte officielle Qwen identifie Qwen3-8B (8,2B paramètres) ; l’ID qwen-3-8 omet seulement le suffixe B de la même taille. https://huggingface.co/Qwen/Qwen3-8B |
| config/aliases_auto.json | `aliases.recraft-v4-1.added_at` | str | 2026-10-16T03:46:56+00:00 |
| config/aliases_auto.json | `aliases.recraft-v4-1.model_id` | str | recraftv-4-1 |
| config/aliases_auto.json | `aliases.recraft-v4-1.origin` | str | agent |
| config/aliases_auto.json | `aliases.recraft-v4-1.reason` | str | La documentation officielle de Recraft identifie la famille comme Recraft V4.1 et l’ID API canonique recraftv4_1 ; les deux formes diffèrent seulement par le découpage typographique de recraftv, sans variation de version ni de suffixe de variante. https://www.recraft.ai/docs/api-reference/models/recraft-v4-1 |
| config/aliases_auto.json | `aliases.recraft-v4-1-pro-vector.added_at` | str | 2026-10-04T03:38:52+00:00 |
| config/aliases_auto.json | `aliases.recraft-v4-1-pro-vector.model_id` | str | recraftv-4-1-pro-vector |
| config/aliases_auto.json | `aliases.recraft-v4-1-pro-vector.origin` | str | agent |
| config/aliases_auto.json | `aliases.recraft-v4-1-pro-vector.reason` | str | Les docs officielles Recraft listent un unique modèle Recraft V4.1 Pro Vector ; recraftv est une variante d’écriture compacte, pas une variante de modèle. https://www.recraft.ai/docs/api-reference/getting-started |
| config/aliases_auto.json | `aliases.recraft-v4-pro-vector.added_at` | str | 2026-10-04T03:38:56+00:00 |
| config/aliases_auto.json | `aliases.recraft-v4-pro-vector.model_id` | str | recraftv-4-pro-vector |
| config/aliases_auto.json | `aliases.recraft-v4-pro-vector.origin` | str | agent |
| config/aliases_auto.json | `aliases.recraft-v4-pro-vector.reason` | str | Les docs officielles Recraft listent un unique modèle Recraft V4 Pro Vector ; recraftv est une variante d’écriture compacte, pas une variante de modèle. https://www.recraft.ai/docs/api-reference/getting-started |
| config/aliases_auto.json | `aliases.recraft-v4-vector.added_at` | str | 2026-10-04T03:38:59+00:00 |
| config/aliases_auto.json | `aliases.recraft-v4-vector.model_id` | str | recraftv-4-vector |
| config/aliases_auto.json | `aliases.recraft-v4-vector.origin` | str | agent |
| config/aliases_auto.json | `aliases.recraft-v4-vector.reason` | str | Les docs officielles Recraft listent un unique modèle Recraft V4 Vector ; recraftv est une variante d’écriture compacte, pas une variante de modèle. https://www.recraft.ai/docs/api-reference/getting-started |
| config/aliases_auto.json | `aliases.riverflow-v2-5-pro.added_at` | str | 2026-10-04T03:38:40+00:00 |
| config/aliases_auto.json | `aliases.riverflow-v2-5-pro.model_id` | str | riverflow-2-5-pro |
| config/aliases_auto.json | `aliases.riverflow-v2-5-pro.origin` | str | agent |
| config/aliases_auto.json | `aliases.riverflow-v2-5-pro.reason` | str | Riverflow 2.5 Pro (Sourceful) : le modèle sourceful/riverflow-v2.5-pro est désigné Riverflow 2.5 Pro ; même modèle, seule l’écriture v2.5 varie. https://replicate.com/sourceful/riverflow-v2.5-pro |
| config/aliases_auto.json | `aliases.seedance-1-5-pro.added_at` | str | 2026-10-16T03:46:51+00:00 |
| config/aliases_auto.json | `aliases.seedance-1-5-pro.model_id` | str | seedance-v1-5-pro |
| config/aliases_auto.json | `aliases.seedance-1-5-pro.origin` | str | agent |
| config/aliases_auto.json | `aliases.seedance-1-5-pro.reason` | str | ByteDance présente sous un nom canonique unique « Seedance 1.5 pro » le modèle audio-vidéo concerné ; les identifiants seedance-1-5-pro et seedance-v1-5-pro ne diffèrent que par la notation de la version V1.5. https://seed.bytedance.com/en/seedance1%5F5%5Fpro |
| config/aliases_auto.json | `aliases.seedream-v4.added_at` | str | 2026-10-10T03:40:19+00:00 |
| config/aliases_auto.json | `aliases.seedream-v4.model_id` | str | seedream-4 |
| config/aliases_auto.json | `aliases.seedream-v4.origin` | str | agent |
| config/aliases_auto.json | `aliases.seedream-v4.reason` | str | BytePlus ModelArk identifie le modèle comme Seedream 4.0 (version seedream-4-0-250828) ; seedream-v4 et seedream-4 sont deux écritures de cette même génération. https://docs.byteplus.com/en/docs/ModelArk/1824718 |
| config/decision-needs.json | `about` | str | Walter Decision — needs declared by the modules that ask typed decisions (llm/decision.py). A caller names its need in the request (walter_memory.llm.decide sends its processor). Policy only: the Router's decision chain chooses and orders the models. memo_ttl_s = window in which the same state + questions + chain reuse the answer already given (0 = never); escalate_below = confidence under which a question is asked again to the next model of the chain (null = off until a bench sets it); max_timeout_s = cap on the caller's timeout per call (null = the caller's). assign (18/11) = "native_whole": the whole set in one call to the first model of the chain that carries it all natively, hedge_after_ms = a second call only past that, failover_after_ms = the per-question split starts past that or on an error (first complete answer wins); media_fallback "text" = a medium no usable model reads is left out of the split rather than the question (the state says it in words); settle_after_ms = past it, parts of the split that carry only optional questions are no longer waited for (said late). types = the question kinds the need asks today (noul, choice, score, multiple = choice of several options, text, number, date, estimate = number with a range, spans, box, boxes); new_kinds = kinds that fit its purpose and that a route can carry since 17/11, with where (not asked yet: the owning module adopts them). Each kind is checked against the decision chain by `walter-router decision-needs` (llm/decision.py capabilities: native, Extractions route, emulated, or refused). |
| config/decision-needs.json | `needs.context-intent-bench.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.context-intent-bench.latency_ms` | int | 5000 |
| config/decision-needs.json | `needs.context-intent-bench.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.context-intent-bench.memo_ttl_s` | int | 0 |
| config/decision-needs.json | `needs.context-intent-bench.owner` | str | cognition/context |
| config/decision-needs.json | `needs.context-intent-bench.purpose` | str | bench of the intent questions (never reused: each sample counts) |
| config/decision-needs.json | `needs.context-intent-bench.types[]` | str | choice |
| config/decision-needs.json | `needs.context-intent-bench.types[]` | str | noul |
| config/decision-needs.json | `needs.disclosure.commitment.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.disclosure.commitment.latency_ms` | int | 3000 |
| config/decision-needs.json | `needs.disclosure.commitment.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.disclosure.commitment.memo_ttl_s` | int | 600 |
| config/decision-needs.json | `needs.disclosure.commitment.new_kinds.number` | str | since 17/11: the amount it commits to |
| config/decision-needs.json | `needs.disclosure.commitment.new_kinds.spans` | str | since 17/11 (2.0): the days an outgoing message commits to (resolved by Walter); every piece of personal data (17/11: 13/13 found on Walter cases) not asked yet |
| config/decision-needs.json | `needs.disclosure.commitment.owner` | str | cognition/memory |
| config/decision-needs.json | `needs.disclosure.commitment.purpose` | str | does an outgoing message commit the owner |
| config/decision-needs.json | `needs.disclosure.commitment.types[]` | str | choice |
| config/decision-needs.json | `needs.disclosure.commitment.types[]` | str | spans |
| config/decision-needs.json | `needs.disclosure.commitment.types[]` | str | number |
| config/decision-needs.json | `needs.documents.verify.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.documents.verify.latency_ms` | int | 10000 |
| config/decision-needs.json | `needs.documents.verify.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.documents.verify.memo_ttl_s` | int | 3600 |
| config/decision-needs.json | `needs.documents.verify.new_kinds.date` | str | idem, order dmy |
| config/decision-needs.json | `needs.documents.verify.new_kinds.number` | str | idem |
| config/decision-needs.json | `needs.documents.verify.new_kinds.text` | str | the value a fact claims, read from the document with its span |
| config/decision-needs.json | `needs.documents.verify.owner` | str | cognition/memory |
| config/decision-needs.json | `needs.documents.verify.purpose` | str | check a fact drawn from a document against it |
| config/decision-needs.json | `needs.documents.verify.types[]` | str | choice |
| config/decision-needs.json | `needs.documents.verify.types[]` | str | noul |
| config/decision-needs.json | `needs.memory.reconcile.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.memory.reconcile.latency_ms` | int | 8000 |
| config/decision-needs.json | `needs.memory.reconcile.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.memory.reconcile.memo_ttl_s` | int | 86400 |
| config/decision-needs.json | `needs.memory.reconcile.owner` | str | cognition/memory |
| config/decision-needs.json | `needs.memory.reconcile.purpose` | str | consolidation: how each statement extracted from a conversation relates to current knowledge (target item + new / confirms / enriches / corrects / replaces / contradicts / ignore), up to 12 statements per decision |
| config/decision-needs.json | `needs.memory.reconcile.since` | str | 2026-11-19 |
| config/decision-needs.json | `needs.memory.reconcile.types[]` | str | choice |
| config/decision-needs.json | `needs.sourced-observation/1.verify.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.sourced-observation/1.verify.latency_ms` | int | 10000 |
| config/decision-needs.json | `needs.sourced-observation/1.verify.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.sourced-observation/1.verify.memo_ttl_s` | int | 3600 |
| config/decision-needs.json | `needs.sourced-observation/1.verify.owner` | str | cognition/memory |
| config/decision-needs.json | `needs.sourced-observation/1.verify.purpose` | str | check an observation against its source |
| config/decision-needs.json | `needs.sourced-observation/1.verify.types[]` | str | choice |
| config/decision-needs.json | `needs.sourced-observation/1.verify.types[]` | str | noul |
| config/decision-needs.json | `needs.triage.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.triage.latency_ms` | int | 5000 |
| config/decision-needs.json | `needs.triage.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.triage.memo_ttl_s` | int | 3600 |
| config/decision-needs.json | `needs.triage.new_kinds.date` | str | since 17/11: the deadline, read by Walter against the message's day (order dmy) |
| config/decision-needs.json | `needs.triage.new_kinds.number` | str | since 17/11 (2.0): the amount of the last incoming message (EUR), read by Walter when the model finds it without its value |
| config/decision-needs.json | `needs.triage.new_kinds.text` | str | the person to answer (not asked yet) |
| config/decision-needs.json | `needs.triage.owner` | str | cognition/memory |
| config/decision-needs.json | `needs.triage.purpose` | str | incoming event: ignore / remember / notify / prepare a reply |
| config/decision-needs.json | `needs.triage.types[]` | str | choice |
| config/decision-needs.json | `needs.triage.types[]` | str | noul |
| config/decision-needs.json | `needs.triage.types[]` | str | number |
| config/decision-needs.json | `needs.triage.types[]` | str | date |
| config/decision-needs.json | `needs.views.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.views.latency_ms` | int | 10000 |
| config/decision-needs.json | `needs.views.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.views.memo_ttl_s` | int | 3600 |
| config/decision-needs.json | `needs.views.owner` | str | cognition/memory |
| config/decision-needs.json | `needs.views.purpose` | str | organic memory views: subject / episode / period assignment |
| config/decision-needs.json | `needs.views.types[]` | str | choice |
| config/decision-needs.json | `needs.walter-context-preflight.assign` | str | native_whole |
| config/decision-needs.json | `needs.walter-context-preflight.escalate_below` | NoneType | — |
| config/decision-needs.json | `needs.walter-context-preflight.failover_after_ms` | int | 1500 |
| config/decision-needs.json | `needs.walter-context-preflight.hedge_after_ms` | int | 700 |
| config/decision-needs.json | `needs.walter-context-preflight.latency_ms` | int | 1500 |
| config/decision-needs.json | `needs.walter-context-preflight.max_timeout_s` | NoneType | — |
| config/decision-needs.json | `needs.walter-context-preflight.media_fallback` | str | text |
| config/decision-needs.json | `needs.walter-context-preflight.memo_ttl_s` | int | 120 |
| config/decision-needs.json | `needs.walter-context-preflight.new_kinds.multiple` | str | since 18/11 native on Liquid's own API (independent probabilities, one call): `needs` and `personal`; emulated as one noul per option only on the failover split (Drex Max, OpenRouter) |
| config/decision-needs.json | `needs.walter-context-preflight.new_kinds.spans` | str | since 18/11 asked in the same native call as the judgements (dates, people, places, amounts); on the failover split, OpenRouter's Extractions route |
| config/decision-needs.json | `needs.walter-context-preflight.owner` | str | cognition/context |
| config/decision-needs.json | `needs.walter-context-preflight.policy_18_11` | str | owner decision 18/11 (mission « préflight natif »): native_whole on Liquid's own API, hedge past 700 ms, split failover past 1.5 s or on error, media_fallback text. Bench preflight_native (65 cases, 2 independent runs): decision p50/p95 0.44/0.60 s (was 0.57/0.79), ~1 call per message (was 2.9), same act/needs, personal/pack/readings now read; outage drill without Liquid: 11/11 answered. Rollback = remove these four keys. |
| config/decision-needs.json | `needs.walter-context-preflight.purpose` | str | plan of each owner message: thread, act, context level, tier, modules |
| config/decision-needs.json | `needs.walter-context-preflight.settle_after_ms` | int | 2500 |
| config/decision-needs.json | `needs.walter-context-preflight.types[]` | str | choice |
| config/decision-needs.json | `needs.walter-context-preflight.types[]` | str | noul |
| config/decision-needs.json | `needs.walter-context-preflight.types[]` | str | multiple |
| config/decision-needs.json | `needs.walter-context-preflight.types[]` | str | spans |
| config/declared_offers.json | `_doc` | str | Offers declared by the instance's owner that no provider API lists (web interfaces, subscriptions). Only explicit declarations go here; an instance keeps its own in config/router/declared_offers.json. |
| config/declared_offers.json | `offers` | list | [] |
| config/host.json | `_doc` | str | Host bindings of an instance (shipped default: none). An instance overrides this file in config/router/host.json. Paths: absolute, ~/ or @instance/. log_dir: cycle logs; collect_script: leaderboard collection (empty = skipped); control_env: HMAC secret of the manual trigger; control_origin / library_domain: where the library page and its trigger are served (empty = not published). aa_api_key: vault item and field of the Artificial Analysis Data API key, read through walter-secrets (null = scores from the leaderboard page only). |
| config/host.json | `aa_api_key` | NoneType | — |
| config/host.json | `cloudflare_cli` | str |  |
| config/host.json | `collect_script` | str |  |
| config/host.json | `control_env` | str | @instance/bootstrap/router-control.env |
| config/host.json | `control_origin` | str |  |
| config/host.json | `hermes_profiles_following_router` | list | [] |
| config/host.json | `library_domain` | str |  |
| config/host.json | `log_dir` | str | @instance/logs/router |
| config/host.json | `site_build` | str | @instance/state/router/site |
| config/kie_media_schemas.json | `_doc` | str | Kie market input schemas (docs.kie.ai OpenAPI, fetched 2026-10-02) used to validate/coerce media requests. |
| config/kie_media_schemas.json | `models.ai-music-api/generate._source` | str | request accepted by Kie on 2026-10-02 (Walter test), no public OpenAPI page |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.custom_mode.type` | str | boolean |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.instrumental.type` | str | boolean |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.model.default` | str | V6 |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.model.enum[]` | str | V6 |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.model.type` | str | string |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.negative_tags.type` | str | string |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.style.type` | str | string |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.title.type` | str | string |
| config/kie_media_schemas.json | `models.ai-music-api/generate.properties.variety.type` | str | integer |
| config/kie_media_schemas.json | `models.ai-music-api/generate.required[]` | str | custom_mode |
| config/kie_media_schemas.json | `models.ai-music-api/generate.required[]` | str | instrumental |
| config/kie_media_schemas.json | `models.ai-music-api/generate.required[]` | str | model |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.default` | str | adaptive |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | 4:3 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | 3:4 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | 21:9 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.enum[]` | str | adaptive |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.duration.default` | int | 5 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.first_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.generate_audio.default` | bool | true |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.generate_audio.type` | str | boolean |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.last_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.nsfw_checker.type` | str | boolean |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.output_format.default` | str | mp4 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.output_format.enum[]` | str | mp4 |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.output_format.enum[]` | str | mov |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.output_format.type` | str | string |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.reference_audio_urls.type` | str | array |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.reference_image_urls.type` | str | array |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.reference_video_urls.type` | str | array |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.resolution.default` | str | 720p |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.resolution.enum[]` | str | 480p |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.resolution.enum[]` | str | 720p |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.resolution.enum[]` | str | 1080p |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.return_last_frame.default` | bool | false |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.return_last_frame.type` | str | boolean |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.properties.web_search.type` | str | boolean |
| config/kie_media_schemas.json | `models.bytedance/seedance-2-5.required` | list | [] |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.dialogue_turns.items.speaker_id.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.dialogue_turns.items.style.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.dialogue_turns.items.text.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.dialogue_turns.type` | str | array |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.filler_words.default` | bool | false |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.filler_words.type` | str | boolean |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.speaker_id.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.default` | str | Fola |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Bodi |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Lumi |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Sadaltager |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Sola |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Sulafat |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Varo |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Zephyr |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Koda |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Kore |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Nika |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Tavi |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Zeno |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Algenib |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Despina |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Erinome |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Kira |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Ludo |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Mako |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Rasalgethi |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Rina |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Alnilam |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Brio |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Jori |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Laomedeia |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Rami |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Veda |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Achird |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Enzo |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Riko |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Sami |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Zali |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Zubenelgenubi |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Algieba |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Aoede |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Autonoe |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Callirrhoe |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Enceladus |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Gero |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Iapetus |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Neno |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Olin |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Tari |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Umbriel |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Achernar |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Charon |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Daro |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Fola |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Hali |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Milo |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Puck |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Arlo |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Cleo |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Fenrir |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Finn |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Leda |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Lora |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Orus |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Enya |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Jett |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Knox |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Nyla |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Sadachbia |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Vindemiatrix |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Cruz |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Elio |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Gacrux |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Pulcherrima |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Schedar |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Tova |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.enum[]` | str | Zuri |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.items.voice_name.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.speakers.type` | str | array |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.temperature.default` | int | 1 |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.temperature.maximum` | int | 2 |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.temperature.minimum` | int | 0 |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.properties.temperature.type` | str | number |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.required[]` | str | speakers |
| config/kie_media_schemas.json | `models.google/gemini-3-8-flash-tts.required[]` | str | dialogue_turns |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.audio_ids.type` | str | array |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.character_ids.type` | str | array |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.duration.enum[]` | str | 4 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.duration.enum[]` | str | 6 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.duration.enum[]` | str | 8 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.duration.enum[]` | str | 10 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.duration.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.first_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.image_urls.type` | str | array |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.last_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.resolution.default` | str | 720p |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.resolution.enum[]` | str | 360p |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.resolution.enum[]` | str | 720p |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.resolution.enum[]` | str | 1080p |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.resolution.enum[]` | str | 4k |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.seed.type` | str | integer |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.video_list.items.ends.minimum` | int | 0 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.video_list.items.ends.type` | str | number |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.video_list.items.start.minimum` | int | 0 |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.video_list.items.start.type` | str | number |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.video_list.items.url.type` | str | string |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.properties.video_list.type` | str | array |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.google/gemini-omni-flash-1-1.required[]` | str | duration |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | auto |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 3:2 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 2:3 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 4:3 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 3:4 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 21:9 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 27:16 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 16:27 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 9:8 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.enum[]` | str | 8:9 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.background.enum[]` | str | transparent |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.background.enum[]` | str | opaque |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.background.enum[]` | str | auto |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.background.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.input_urls.type` | str | array |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.resolution.enum[]` | str | 1K |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.resolution.enum[]` | str | 2K |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.resolution.enum[]` | str | 4K |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-image-to-image.required[]` | str | input_urls |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | auto |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 3:2 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 2:3 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 4:3 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 3:4 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 21:9 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 27:16 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 16:27 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 9:8 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.enum[]` | str | 8:9 |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.background.enum[]` | str | transparent |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.background.enum[]` | str | opaque |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.background.enum[]` | str | auto |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.background.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.resolution.enum[]` | str | 1K |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.resolution.enum[]` | str | 2K |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.resolution.enum[]` | str | 4K |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.gpt-image-2-5-sunburst-text-to-image.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.default` | str | auto |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.enum[]` | str | 3:2 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.enum[]` | str | 2:3 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.enum[]` | str | auto |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.duration.default` | int | 8 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.duration.maximum` | int | 15 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.duration.minimum` | int | 1 |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.image_urls.type` | str | array |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.nsfw_checker.type` | str | boolean |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.resolution.default` | str | 480p |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.resolution.enum[]` | str | 480p |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.resolution.enum[]` | str | 720p |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.resolution.enum[]` | str | 1080p |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine-video-1-5-preview.required` | list | [] |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.default` | str | 16:9 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.enum[]` | str | 2:3 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.enum[]` | str | 3:2 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.duration.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.image_urls.type` | str | array |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.index.default` | int | 0 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.index.maximum` | int | 5 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.index.minimum` | int | 0 |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.index.type` | str | integer |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.mode.default` | str | normal |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.mode.enum[]` | str | fun |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.mode.enum[]` | str | normal |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.mode.enum[]` | str | spicy |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.mode.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.nsfw_checker.type` | str | boolean |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.resolution.default` | str | 480p |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.resolution.enum[]` | str | 480p |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.resolution.enum[]` | str | 720p |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.resolution.enum[]` | str | 1080p |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.properties.task_id.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/image-to-video.required` | list | [] |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.default` | str | 2:3 |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.enum[]` | str | 2:3 |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.enum[]` | str | 3:2 |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.duration.type` | str | number |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.mode.default` | str | normal |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.mode.enum[]` | str | fun |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.mode.enum[]` | str | normal |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.mode.enum[]` | str | spicy |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.mode.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.nsfw_checker.type` | str | boolean |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.resolution.default` | str | 480p |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.resolution.enum[]` | str | 480p |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.resolution.enum[]` | str | 720p |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.resolution.enum[]` | str | 1080p |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.grok-imagine/text-to-video.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.default` | int | 6 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 4 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 5 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 6 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 7 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 8 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 9 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 10 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 11 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 12 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 13 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 14 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.enum[]` | int | 15 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.maximum` | int | 15 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.minimum` | int | 4 |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.first_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.last_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.resolution.default` | str | 2K |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.resolution.enum[]` | str | 768P |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.resolution.enum[]` | str | 2K |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.minimax-h3/image-to-video.required[]` | str | duration |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.default` | str | adaptive |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | adaptive |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | 21:9 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | 4:3 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | 3:4 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.default` | int | 6 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 4 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 5 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 6 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 7 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 8 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 9 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 10 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 11 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 12 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 13 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 14 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.enum[]` | int | 15 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.maximum` | int | 15 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.minimum` | int | 4 |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.reference_audio_urls.type` | str | array |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.reference_image_urls.type` | str | array |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.reference_video_urls.type` | str | array |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.resolution.default` | str | 2K |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.resolution.enum[]` | str | 768P |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.resolution.enum[]` | str | 2K |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.minimax-h3/reference-to-video.required[]` | str | duration |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.enum[]` | str | 21:9 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.enum[]` | str | 4:3 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.enum[]` | str | 3:4 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.default` | int | 6 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 4 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 5 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 6 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 7 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 8 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 9 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 10 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 11 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 12 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 13 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 14 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.enum[]` | int | 15 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.maximum` | int | 15 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.minimum` | int | 4 |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.resolution.default` | str | 2K |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.resolution.enum[]` | str | 768P |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.resolution.enum[]` | str | 2K |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.required[]` | str | prompt |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.required[]` | str | aspect_ratio |
| config/kie_media_schemas.json | `models.minimax-h3/text-to-video.required[]` | str | duration |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.default` | str | adaptive |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.enum[]` | str | adaptive |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.enum[]` | str | 16:9 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.enum[]` | str | 4:3 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.enum[]` | str | 1:1 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.enum[]` | str | 3:4 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.enum[]` | str | 9:16 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.aspect_ratio.type` | str | string |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.audio.default` | bool | true |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.audio.type` | str | boolean |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.duration.default` | int | 5 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.duration.maximum` | int | 30 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.duration.minimum` | int | 2 |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.duration.type` | str | integer |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.first_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.last_frame_url.type` | str | string |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.nsfw_checker.type` | str | boolean |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.prompt.type` | str | string |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.reference_image_urls.type` | str | array |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.resolution.default` | str | 1080P |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.resolution.enum[]` | str | 480P |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.resolution.enum[]` | str | 720P |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.resolution.enum[]` | str | 1080P |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.resolution.type` | str | string |
| config/kie_media_schemas.json | `models.wan/3-0-video.properties.seed.type` | str | integer |
| config/kie_media_schemas.json | `models.wan/3-0-video.required[]` | str | prompt |
| config/knowledge.json | `_doc` | str | The instance's model knowledge (dated declarations). Applied with `walter-router declare` (idempotent). Leaderboards rank; this file says what each model is FOR, what it demands, and which words of a request call for it. Signals are matched accent- and case-insensitively on whole words. |
| config/knowledge.json | `affinities` | list | [] |
| config/knowledge.json | `decision._note` | str | Modèle de décision (intent + tri). Le meilleur vient du cycle 48 h (tâche 'decision', AA Decision Index). best_first (2026-10-14) = le meilleur (Jev 1.13 aujourd'hui), puis Mercury Decide gratuit, puis Clef (Workers AI) en dernier recours ; free_first = l'inverse (choix du 2026-10-04). |
| config/knowledge.json | `decision.order` | str | best_first |
| config/knowledge.json | `levels._doc` | str | The instance's text tiers, determined by the tier method (walter_router/tiers.py, docs/TIERS.md): strict AA Pareto frontier of callable model x reasoning level at real provider cost; L1 = first knee above 35 AA; L2 = best points-per-extra-dollar from L1; L3 = best points-per-extra-dollar from L2 within 5 points of the ceiling. Recomputed nightly; a different result raises one 'tier' alert, the owner adopts or ignores. pin = model_id/variant. |
| config/knowledge.json | `levels.general.L1.description` | str | Quotidien et tâches légères : GPT-6 Luna en raisonnement max (38,1 AA, 0,020 $/tâche, inclus Codex). |
| config/knowledge.json | `levels.general.L1.evidence` | str | frontière AA : +467 pts/$ depuis Luna xhigh ; domine MiMo 2.6 Flash (37,9 pour 0,062 $) |
| config/knowledge.json | `levels.general.L1.label` | str | Économique |
| config/knowledge.json | `levels.general.L1.pin` | str | gpt-6-luna/max |
| config/knowledge.json | `levels.general.L1.provider` | str | codex |
| config/knowledge.json | `levels.general.L1.watch` | str | none |
| config/knowledge.json | `levels.general.L2.description` | str | Analyse, comparatif, rédaction soignée : GPT-6.1 Sol en raisonnement medium (47,8 AA, 0,064 $/tâche, inclus Codex). |
| config/knowledge.json | `levels.general.L2.evidence` | str | coude de Sol : 229 pts/$ jusqu'à medium, puis 78 (high), 36 (xhigh), 8 (max) |
| config/knowledge.json | `levels.general.L2.label` | str | Intermédiaire |
| config/knowledge.json | `levels.general.L2.pin` | str | gpt-6-1-sol/medium |
| config/knowledge.json | `levels.general.L2.provider` | str | codex |
| config/knowledge.json | `levels.general.L2.watch` | str | none |
| config/knowledge.json | `levels.general.L3.description` | str | Raisonnement le plus exigeant, enjeux importants : Claude Opus 5.5 en high (53,6 AA, 0,73 $/tâche). |
| config/knowledge.json | `levels.general.L3.evidence` | str | coude du haut : 14,5 pts/$ jusqu'à Opus high, puis 3,7 (xhigh), 1,6 (max) ; repli Astra xhigh via Codex (52,4) |
| config/knowledge.json | `levels.general.L3.fallback` | str | gpt-6-astra/xhigh |
| config/knowledge.json | `levels.general.L3.label` | str | Haut de gamme |
| config/knowledge.json | `levels.general.L3.pin` | str | claude-opus-5-5/high |
| config/knowledge.json | `levels.general.L3.provider` | str | kie |
| config/knowledge.json | `levels.general.L3.watch` | str | none |
| config/knowledge.json | `postes._doc` | str | Fiches de poste (2026-10-02): weights over model attributes (0-100 each, see walter_router/postes.py). min_context in tokens. The orchestrator poste is compared with the model Hermes actually runs; a clearly better one (>= margin points) is proposed to the owner, never switched automatically. |
| config/knowledge.json | `postes.agent_worker.label` | str | Sous-agent d'exécution (walter_run) |
| config/knowledge.json | `postes.agent_worker.margin` | float | 3.0 |
| config/knowledge.json | `postes.agent_worker.min_context` | int | 200000 |
| config/knowledge.json | `postes.agent_worker.weights.access` | float | 0.1 |
| config/knowledge.json | `postes.agent_worker.weights.agentic` | float | 0.35 |
| config/knowledge.json | `postes.agent_worker.weights.intelligence` | float | 0.3 |
| config/knowledge.json | `postes.agent_worker.weights.reliability` | float | 0.2 |
| config/knowledge.json | `postes.agent_worker.weights.speed` | float | 0.05 |
| config/knowledge.json | `postes.agent_worker.why` | str | Exécute des tâches longues avec outils : agentique et intelligence d'abord. |
| config/knowledge.json | `postes.orchestrator.label` | str | Orchestrateur de Walter |
| config/knowledge.json | `postes.orchestrator.margin` | float | 3.0 |
| config/knowledge.json | `postes.orchestrator.min_context` | int | 400000 |
| config/knowledge.json | `postes.orchestrator.weights.access` | float | 0.15 |
| config/knowledge.json | `postes.orchestrator.weights.agentic` | float | 0.3 |
| config/knowledge.json | `postes.orchestrator.weights.intelligence` | float | 0.25 |
| config/knowledge.json | `postes.orchestrator.weights.reliability` | float | 0.15 |
| config/knowledge.json | `postes.orchestrator.weights.speed` | float | 0.15 |
| config/knowledge.json | `postes.orchestrator.why` | str | Mène la conversation et pilote les outils : fiabilité des appels d'outils, intelligence, peu d'hallucinations, réactivité, et accès par abonnement (il tourne en permanence). |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.access_note` | str | Crédits mensuels gratuits via l'abonnement Gemini AI Pro, dans l'interface Flow (pas d'API). |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.cost_note` | str | 0 $ tant qu'il reste des crédits Flow du mois. |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.declared_at` | str | 2026-10-02 |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.effort` | str | guided |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.note` | str | 2026-10-02 : très bon en UGC. |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.strengths[]` | str | ugc |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.strengths[]` | str | realism |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.weaknesses` | list | [] |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.workflow[]` | str | Générer dans Flow (interface web Google) en pilotant l'interface, avec les crédits mensuels gratuits de l'abonnement Gemini AI Pro |
| config/knowledge.json | `profiles.gemini-omni-flash-1-1.workflow[]` | str | Si les crédits sont épuisés : Kie en payant (prix par seconde du catalogue) |
| config/knowledge.json | `profiles.gpt-6-luna.access_note` | str | Inclus dans l'abonnement ChatGPT (Codex). |
| config/knowledge.json | `profiles.gpt-6-luna.declared_at` | str | 2026-10-02 |
| config/knowledge.json | `profiles.gpt-6-luna.effort` | str | direct |
| config/knowledge.json | `profiles.gpt-6-luna.note` | str | 2026-10-02 : préféré à MiMo 2.6 Flash à niveau égal, surtout avec l'abonnement Codex. |
| config/knowledge.json | `profiles.gpt-6-luna.strengths[]` | str | fast |
| config/knowledge.json | `profiles.gpt-6-luna.strengths[]` | str | cheap |
| config/knowledge.json | `profiles.gpt-6-luna.strengths[]` | str | subscription |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.cost_note` | str | Vraiment pas cher sur Kie, mais pas au niveau des autres. |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.declared_at` | str | 2026-10-02 |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.effort` | str | direct |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.note` | str | 2026-10-02. |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.strengths[]` | str | cheap |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.strengths[]` | str | drafts |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.weaknesses[]` | str | lower_quality |
| config/knowledge.json | `profiles.grok-imagine-video-1-5.workflow[]` | str | Prompt direct ; 480p/720p via Kie |
| config/knowledge.json | `profiles.minimax-h3.content_policy` | str | permissive |
| config/knowledge.json | `profiles.minimax-h3.cost_note` | str | Meilleur ratio qualité/prix, surtout via Kie.ai. |
| config/knowledge.json | `profiles.minimax-h3.declared_at` | str | 2026-10-02 |
| config/knowledge.json | `profiles.minimax-h3.effort` | str | direct |
| config/knowledge.json | `profiles.minimax-h3.note` | str | 2026-10-02 : bonne balance, meilleur ratio, très bon en scènes d'action ; open source et peut-être unrestricted (à vérifier). |
| config/knowledge.json | `profiles.minimax-h3.strengths[]` | str | balanced |
| config/knowledge.json | `profiles.minimax-h3.strengths[]` | str | value |
| config/knowledge.json | `profiles.minimax-h3.strengths[]` | str | action |
| config/knowledge.json | `profiles.minimax-h3.weaknesses` | list | [] |
| config/knowledge.json | `profiles.minimax-h3.workflow[]` | str | Prompt direct ; 768p via Kie pour le meilleur prix |
| config/knowledge.json | `profiles.seedance-2-5.cost_note` | str | Le plus cher du panier : à réserver aux rendus qui le justifient. |
| config/knowledge.json | `profiles.seedance-2-5.declared_at` | str | 2026-10-02 |
| config/knowledge.json | `profiles.seedance-2-5.effort` | str | workflow |
| config/knowledge.json | `profiles.seedance-2-5.note` | str | 2026-10-02 : le top du top, mais demande un workflow avec création de références et un prompting adapté. |
| config/knowledge.json | `profiles.seedance-2-5.strengths[]` | str | premium |
| config/knowledge.json | `profiles.seedance-2-5.strengths[]` | str | cinematic |
| config/knowledge.json | `profiles.seedance-2-5.strengths[]` | str | character_consistency |
| config/knowledge.json | `profiles.seedance-2-5.strengths[]` | str | storytelling |
| config/knowledge.json | `profiles.seedance-2-5.weaknesses[]` | str | most_expensive |
| config/knowledge.json | `profiles.seedance-2-5.weaknesses[]` | str | needs_preparation |
| config/knowledge.json | `profiles.seedance-2-5.workflow[]` | str | Créer les références d'abord (personnages, décor, produit) avec le modèle image favori, en planche cohérente |
| config/knowledge.json | `profiles.seedance-2-5.workflow[]` | str | Adapter le prompt à Seedance : découpage plan par plan, cadrage et mouvement de caméra, action, durée, références jointes |
| config/knowledge.json | `profiles.seedance-2-5.workflow[]` | str | Valider en 480p/720p, puis rendu final en 1080p ou 4K |
| config/knowledge.json | `profiles.seedance-2-5.workflow[]` | str | Router le rendu sur le provider le moins cher à résolution égale (OpenRouter aujourd'hui ; 4K seulement chez OpenRouter) |
| config/knowledge.json | `retired_roles._tasks[]` | str | text_to_video |
| config/knowledge.json | `retired_roles._tasks[]` | str | image_to_video |
| config/knowledge.json | `retired_roles.reason` | str | 2026-10-02 : Omni 1.1 n'est plus le « meilleur ratio » (c'est H3) mais le choix UGC. |
| config/knowledge.json | `retired_roles.roles[]` | str | value |
| config/knowledge.json | `roles._tasks[]` | str | text_to_video |
| config/knowledge.json | `roles._tasks[]` | str | image_to_video |
| config/knowledge.json | `roles.action.description` | str | Scènes d'action, mouvement rapide, pour pas cher. |
| config/knowledge.json | `roles.action.label` | str | Action |
| config/knowledge.json | `roles.action.model` | str | minimax-h3 |
| config/knowledge.json | `roles.action.priority` | int | 20 |
| config/knowledge.json | `roles.action.provider` | str | kie |
| config/knowledge.json | `roles.action.signals[]` | str | action |
| config/knowledge.json | `roles.action.signals[]` | str | combat |
| config/knowledge.json | `roles.action.signals[]` | str | bagarre |
| config/knowledge.json | `roles.action.signals[]` | str | baston |
| config/knowledge.json | `roles.action.signals[]` | str | poursuite |
| config/knowledge.json | `roles.action.signals[]` | str | course poursuite |
| config/knowledge.json | `roles.action.signals[]` | str | explosion |
| config/knowledge.json | `roles.action.signals[]` | str | cascade |
| config/knowledge.json | `roles.action.signals[]` | str | fight |
| config/knowledge.json | `roles.action.signals[]` | str | chase |
| config/knowledge.json | `roles.action.signals[]` | str | sport |
| config/knowledge.json | `roles.action.signals[]` | str | drift |
| config/knowledge.json | `roles.action.signals[]` | str | dynamique |
| config/knowledge.json | `roles.action.signals[]` | str | mouvement rapide |
| config/knowledge.json | `roles.action.signals[]` | str | arts martiaux |
| config/knowledge.json | `roles.action.signals[]` | str | h3 |
| config/knowledge.json | `roles.action.signals[]` | str | minimax |
| config/knowledge.json | `roles.action.watch` | str | dominance |
| config/knowledge.json | `roles.budget.description` | str | Essais, brouillons, beaucoup de variantes, quand le prix compte plus que la qualité. |
| config/knowledge.json | `roles.budget.label` | str | Budget / brouillon |
| config/knowledge.json | `roles.budget.model` | str | grok-imagine-video-1-5 |
| config/knowledge.json | `roles.budget.priority` | int | 10 |
| config/knowledge.json | `roles.budget.provider` | str | kie |
| config/knowledge.json | `roles.budget.signals[]` | str | pas cher |
| config/knowledge.json | `roles.budget.signals[]` | str | brouillon |
| config/knowledge.json | `roles.budget.signals[]` | str | test |
| config/knowledge.json | `roles.budget.signals[]` | str | essai |
| config/knowledge.json | `roles.budget.signals[]` | str | maquette |
| config/knowledge.json | `roles.budget.signals[]` | str | previsualisation |
| config/knowledge.json | `roles.budget.signals[]` | str | preview |
| config/knowledge.json | `roles.budget.signals[]` | str | draft |
| config/knowledge.json | `roles.budget.signals[]` | str | variantes |
| config/knowledge.json | `roles.budget.signals[]` | str | batch |
| config/knowledge.json | `roles.budget.signals[]` | str | economique |
| config/knowledge.json | `roles.budget.signals[]` | str | low cost |
| config/knowledge.json | `roles.budget.signals[]` | str | grok |
| config/knowledge.json | `roles.budget.watch` | str | dominance |
| config/knowledge.json | `roles.default.description` | str | Demande vidéo sans objectif particulier : bonne balance qualité/prix, direct, sans préparation. |
| config/knowledge.json | `roles.default.label` | str | Équilibré |
| config/knowledge.json | `roles.default.model` | str | minimax-h3 |
| config/knowledge.json | `roles.default.priority` | int | 0 |
| config/knowledge.json | `roles.default.provider` | str | kie |
| config/knowledge.json | `roles.default.signals` | list | [] |
| config/knowledge.json | `roles.default.watch` | str | dominance |
| config/knowledge.json | `roles.premium.description` | str | Rendu final haut de gamme : pub, clip, film, personnage récurrent. Lance le workflow références + prompt adapté. |
| config/knowledge.json | `roles.premium.label` | str | Premium / cinématique |
| config/knowledge.json | `roles.premium.model` | str | seedance-2-5 |
| config/knowledge.json | `roles.premium.priority` | int | 40 |
| config/knowledge.json | `roles.premium.provider` | NoneType | — |
| config/knowledge.json | `roles.premium.signals[]` | str | pub |
| config/knowledge.json | `roles.premium.signals[]` | str | publicite |
| config/knowledge.json | `roles.premium.signals[]` | str | publicitaire |
| config/knowledge.json | `roles.premium.signals[]` | str | spot |
| config/knowledge.json | `roles.premium.signals[]` | str | cinematique |
| config/knowledge.json | `roles.premium.signals[]` | str | cinema |
| config/knowledge.json | `roles.premium.signals[]` | str | film |
| config/knowledge.json | `roles.premium.signals[]` | str | court metrage |
| config/knowledge.json | `roles.premium.signals[]` | str | clip |
| config/knowledge.json | `roles.premium.signals[]` | str | trailer |
| config/knowledge.json | `roles.premium.signals[]` | str | bande annonce |
| config/knowledge.json | `roles.premium.signals[]` | str | haut de gamme |
| config/knowledge.json | `roles.premium.signals[]` | str | premium |
| config/knowledge.json | `roles.premium.signals[]` | str | luxe |
| config/knowledge.json | `roles.premium.signals[]` | str | qualite max |
| config/knowledge.json | `roles.premium.signals[]` | str | meilleure qualite |
| config/knowledge.json | `roles.premium.signals[]` | str | top qualite |
| config/knowledge.json | `roles.premium.signals[]` | str | rendu final |
| config/knowledge.json | `roles.premium.signals[]` | str | storytelling |
| config/knowledge.json | `roles.premium.signals[]` | str | personnage recurrent |
| config/knowledge.json | `roles.premium.signals[]` | str | coherence des personnages |
| config/knowledge.json | `roles.premium.signals[]` | str | seedance |
| config/knowledge.json | `roles.premium.watch` | str | quality |
| config/knowledge.json | `roles.ugc.description` | str | Contenu type créateur : face caméra, témoignage, avis client, TikTok/Reels. Via Flow avec les crédits gratuits. |
| config/knowledge.json | `roles.ugc.label` | str | UGC |
| config/knowledge.json | `roles.ugc.model` | str | gemini-omni-flash-1-1 |
| config/knowledge.json | `roles.ugc.priority` | int | 30 |
| config/knowledge.json | `roles.ugc.provider` | str | google-flow |
| config/knowledge.json | `roles.ugc.signals[]` | str | ugc |
| config/knowledge.json | `roles.ugc.signals[]` | str | temoignage |
| config/knowledge.json | `roles.ugc.signals[]` | str | face camera |
| config/knowledge.json | `roles.ugc.signals[]` | str | avis client |
| config/knowledge.json | `roles.ugc.signals[]` | str | tiktok |
| config/knowledge.json | `roles.ugc.signals[]` | str | reel |
| config/knowledge.json | `roles.ugc.signals[]` | str | reels |
| config/knowledge.json | `roles.ugc.signals[]` | str | story |
| config/knowledge.json | `roles.ugc.signals[]` | str | stories |
| config/knowledge.json | `roles.ugc.signals[]` | str | selfie |
| config/knowledge.json | `roles.ugc.signals[]` | str | influenceur |
| config/knowledge.json | `roles.ugc.signals[]` | str | influenceuse |
| config/knowledge.json | `roles.ugc.signals[]` | str | unboxing |
| config/knowledge.json | `roles.ugc.signals[]` | str | vlog |
| config/knowledge.json | `roles.ugc.signals[]` | str | createur |
| config/knowledge.json | `roles.ugc.signals[]` | str | testimonial |
| config/knowledge.json | `roles.ugc.signals[]` | str | authentique |
| config/knowledge.json | `roles.ugc.signals[]` | str | smartphone |
| config/knowledge.json | `roles.ugc.signals[]` | str | omni |
| config/knowledge.json | `roles.ugc.signals[]` | str | flow |
| config/knowledge.json | `roles.ugc.watch` | str | none |
| config/knowledge.json | `task_hints.3d` | str | Créer une scène 3D interactive ou du WebGL/Three.js en code |
| config/knowledge.json | `task_hints.calculation` | str | Calcul arithmétique ou conversion d'unités exacte |
| config/knowledge.json | `task_hints.coding` | str | Écrire, corriger, expliquer ou relire du code, scripts, API, back-end, automatisation |
| config/knowledge.json | `task_hints.dataviz` | str | Créer un graphique ou une visualisation de données en code |
| config/knowledge.json | `task_hints.document` | str | Analyser un fichier fourni : PDF, contrat, rapport, tableur, document joint |
| config/knowledge.json | `task_hints.frontend` | str | Créer un site web ou une landing page (HTML/CSS/JS, design web) |
| config/knowledge.json | `task_hints.fullstack` | str | Construire une application web complète avec front-end, back-end et base de données |
| config/knowledge.json | `task_hints.gamedev` | str | Créer un petit jeu jouable (HTML5/canvas) en code |
| config/knowledge.json | `task_hints.general` | str | Réponse texte : question, explication, résumé, rédaction, traduction, conseil, analyse ou comparaison (pas de code, pas de média, pas de fichier joint) |
| config/knowledge.json | `task_hints.graphic_design` | str | Créer une affiche, un flyer, une bannière, un visuel graphique avec texte |
| config/knowledge.json | `task_hints.image_edit` | str | Modifier ou retoucher une image existante (changer le fond, ajouter/retirer un objet, style) |
| config/knowledge.json | `task_hints.image_to_video` | str | Animer une image ou une photo existante pour en faire une vidéo |
| config/knowledge.json | `task_hints.logo` | str | Créer un logo ou une identité visuelle |
| config/knowledge.json | `task_hints.mobile_app` | str | Construire une application mobile |
| config/knowledge.json | `task_hints.music` | str | Composer ou générer une musique, une chanson, un jingle |
| config/knowledge.json | `task_hints.research` | str | Recherche web d'informations récentes ou de sources : actualités, prix du moment, qui/quand/où sur un fait actuel |
| config/knowledge.json | `task_hints.speech_to_speech` | str | Conversation vocale en temps réel |
| config/knowledge.json | `task_hints.svg` | str | Créer une illustration ou une icône vectorielle SVG en code |
| config/knowledge.json | `task_hints.text_to_image` | str | Générer une image, une photo, une illustration à partir d'une description |
| config/knowledge.json | `task_hints.text_to_video` | str | Générer une vidéo (clip, scène animée, pub vidéo, plan cinéma) à partir d'une description |
| config/knowledge.json | `task_hints.tts` | str | Lire un texte à voix haute, générer une voix off ou un audio parlé |
| config/knowledge.json | `task_hints.ui_component` | str | Créer un composant d'interface isolé (bouton, formulaire, carte, tableau de bord) en code |
| config/knowledge.json | `task_hints.video_edit` | str | Modifier une vidéo existante (changer le style, remplacer un élément, prolonger) |
| config/knowledge.json | `task_hints.vision` | str | Analyser ou décrire une image ou une photo fournie (que voit-on, lire du texte dans l'image) |
| config/knowledge.json | `task_hints.weather` | str | Météo actuelle ou prévisions pour un lieu |
| config/knowledge.json | `unrestricted_favourites` | list | [] |
| config/knowledge.json | `unrestricted_signals[]` | str | sans censure |
| config/knowledge.json | `unrestricted_signals[]` | str | uncensored |
| config/knowledge.json | `unrestricted_signals[]` | str | unrestricted |
| config/knowledge.json | `unrestricted_signals[]` | str | sans restriction |
| config/knowledge.json | `unrestricted_signals[]` | str | nsfw |
| config/knowledge.json | `unrestricted_signals[]` | str | explicite |
| config/knowledge.json | `unrestricted_signals[]` | str | non censure |
| config/media_models.json | `_doc` | str | How each media favourite is called. kie: market path per mode + where images go; openrouter: the OpenRouter model id (generic /api/v1/videos or /api/v1/images). prompt_style: how the economic model rewrites the user's request for this model. |
| config/media_models.json | `models.gemini-3-8-flash-tts.kie.tts` | str | google/gemini-3-8-flash-tts |
| config/media_models.json | `models.gemini-3-8-flash-tts.kind` | str | audio |
| config/media_models.json | `models.gemini-omni-flash-1-1.kie.first_frame` | str | first_frame_url |
| config/media_models.json | `models.gemini-omni-flash-1-1.kie.i2v` | str | google/gemini-omni-flash-1-1 |
| config/media_models.json | `models.gemini-omni-flash-1-1.kie.references` | str | image_urls |
| config/media_models.json | `models.gemini-omni-flash-1-1.kie.t2v` | str | google/gemini-omni-flash-1-1 |
| config/media_models.json | `models.gemini-omni-flash-1-1.kind` | str | video |
| config/media_models.json | `models.gemini-omni-flash-1-1.prompt_style` | str | A natural English prompt for an authentic creator-style (UGC) video: who speaks, framing (selfie / face camera), setting, what is said, tone. Keep every requested element. |
| config/media_models.json | `models.gpt-image-2-5-flare.kie.i2i` | str | gpt-image-2-5-flare-image-to-image |
| config/media_models.json | `models.gpt-image-2-5-flare.kie.images` | str | input_urls |
| config/media_models.json | `models.gpt-image-2-5-flare.kie.t2i` | str | gpt-image-2-5-flare-text-to-image |
| config/media_models.json | `models.gpt-image-2-5-flare.kind` | str | image |
| config/media_models.json | `models.gpt-image-2-5-flare.openrouter` | str | openai/gpt-image-2.5-flare |
| config/media_models.json | `models.gpt-image-2-5-flare.prompt_style` | str | A detailed English image prompt: subject, setting, lighting, composition, style. Keep every requested element. |
| config/media_models.json | `models.gpt-image-2-5-sunburst.kie.i2i` | str | gpt-image-2-5-sunburst-image-to-image |
| config/media_models.json | `models.gpt-image-2-5-sunburst.kie.images` | str | input_urls |
| config/media_models.json | `models.gpt-image-2-5-sunburst.kie.t2i` | str | gpt-image-2-5-sunburst-text-to-image |
| config/media_models.json | `models.gpt-image-2-5-sunburst.kind` | str | image |
| config/media_models.json | `models.gpt-image-2-5-sunburst.openrouter` | str | openai/gpt-image-2.5-sunburst |
| config/media_models.json | `models.gpt-image-2-5-sunburst.prompt_style` | str | A detailed English image prompt: main subject, setting/background, lighting, composition and camera framing, style and mood. Keep EVERY element the user asked for (the setting especially) and add nothing he would not want. |
| config/media_models.json | `models.grok-imagine-video-1-5.kie.first_frame` | str | image_urls |
| config/media_models.json | `models.grok-imagine-video-1-5.kie.i2v` | str | grok-imagine-video-1-5-preview |
| config/media_models.json | `models.grok-imagine-video-1-5.kie.references` | str | image_urls |
| config/media_models.json | `models.grok-imagine-video-1-5.kie.t2v` | str | grok-imagine-video-1-5-preview |
| config/media_models.json | `models.grok-imagine-video-1-5.kind` | str | video |
| config/media_models.json | `models.grok-imagine-video-1-5.openrouter` | str | x-ai/grok-imagine-video-1.5 |
| config/media_models.json | `models.grok-imagine-video-1-5.prompt_style` | str | A short English video prompt: subject, action, camera, setting. |
| config/media_models.json | `models.heygen-video-1.kind` | str | video |
| config/media_models.json | `models.heygen-video-1.openrouter` | str | heygen/heygen-video-1 |
| config/media_models.json | `models.heygen-video-1.prompt_style` | str | A vivid English video prompt: subject, action and motion, camera, setting, lighting, sound if relevant. Keep every requested element. |
| config/media_models.json | `models.minimax-h3.kie.first_frame` | str | first_frame_url |
| config/media_models.json | `models.minimax-h3.kie.i2v` | str | minimax-h3/image-to-video |
| config/media_models.json | `models.minimax-h3.kie.r2v` | str | minimax-h3/reference-to-video |
| config/media_models.json | `models.minimax-h3.kie.references` | str | reference_image_urls |
| config/media_models.json | `models.minimax-h3.kie.t2v` | str | minimax-h3/text-to-video |
| config/media_models.json | `models.minimax-h3.kind` | str | video |
| config/media_models.json | `models.minimax-h3.openrouter` | str | minimax/hailuo-3 |
| config/media_models.json | `models.minimax-h3.prompt_style` | str | A vivid English video prompt: subject, action and motion, camera, setting, lighting, sound if relevant. Keep every requested element. |
| config/media_models.json | `models.seedance-2-5.kie.first_frame` | str | first_frame_url |
| config/media_models.json | `models.seedance-2-5.kie.i2v` | str | bytedance/seedance-2-5 |
| config/media_models.json | `models.seedance-2-5.kie.r2v` | str | bytedance/seedance-2-5 |
| config/media_models.json | `models.seedance-2-5.kie.references` | str | reference_image_urls |
| config/media_models.json | `models.seedance-2-5.kie.t2v` | str | bytedance/seedance-2-5 |
| config/media_models.json | `models.seedance-2-5.kind` | str | video |
| config/media_models.json | `models.seedance-2-5.openrouter` | str | bytedance/seedance-2.5 |
| config/media_models.json | `models.seedance-2-5.prompt_style` | str | An English shot-by-shot video prompt for Seedance: for each shot, framing, camera movement, action and timing; consistent characters; reference the attached reference image as the visual anchor. Keep every requested element. |
| config/media_models.json | `models.seedance-2-5.workflow` | str | reference_first |
| config/media_models.json | `models.suno.kie.music` | str | ai-music-api/generate |
| config/media_models.json | `models.suno.kind` | str | music |
| config/media_models.json | `models.suno.prompt_style` | str | Suno style tags in English (genre, mood, instruments, tempo) — max 200 characters. |
| config/media_models.json | `models.wan-3._note` | str | Kie wan/3-0-video (docs.kie.ai/market/wan/3-0-video.md, 2026-10-14): 2-30 s, 480P/720P/1080P (default 1080P = 0.16 $/s, hence 720p), audio on by default, nsfw_checker off by default. |
| config/media_models.json | `models.wan-3.defaults.resolution` | str | 720p |
| config/media_models.json | `models.wan-3.kie.first_frame` | str | first_frame_url |
| config/media_models.json | `models.wan-3.kie.i2v` | str | wan/3-0-video |
| config/media_models.json | `models.wan-3.kie.r2v` | str | wan/3-0-video |
| config/media_models.json | `models.wan-3.kie.references` | str | reference_image_urls |
| config/media_models.json | `models.wan-3.kie.t2v` | str | wan/3-0-video |
| config/media_models.json | `models.wan-3.kind` | str | video |
| config/media_models.json | `models.wan-3.openrouter` | str | alibaba/wan-3.0 |
| config/media_models.json | `models.wan-3.prompt_style` | str | A vivid English video prompt: subject, action and motion, camera movement, setting, lighting, sound if relevant. Keep every requested element. |
| config/model_cards.json | `_doc` | str | How to use each model (docs/PLAN.md lot 2, 22/12/2026), read by serve/cards.py. A field comes from the most specific entry that gives it: models (model@provider) > providers > families (first match) > default. Every entry says where its values come from: status documented \| measured \| assumed \| conflict. read_factor / write_factor = API price of a cached / newly cached token against a plain one; quota_* = the same in a subscription's quota. mode: prefix (automatic), breakpoints (markers), none. shared_prefix = how the same long text followed by different questions is reused: marker, anchor (a fixed first exchange after it), automatic, none. context.effective = where quality starts to suffer, hard = never exceed. changes = values that apply from a date. |
| config/model_cards.json | `default.at` | str | 2026-12-22 |
| config/model_cards.json | `default.cache.min_tokens` | int | 1024 |
| config/model_cards.json | `default.cache.mode` | str | none |
| config/model_cards.json | `default.cache.read_factor` | float | 1.0 |
| config/model_cards.json | `default.cache.shared_prefix` | str | none |
| config/model_cards.json | `default.cache.ttl_s` | int | 0 |
| config/model_cards.json | `default.cache.write_factor` | float | 1.0 |
| config/model_cards.json | `default.context.effective` | int | 64000 |
| config/model_cards.json | `default.context.hard` | int | 100000 |
| config/model_cards.json | `default.source` | str | prudent default: no cache expected |
| config/model_cards.json | `default.status` | str | assumed |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.broken_by[]` | str | reasoning |
| config/model_cards.json | `families[].cache.broken_by[]` | str | tools |
| config/model_cards.json | `families[].cache.broken_by[]` | str | system |
| config/model_cards.json | `families[].cache.lookback_blocks` | int | 20 |
| config/model_cards.json | `families[].cache.max_markers` | int | 4 |
| config/model_cards.json | `families[].cache.min_tokens` | int | 512 |
| config/model_cards.json | `families[].cache.mode` | str | breakpoints |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.05 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | marker |
| config/model_cards.json | `families[].cache.ttl_1h_s` | int | 3600 |
| config/model_cards.json | `families[].cache.ttl_s` | int | 300 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.25 |
| config/model_cards.json | `families[].cache.write_factor_1h` | float | 2.0 |
| config/model_cards.json | `families[].context.effective` | int | 120000 |
| config/model_cards.json | `families[].context.hard` | int | 180000 |
| config/model_cards.json | `families[].facts.context.effective.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.effective.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.hard.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.hard.status` | str | assumed |
| config/model_cards.json | `families[].match[]` | str | claude-opus-5* |
| config/model_cards.json | `families[].match[]` | str | claude-sonnet-5-5 |
| config/model_cards.json | `families[].match[]` | str | claude-sonnet-5-6 |
| config/model_cards.json | `families[].source` | str | https://platform.claude.com/docs/en/build-with-claude/prompt-caching |
| config/model_cards.json | `families[].status` | str | documented |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.broken_by[]` | str | reasoning |
| config/model_cards.json | `families[].cache.broken_by[]` | str | tools |
| config/model_cards.json | `families[].cache.broken_by[]` | str | system |
| config/model_cards.json | `families[].cache.lookback_blocks` | int | 20 |
| config/model_cards.json | `families[].cache.max_markers` | int | 4 |
| config/model_cards.json | `families[].cache.min_tokens` | int | 1024 |
| config/model_cards.json | `families[].cache.mode` | str | breakpoints |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.1 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | marker |
| config/model_cards.json | `families[].cache.ttl_1h_s` | int | 3600 |
| config/model_cards.json | `families[].cache.ttl_s` | int | 300 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.25 |
| config/model_cards.json | `families[].cache.write_factor_1h` | float | 2.0 |
| config/model_cards.json | `families[].context.effective` | int | 120000 |
| config/model_cards.json | `families[].context.hard` | int | 180000 |
| config/model_cards.json | `families[].facts.cache.min_tokens.source` | str | 512 to 4 096 by model, see the page's table |
| config/model_cards.json | `families[].facts.cache.min_tokens.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.effective.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.effective.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.hard.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.hard.status` | str | assumed |
| config/model_cards.json | `families[].match[]` | str | claude-* |
| config/model_cards.json | `families[].source` | str | https://platform.claude.com/docs/en/build-with-claude/prompt-caching |
| config/model_cards.json | `families[].status` | str | documented |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.broken_by[]` | str | reasoning |
| config/model_cards.json | `families[].cache.broken_by[]` | str | tools |
| config/model_cards.json | `families[].cache.broken_by[]` | str | system |
| config/model_cards.json | `families[].cache.min_tokens` | int | 1024 |
| config/model_cards.json | `families[].cache.mode` | str | prefix |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.05 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | marker |
| config/model_cards.json | `families[].cache.ttl_s` | int | 1800 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.25 |
| config/model_cards.json | `families[].context.effective` | int | 96000 |
| config/model_cards.json | `families[].context.hard` | int | 160000 |
| config/model_cards.json | `families[].facts.context.effective.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.effective.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.hard.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.hard.status` | str | assumed |
| config/model_cards.json | `families[].match[]` | str | gpt-6-1-sol |
| config/model_cards.json | `families[].match[]` | str | gpt-6-1-terra |
| config/model_cards.json | `families[].match[]` | str | gpt-6-2-sol |
| config/model_cards.json | `families[].match[]` | str | gpt-6-2-astra |
| config/model_cards.json | `families[].match[]` | str | gpt-6-3-astra |
| config/model_cards.json | `families[].source` | str | https://developers.openai.com/api/docs/guides/prompt-caching |
| config/model_cards.json | `families[].status` | str | documented |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.broken_by[]` | str | reasoning |
| config/model_cards.json | `families[].cache.broken_by[]` | str | tools |
| config/model_cards.json | `families[].cache.broken_by[]` | str | system |
| config/model_cards.json | `families[].cache.min_tokens` | int | 1024 |
| config/model_cards.json | `families[].cache.mode` | str | prefix |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.1 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | marker |
| config/model_cards.json | `families[].cache.ttl_s` | int | 1800 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.25 |
| config/model_cards.json | `families[].context.effective` | int | 96000 |
| config/model_cards.json | `families[].context.hard` | int | 160000 |
| config/model_cards.json | `families[].facts.context.effective.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.effective.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.hard.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.hard.status` | str | assumed |
| config/model_cards.json | `families[].match[]` | str | gpt-6* |
| config/model_cards.json | `families[].source` | str | https://developers.openai.com/api/docs/guides/prompt-caching |
| config/model_cards.json | `families[].status` | str | documented |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.broken_by[]` | str | reasoning |
| config/model_cards.json | `families[].cache.broken_by[]` | str | tools |
| config/model_cards.json | `families[].cache.broken_by[]` | str | system |
| config/model_cards.json | `families[].cache.min_tokens` | int | 4096 |
| config/model_cards.json | `families[].cache.mode` | str | prefix |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.05 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | automatic |
| config/model_cards.json | `families[].cache.ttl_s` | int | 300 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.0 |
| config/model_cards.json | `families[].changes[].at` | str | 2027-01-12T00:00:00Z |
| config/model_cards.json | `families[].changes[].cache.write_factor` | float | 1.25 |
| config/model_cards.json | `families[].context.effective` | int | 64000 |
| config/model_cards.json | `families[].context.hard` | int | 200000 |
| config/model_cards.json | `families[].facts.cache.ttl_s.source` | str | no guaranteed duration before 12/01/2027, 5 min after |
| config/model_cards.json | `families[].facts.cache.ttl_s.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.effective.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.effective.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.hard.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.hard.status` | str | assumed |
| config/model_cards.json | `families[].match[]` | str | gemini-4* |
| config/model_cards.json | `families[].match[]` | str | gemini-helium |
| config/model_cards.json | `families[].match[]` | str | gemini-hydrogen |
| config/model_cards.json | `families[].source` | str | https://ai.google.dev/gemini-api/docs/caching |
| config/model_cards.json | `families[].status` | str | documented |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.broken_by[]` | str | reasoning |
| config/model_cards.json | `families[].cache.broken_by[]` | str | tools |
| config/model_cards.json | `families[].cache.broken_by[]` | str | system |
| config/model_cards.json | `families[].cache.min_tokens` | int | 4096 |
| config/model_cards.json | `families[].cache.mode` | str | prefix |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.1 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | automatic |
| config/model_cards.json | `families[].cache.ttl_s` | int | 300 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.0 |
| config/model_cards.json | `families[].context.effective` | int | 64000 |
| config/model_cards.json | `families[].context.hard` | int | 200000 |
| config/model_cards.json | `families[].facts.cache.ttl_s.source` | str | no guaranteed duration |
| config/model_cards.json | `families[].facts.cache.ttl_s.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.effective.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.effective.status` | str | assumed |
| config/model_cards.json | `families[].facts.context.hard.source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].facts.context.hard.status` | str | assumed |
| config/model_cards.json | `families[].match[]` | str | gemini-* |
| config/model_cards.json | `families[].source` | str | https://ai.google.dev/gemini-api/docs/caching |
| config/model_cards.json | `families[].status` | str | documented |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.min_tokens` | int | 1024 |
| config/model_cards.json | `families[].cache.mode` | str | prefix |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.1 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | automatic |
| config/model_cards.json | `families[].cache.ttl_s` | int | 3600 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.0 |
| config/model_cards.json | `families[].context.effective` | int | 64000 |
| config/model_cards.json | `families[].context.hard` | int | 110000 |
| config/model_cards.json | `families[].facts.cache.shared_prefix.source` | str | https://api-docs.deepseek.com/guides/kv_cache |
| config/model_cards.json | `families[].facts.cache.shared_prefix.status` | str | documented |
| config/model_cards.json | `families[].match[]` | str | deepseek* |
| config/model_cards.json | `families[].source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].status` | str | assumed |
| config/model_cards.json | `families[].at` | str | 2026-12-22 |
| config/model_cards.json | `families[].cache.min_tokens` | int | 1024 |
| config/model_cards.json | `families[].cache.mode` | str | prefix |
| config/model_cards.json | `families[].cache.read_factor` | float | 0.2 |
| config/model_cards.json | `families[].cache.shared_prefix` | str | automatic |
| config/model_cards.json | `families[].cache.ttl_s` | int | 600 |
| config/model_cards.json | `families[].cache.write_factor` | float | 1.0 |
| config/model_cards.json | `families[].context.effective` | int | 64000 |
| config/model_cards.json | `families[].context.hard` | int | 160000 |
| config/model_cards.json | `families[].match[]` | str | glm* |
| config/model_cards.json | `families[].source` | str | context/config/walter-context.toml |
| config/model_cards.json | `families[].status` | str | assumed |
| config/model_cards.json | `providers.antigravity.at` | str | 2026-12-22 |
| config/model_cards.json | `providers.antigravity.cache.min_tokens` | int | 1000000 |
| config/model_cards.json | `providers.antigravity.cache.mode` | str | none |
| config/model_cards.json | `providers.antigravity.cache.quota_read_factor` | float | 1.0 |
| config/model_cards.json | `providers.antigravity.cache.quota_write_factor` | float | 1.0 |
| config/model_cards.json | `providers.antigravity.cache.read_factor` | float | 1.0 |
| config/model_cards.json | `providers.antigravity.cache.shared_prefix` | str | none |
| config/model_cards.json | `providers.antigravity.cache.ttl_s` | int | 0 |
| config/model_cards.json | `providers.antigravity.cache.write_factor` | float | 1.0 |
| config/model_cards.json | `providers.antigravity.source` | str | gateway journal, 14 days to 22/12/2026: 0 % read on 144 calls |
| config/model_cards.json | `providers.antigravity.status` | str | measured |
| config/model_cards.json | `providers.claude-pro.at` | str | 2026-12-22 |
| config/model_cards.json | `providers.claude-pro.cache.quota_read_factor` | float | 0.05 |
| config/model_cards.json | `providers.claude-pro.cache.quota_write_factor` | float | 1.25 |
| config/model_cards.json | `providers.claude-pro.cache.ttl_1h_s` | int | 3540 |
| config/model_cards.json | `providers.claude-pro.cache.ttl_s` | int | 290 |
| config/model_cards.json | `providers.claude-pro.facts.cache.ttl_s.source` | str | 5 min documented, 10 s of margin |
| config/model_cards.json | `providers.claude-pro.facts.cache.ttl_s.status` | str | documented |
| config/model_cards.json | `providers.claude-pro.source` | str | serve/allocation.py (17/12/2026), measurement not kept |
| config/model_cards.json | `providers.claude-pro.status` | str | assumed |
| config/model_cards.json | `providers.codex.at` | str | 2026-12-22 |
| config/model_cards.json | `providers.codex.cache.quota_read_factor` | float | 0.15 |
| config/model_cards.json | `providers.codex.cache.quota_write_factor` | float | 1.0 |
| config/model_cards.json | `providers.codex.cache.shared_prefix` | str | anchor |
| config/model_cards.json | `providers.codex.cache.ttl_s` | int | 1500 |
| config/model_cards.json | `providers.codex.facts.cache.shared_prefix.source` | str | 22/12/2026, Sol and Astra: the subscription refuses markers; the same text followed by different questions = 0 %, with a fixed first exchange after it = 99 % |
| config/model_cards.json | `providers.codex.facts.cache.shared_prefix.status` | str | measured |
| config/model_cards.json | `providers.codex.facts.cache.ttl_s.source` | str | 22/12/2026, Sol: 3 641 of 3 667 tokens read again after 1500 s without any call (longer: not measured) |
| config/model_cards.json | `providers.codex.facts.cache.ttl_s.status` | str | measured |
| config/model_cards.json | `providers.codex.source` | str | serve/allocation.py (17/12/2026), measurement not kept |
| config/model_cards.json | `providers.codex.status` | str | assumed |
| config/providers.json | `_doc` | str | OpenAI-compatible providers whose live /models catalogue (with prices) is collected. The key is read at run time from the environment, else from the instance's vault (walter_router.instance.secret_value: Hermes .env, or walter-secrets declared keys) and sent as a header only. hermes_provider null = no Hermes provider: the Router runs it natively through walter-llm. |
| config/providers.json | `providers[].api` | str | https://api.nano-gpt.com/api/v1 |
| config/providers.json | `providers[].hermes_provider` | NoneType | — |
| config/providers.json | `providers[].key_env` | str | NANOGPT_API_KEY |
| config/providers.json | `providers[].models_url` | str | https://api.nano-gpt.com/api/v1/models?detailed=true |
| config/providers.json | `providers[].name` | str | NanoGPT |
| config/providers.json | `providers[].note` | str | NanoGPT inference (uncensored / abliterated models, pay per token). |
| config/providers.json | `providers[].provider` | str | nanogpt |
| config/providers.json | `providers[].unrestricted_only` | bool | true |
| config/subscriptions.json | `_doc` | str | the owner's subscriptions (declared by him), its cost price per plan x model (ModelDial, 2026-11-16) prices the subscription routes and the L1/L2/L3 proposals; `modeldial_plan` = the plan key of its ModelDial cells. Shown on the library page with two sources only: our own measurement (meters + the tokens W.Alter's runtimes really used, priced at list API rates) and SemiAnalysis' published plan values. Readings go to models.subscription_usage. |
| config/subscriptions.json | `semianalysis.date` | str | 2026-10-05 |
| config/subscriptions.json | `semianalysis.definition` | str | API-equivalent value = the plan's full monthly usage limit priced at first-party list API rates. |
| config/subscriptions.json | `semianalysis.report` | str | Anthropic Subscriptions Offer 5x+ More Value Than OpenAI |
| config/subscriptions.json | `semianalysis.url` | str | https://newsletter.semianalysis.com/p/anthropic-subscriptions-offer-5x |
| config/subscriptions.json | `semianalysis.workload_mix.cache_read` | float | 0.966 |
| config/subscriptions.json | `semianalysis.workload_mix.cache_write` | float | 0.026 |
| config/subscriptions.json | `semianalysis.workload_mix.input` | float | 0.004 |
| config/subscriptions.json | `semianalysis.workload_mix.output` | float | 0.003 |
| config/subscriptions.json | `subscriptions` | list | [] |
