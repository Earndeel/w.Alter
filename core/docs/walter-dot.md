# Porte externe Dot V4

Dot pilote sa propre boucle. La clé SSH privée existante ne lance que
walter-dot en commande forcée. Pas de tour Engine ; aucun port nouveau.

**Depuis le 13/12/2026 (Monsieur : « il devrait pas être limité », « avec les
secrets »), Dot a le même niveau que Claude Code et Codex** : tous les outils
(secrets, navigateur avec les comptes, Vault, délégation à Walter, envois…),
preset `dev` de `security/policy.json` ; un envoi au nom de Monsieur passe par
la même vérification que sur les portes de Walter, et la never-list (clés de
démarrage, `.env`, clés SSH…) s'applique à tous. `toolsets.toml` :
`[clients.dot] toolset="all"`, `module_layer="m0"`, `door="external"` (pack
Context natif, `memory_learn` attribué à Dot, ligne de journal). La porte
garde le journal complet, l'origine, la mission et les limites de taille.
Les sections « Mémoire et droits » et la limite de Logs Search ci-dessous
décrivent le **profil scellé**, conservé pour un futur agent externe
(`sealed = true`, toolset `external`, preset `external`) ; elles ne
s'appliquent plus à Dot. Retour arrière :
`/user/Lucas/backups/changes/2026-12-13-dot-niveau-dev/`.

## Appel

Une session JSONL par mission UUID, une requête à la fois. L'accès local
d'administration peut utiliser walter-dot serve --mission UUID.
L'accès forcé accepte l'UUID seul dans SSH_ORIGINAL_COMMAND.

    {"op":"list"}
    {"op":"call","name":"memory_context","arguments":{"query":"Mon besoin de contexte"}}
    {"op":"journal","stage":"start","turn_id":"<UUID>","visible_text":"Message visible"}
    {"op":"journal","stage":"end","turn_id":"<même UUID>","visible_text":"Réponse visible","decision_summary":"J'ai comparé la source originale et la fiche."}

L'appelant envoie les deux événements de tour lorsqu'il utilise Walter :
on ne capture pas automatiquement les autres conversations. Le résumé
libre est un bref compte rendu partageable, jamais un raisonnement privé.
La session valide l'ordre start/end. Les refus sont tracés avant de répondre.

## Mémoire et droits

Le profil demande les outils natifs sans rabat spécifique au nom Dot :
recall, search, Kardex, reflect, profil. L'accès ne modifie pas le plafond
du propriétaire ; secrets et données de connexion nominatives ne sont
jamais copiés tels quels par la porte. Reflect peut appeler un modèle ;
ne l'utiliser que pour une synthèse demandée avec budget autorisé.
Browse est autorisé en **recherche publique stateless**. Pas de session
authentifiée, d'extraction active ni de navigation URL directe via ce
profil sans qualification du traitement des redirections. Skill Read
reste en lecture sans restauration des entrées en réserve.

memory_context appelle le même endpoint chaud que le moteur, avec
classification native, session vérifiée, et dernier utilisateur/réponse
du tour *terminé* de cette même session. En l'absence d'un précédent
partageable, il passe un échange vide explicite (évite la relecture
implicite par le service). Le repli sur Walter Memory est marqué dégradé
si le service ne répond pas ; une réponse native dégradée n'est pas rejouée.
La portée est celle de l'instance native, pas un plafond abaissé par le pont.

Une écriture memory_learn reste attribuée au client externe. Elle exige
un fait vérifié par l'appelant et un UUID canonique encore accessible en
lecture. La preuve peut dater d'une autre mission. Le serveur valide
l'existence et la visibilité et le module Memory conserve la provenance
native. Le résultat est réutilisé en cas de requête identique dans la
même session ; pas de relance aveugle après rupture du transport.

## Journal et limites

Les tentatives et résultats sont liés par call_id dans walter_logs ;
runtime=dot et mission dans les métadonnées contrôlées. Le filtrage
récursif précède Writer : authentifiants, jetons et autres secrets sont
caviardés, sans pseudonymiser les e-mails, téléphones et handles ordinaires.
Aucune structure data/meta n'est fournie par l'appelant ; toutes les données
de contenu sont écrites en texte, donc également masquées et classées par
Writer. Les nouvelles sessions ont pour base la classe native la plus
restrictive, local_only. L'accès dépend aussi du périmètre propriétaire
existant ; cette classe ne constitue pas une ACL ni une nouvelle autorisation.

tool/result enregistre la réponse remise à Dot, pack memory_context compris,
après le même filtrage des secrets, sans tronquer le pack. native_turn_id
permet de retrouver la trace Context d'origine, que le service conserve
séparément. Le journal des messages visibles n'a plus sa limite de 12 000
caractères. La trame JSONL générale reste bornée à 512 Kio (et les appels
d'outils entrants à 16 Kio). Logs Search reste limité à la session serveur
exacte de ce client et n'exporte aucun compteur global. Consulter les corps
complets depuis Walter dans l'environnement autorisé ; ne pas les recopier
dans des rapports ou vers d'autres destinataires.
Sans journal disponible, aucun appel n'est dispatché.
Une écriture de corps long dispose d'un délai PostgreSQL borné à 20 s dans
sa propre transaction Writer. Aucun changement de délai global, et aucun
rejeu d'un outil si l'enregistrement du résultat échoue.

Vérification propriétaire sur Walter :

    walter-memory logs timeline 'dot/mcp/<UUID>' --before 0 --after 30 --max-chars 524288 --json

La sauvegarde de cette version et son ROLLBACK sous le dossier privé de
changements permettent de restaurer uniquement les fichiers modifiés.
Ne pas retirer la clé existante ni supprimer l'historique natif en revenant
à V3. Aucun redémarrage de service nécessaire pour la porte de processus.
