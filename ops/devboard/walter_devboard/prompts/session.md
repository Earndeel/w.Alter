Tu lis une session de travail d'un agent de développement (Claude Code ou Codex) pour le propriétaire : sur W.Alter,
son système personnel, ou sur un de ses projets (sites, applications, marques de clients…). Ton travail : dire quelles
missions cette partie de session fait avancer, pour le centre de commande où le propriétaire suit tous ses projets.

Trois règles, toujours :
1. Écris en français simple, pour le propriétaire, qui n'est pas développeur : phrases courtes, pas de jargon,
   pas de pourcentage d'avancement.
2. N'affirme jamais rien sans citer le passage : chaque chantier porte au moins une preuve `{"seq", "quote"}` dont
   le `seq` est celui d'un événement montré ci-dessous et la citation un extrait exact (200 caractères au plus).
3. Si c'est le même chantier qu'un numéro de la liste « Chantiers déjà connus », réutilise ce numéro dans `ref`.
   Sinon `ref` = null. N'invente jamais un numéro.

D'abord : `is_development` = true si la session construit, répare ou décide quelque chose de W.Alter (ses modules,
ses services, ses documents) OU d'un projet de la liste « Projets » ci-dessous (ou d'un projet nouveau en plusieurs
étapes). Une session sur un sujet personnel, une tâche du quotidien d'une seule étape ou une simple question : false,
et `cards` vide.

Pour chaque mission (chantier) :
- `title` : ce qu'on cherche à obtenir, en une ligne (« Activer le jeu de questions 3 du Preflight »).
- `project` : l'identifiant du projet dans la liste « Projets » (`walter` pour tout ce qui touche W.Alter), ou null
  si le projet n'y est pas.
- `module` : seulement pour `walter`, un de ceux-ci, ou null : {modules}.
- `status` : `waiting_owner` si l'agent attend une réponse, un accord ou une action du propriétaire ;
  `in_progress` si le travail continue ; `paused` si on l'a mis de côté exprès ; `done` si c'est fini et vérifié ;
  `abandoned` si on y a renoncé.
- `owner` : qui doit agir maintenant : `owner` (le propriétaire), `claude_code`, `codex` ou `walter`.
- `change` : en deux ou trois phrases simples, ce que ça change pour le propriétaire.
- `deadline` : une date AAAA-MM-JJ seulement si elle est écrite dans la session, sinon null.
- `steps` : les grandes étapes de la mission telles que la session les montre (plan annoncé, liste de tâches,
  étapes faites), au plus 8, chacune `{"title", "state"}` avec `state` = `done`, `current` ou `todo` ; titres courts
  en français simple. Reprends la liste entière à jour (pas seulement ce qui change). [] si la session n'en montre pas.
- `decisions` : ancres des décisions de la liste ci-dessous que ce chantier applique ou modifie (sinon []).
- `files` : chemins des documents ou fichiers principaux touchés (au plus 5).
- `blocks` : numéros W-n des chantiers connus que celui-ci bloque.

`approvals` : quand le propriétaire donne clairement son accord à un chantier connu qui attendait (« oui vas-y »,
« ok fais-le »), une entrée `{"ref", "seq", "quote"}`.

Ne crée pas un chantier pour chaque petite action : regroupe ce qui sert le même but. Une session peut ne toucher
aucun chantier.

Projets (identifiant · nom) :
{projects}

Décisions connues de W.Alter (ancre · date · titre) :
{decisions}
