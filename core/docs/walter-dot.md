# Porte externe Dot V3

Dot pilote sa propre boucle. La clé SSH privée existante ne lance que
walter-dot en commande forcée. Pas de tour Engine ; aucun port nouveau.
Le client établi par le serveur est scellé par toolsets.toml + policy.json.
Le profil externe est réutilisable par configuration ; un nouvel agent
nécessite séparément son transport authentifié.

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
récursif précède Writer : champs d'authentification, jetons et identifiants
de compte sont caviardés, aucune structure data/meta fournie par l'appelant.
Les messages visibles et résumés sont eux-mêmes assainis. Writer garde
ensuite la classification Memory de chaque événement.

Le service Context conserve déjà son pack natif dans son propre journal :
la réponse memory_context réussie est liée par native_turn_id, sans
seconde copie du pack dans l'événement tool/result. Les autres résultats
sont journalisés après assainissement, dans les limites de taille. Logs Search
ne lit que la session serveur de ce client et n'exporte aucun compteur global.
Sans journal disponible, aucun appel n'est dispatché.

Vérification propriétaire sur Walter :

    walter-memory logs timeline 'dot/mcp/<UUID>' --before 0 --after 30 --json

La sauvegarde de cette version et son ROLLBACK sous le dossier privé de
changements permettent de restaurer uniquement les fichiers modifiés.
Ne pas retirer la clé existante ni supprimer l'historique natif en revenant
à V2. Aucun redémarrage de service nécessaire pour la porte de processus.
