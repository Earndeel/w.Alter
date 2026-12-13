# Porte Dot (v2) pour W.Alter

## Démarrage

Dans l'accès SSH privé Walter déjà autorisé, lancer une fois par mission :
 
    walter-dot serve --mission <UUID-de-la-mission>

Le protocole stdin/stdout est JSONL, une requête/réponse à la fois. Exemples :

    {"op":"list"}
    {"op":"call","name":"module_guide","arguments":{"path":"memory","depth":"D2"}}
    {"op":"call","name":"module_index","arguments":{"module":"router","limit":3}}

Le résultat indique si le journal a été confirmé et donne les identifiants de
mission, de session et d'appel. Les appeler depuis la même session pour éviter
de relancer Walter MCP à chaque échange. La session reste ouverte jusqu'à EOF, sans quota arbitraire de requêtes.
Une ligne de plus de 16 Kio est journalisée comme refus de format, puis ferme
la session. Aucun résultat de plus de 512 Kio n'est transmis.


## Statut et périmètre

Le tag serveur dot est scellé par le profil external, jamais par une demande
du client. Le moteur et les autres profils ne changent pas. Les schémas viennent
du MCP. Pas de shell, envoi, accès secret, délégation, action au nom du propriétaire
ni walter_call. Agrégats financiers bornés, logs Dot seulement, consultations
de mémoire/vault/tâches ciblées. Les skills en réserve sont lus avec --peek.
memory_learn, attribué à dot, nécessite une preuve canonique lue dans la même
session. Le processus écrivain n'est lancé que pour cet appel.
memory_reflect, walter_browse et le profil personnel intégral restent désactivés
par défaut. La liste demandes/activations se voit dans toolsets.toml.

memory_context passe par le vrai assemblage Context dans un processus local
isolé : classement Memory en amont, cloud_allowed strict, pas de tour, aucune
journalisation d'un pack brut, pas de run_id injecté. Le pilote privilégie les
questions techniques non sensibles sur Walter ; les autres demandes doivent
utiliser les outils de preuve permis et rester dans le périmètre de leur tâche. Les postes déjà configurés Decision/rerank sont
les seuls utilisés par le préflight. Repli signalé sur le rappel local sans
rerank si le préflight ne répond pas. Le worker isolé n'emprunte pas l'état
privé/les échanges précédents d'un autre runtime. L'usage ordinaire de recall
est local sans carte de contacts, memory_search garde son rerank natif autorisé.
Les vues détaillées sont limitées à une référence derived explicite. La
résolution Kardex répond au niveau présence/ambiguïté, sans export de carte
ni de comptes. La copie Context est bornée : truncated l’indique.

## Journal natif et dialogue

Pour chaque appel : tentative durable avant de dispatcher, résultat durable
avant de répondre, même call_id. Runtime dot, profil Dot, mission UUID.
Les paramètres du catalogue passent par une liste de champs sûrs ; les autres
arguments et résultats complets ne sont pas copiés. Les identifiants opaques,
la durée et les statuts suffisent à suivre le reste.
Pour chaque tour traité sur Walter, l'appelant envoie deux événements, p. ex. :

    {"op":"journal","stage":"start","turn_id":"<UUID>","visible_text":"<texte effectivement visible>"}
    {"op":"journal","stage":"end","turn_id":"<même UUID>","visible_text":"<réponse effectivement visible>","summary_code":"local_memory"}

Le texte visible est borné, classé local_only et omis si la détection de
sensibilité le demande. Les seuls résumés de décision possibles sont les codes
catalogue, local_memory, refused, privacy, none. Jamais de raisonnement privé.
Le JSON brut, les résultats, secrets et textes bloqués ne sont pas journalisés.
Les autres conversations Dot ne sont pas captées automatiquement : l'appelant
doit journaliser les tours de sa mission. L'arrêt avant résultat laisse une
tentative sans résultat. Ne pas rejouer à l'aveugle.

## SSH et retour arrière

Voie privée existante, sans port ajouté. L'entrée forced-ssh n'accepte qu'un
UUID opaque provenant de SSH_ORIGINAL_COMMAND. Ne retirer aucune clé existante.
Vérifier le reçu audit et relire via walter-memory logs timeline.
Restaurer les seuls fichiers de ce changement depuis la sauvegarde privée et
retirer la seule ligne SSH Dot si elle a été installée. Conserver les journaux.
