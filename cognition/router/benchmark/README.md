# Benchmark privé du Router

**Rôle.** Dire quel modèle réussit *notre* type de travail, avec peu de questions courtes, corrigées par des programmes.
**Artificial Analysis juge l'intelligence ; ce banc ne la remesure pas** (Monsieur, 22/12/2026 : pas de doublon). Entre deux
modèles proches, on prend celui qui donne le plus de tâches, sans test. Le banc ne sert que si Artificial Analysis n'a pas
noté le modèle ou cet effort, si un modèle semble s'être dégradé (sentinelle), ou pour un travail qu'il ne couvre pas. Un
modèle déjà noté est refusé sans `--why`. La mesure de quota, elle, n'existe nulle part ailleurs : elle reste.
**Propriétaire.** Walter Router. **État.** Créé le 22/12/2026, lancé à la main (aucun timer).
**Ne fait pas.** Il ne change aucune route. Il ne juge pas la qualité d'écriture (vote à l'aveugle de Monsieur).

| Pièce | Où |
|---|---|
| Questions et réponses (privées) | `@instance/config/router/benchmark_items.json`, jamais dans le logiciel |
| Correcteurs | `graders.py` : `exact`, `fields` (JSON), `rules` (forme), `code` (bac à sable sans réseau ni fichiers) |
| Passage et enregistrement | `run.py` → `models.bench_runs` (aucun texte de question ni de réponse) |
| **Difficulté réglable** | `ladder.py` : cinq familles écrites et corrigées par programme (code à suivre, optimum, règlement à exceptions, long journal, déduction), 16 niveaux ; réussite → plus dur, échec → plus facile |
| Mesure de nos quotas | `../plan/measure.py`, mesures contrôlées dans `models.quota_runs` |
| Intelligence contre tâches par dollar | `../analysis/yield_pareto.py` |
| Ordre proposé, surplus avant remise à zéro | `../analysis/route_plan.py` |

```
walter-router measure                                   # valeur d'un point de quota, par abonnement et modèle
walter-router yield                                     # Pareto en tâches par dollar
walter-router bench gpt-6-2-sol/low@codex               # sentinelle (5 questions)
walter-router bench … --suite selection                 # toutes les questions, pour un nouveau modèle
walter-router bench … --suite ladder [--seed N]         # à quel niveau il casse (25 questions) ; même graine = mêmes questions
walter-router bench                                     # scores enregistrés et baisses
walter-router route-plan                                # proposition d'ordre, rien n'est appliqué
```

- Les appels passent par le canal de test : réserve de production sur les abonnements, budget de test sur le payant. Un
  refus ou une panne donne `answered = false`, jamais une mauvaise réponse.
- Un modèle Claude pas encore ouvert à la production se teste en l'inscrivant dans `candidate_models`
  (`@instance/config/llm/gateway.json`). `verified_models` reste la seule porte vers la production.
- Modifier une question change son empreinte : ses anciens résultats ne sont plus comparés.
- Cinq questions ne montrent qu'une nette baisse. Une seule erreur peut être un hasard : rejouer avant de conclure.
- Les planchers de niveau (`route_plan.FLOORS`) sont à l'échelle de l'indice AA v5.1 : à recaler si AA change de version.
- **Échelle (`ladder`)** : seulement dans les cas ci-dessus, jamais en boucle. Le niveau rendu est celui
  qu'il réussit une fois sur deux, avec son incertitude ; dans cette incertitude il y a égalité, et le moins gourmand
  l'emporte (`verdict.choose`). `never_failed` = familles sans aucun échec : le niveau rendu y est un minimum.
  Environ 20 questions et 50 000 jetons de sortie par réglage ; la réserve de test l'arrête d'elle-même. Elle mesure la rigueur et le raisonnement, pas le goût ni l'écriture.
