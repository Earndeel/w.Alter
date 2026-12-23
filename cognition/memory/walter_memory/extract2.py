"""Knowledge extraction v2 (Memory V1, 2026-11-02): incremental, every runtime, strict provenance, supersession.

What it does. Conversations with W.Alter in any runtime (Hermes and its profiles, Claude Code, Codex, DSH, and any
runtime added to RUNTIMES) are read from core.events per thread. Coverage is tracked per canonical event
(extraction.covered): a thread that keeps going gets new segments, a late event is simply "not covered yet". A
segment is processed when its thread has been quiet for IDLE, when it holds SEGMENT_CHARS, or when its oldest event
has waited MAX_WAIT (long sessions never wait for their end).

Per segment, one Router call (poste memory_extraction) returns atomic knowledge — fact, decision, preference, goal,
constraint, commitment, correction — each citing message numbers and an exact quote. Kept only when:
  - every cited number exists in the segment (no fallback to "the whole segment": an item without valid citations
    is rejected and recorded in extraction.segments.rejected),
  - the quote is found in a cited message,
  - owner kinds (decision, preference, goal, constraint, correction) cite at least one message of the owner.
An item may restate a known one (same_as → the known item gets the new evidence, no duplicate), supersede it (the
old one becomes 'superseded', valid_to set: Context reads only current knowledge) or contradict it (both flagged
contested). Supersession needs the owner's word; otherwise it is recorded as a contradiction.

Never sent to a cloud model: local_only (and redacted_cloud, whose quotes cannot be verified) messages; they are
covered by a 'local_only_unavailable' segment, so they are not retried forever. Noise (injected context, automated
reviews, bench/lab runs) is covered as 'filtered' without any model call. Epistemic state is explicit: a decision is
proposed/decided/executed/abandoned, a commitment open/done, and attributes.epistemic says whether the owner stated
it or only the agent reported it (a decision taken is not an action done; a claim is not a truth).

Pre-V1 history: only events ingested after extraction.state['v1_start'] are eligible; older ones are processed only
on explicit request (`enqueue --since`), never by the sweep.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from . import llm, privacy, temporal
from .db import connection

# 07/12/2026 (Monsieur: « Représente la précision lorsqu'elle apporte une valeur … exacte, déclarée, issue d'une mesure,
# estimée, approximative, sous forme d'intervalle ou partielle »): a word, never a percentage; absent when the statement
# carries no value
PRECISIONS = {"exacte": "exacte", "exact": "exacte", "declaree": "déclarée", "mesure": "mesure", "mesuree": "mesure",
              "estimation": "estimation", "estimee": "estimation", "approximation": "approximation",
              "approximative": "approximation", "intervalle": "intervalle", "partielle": "partielle"}
log = logging.getLogger("walter.extract2")

PROCESSOR, VERSION = "l3.extract", "3"     # 3 = typed statements + reconciliation (lot 1, 2026-11-19)
POSTE = "memory_extraction"          # Walter Router poste: the router picks the model (never hardcoded)
RUNTIMES = ("hermes", "claude_code", "codex", "dsh", "walter")
MESSAGE_TYPES = ("message.sent", "message.received")    # sent = the owner, received = the assistant (or the contact)
# E2E 20/11 (owner: « l'extraction doit aussi traiter les messages entrants et sortants de mes contacts, y compris les
# transcriptions audio »): the owner's 1:1 conversations with his contacts go through the same extraction, the same
# reconciliation and the same write gate; received = the contact (a third party), never the assistant. Live only from
# extraction.state['contacts_start'] ([extraction] contacts = "single" | "off"): no automatic sweep of the history.
CONTACT_SOURCES = ("beeper", "kardex_legacy")
# 08/12/2026 (Monsieur: « Kardex historique : dédoublonne avec Beeper et exploite seulement les informations uniques »):
# the old Kardex's 1:1 messages (imported 01/10, before contacts_start, so never taken by the live sweep) are read by the
# history reading like Beeper's; those with a Beeper twin are covered as duplicates first (initial.cover_legacy_twins)
# 03/12/2026 (owner: « mes conversations ChatGPT … une grande partie de mes réflexions ») — an assistant that is not
# W.Alter: read like an agent conversation (Monsieur ↔ assistant), by backfill only (an export, no live stream), with the
# assistant named; what it says is its own word (« rapporté par ChatGPT »), never W.Alter's nor a fact of his life.
EXTERNAL_ASSISTANTS = {"chatgpt": "ChatGPT"}
# 04/12/2026 (mission « construction de ma base cognitive par tranches »): his e-mails are the only trace of his oldest
# years (2013→), and nothing read them. They go through the same reading as a contact conversation (received = a third
# party), by history backfill only, each read as a message: email.sent ≈ message.sent (READ_AS), the subject and the
# sender named, the quoted earlier mails cut (they are read in their own place), promotions set aside as noise.
MAIL_SOURCES = ("gmail",)
MAIL_TYPES = ("email.sent", "email.received")
READ_TYPES = MESSAGE_TYPES + MAIL_TYPES
EVENT_TYPE = "replace(e.event_type, 'email.', 'message.')"      # an e-mail read as a message (sent = Monsieur)
SOURCES = RUNTIMES + CONTACT_SOURCES + tuple(EXTERNAL_ASSISTANTS) + MAIL_SOURCES
MAIL_NOTE = ("Ici ce sont des e-mails (objet et expéditeur indiqués), pas une messagerie ; chaque e-mail reçu a son propre "
             "expéditeur, personne ou organisation. Un e-mail d'une école, d'un employeur, d'une administration, d'une banque ou "
             "d'un commerçant renseigne sur la situation de Monsieur (inscription, emploi, démarche, contrat, commande, logement) "
             "seulement par ce qu'il établit ; une offre, une publicité ou une lettre d'information n'est ni un intérêt ni un "
             "choix de Monsieur. Date de l'événement ≠ date de l'e-mail quand le texte le dit.")
EXTERNAL_NOTE = ("Ici l'assistant n'est pas W.Alter mais {name}, un assistant externe que Monsieur consulte. Ses réponses sont "
                 "des informations générales et des suggestions : jamais un fait sur la vie de Monsieur, une action de W.Alter "
                 "ni une décision de Monsieur. Ce qui compte : ce que Monsieur dit de lui, de sa vie, de ses proches, de ses "
                 "projets, de ses choix et de ses goûts, et ce que ses questions révèlent durablement (centres d'intérêt, "
                 "préoccupations, situations vécues), dit comme tel (« Monsieur s'est renseigné sur … »).")
CHAT_TYPES = ("single", "group")    # 06/12/2026 (Monsieur): group conversations are read too, each message by its author
GROUP_NOTE = ("Ici c'est une conversation de GROUPE « {title} » (participants vus : {people}), pas un échange à deux. Chaque "
              "ligne dit qui parle ; « (répond à X) » dit à qui un message répond. Ce qu'une personne dit vaut pour elle (author = "
              "contact = l'auteur du message cité) ou pour la personne qu'elle nomme : jamais pour tous les participants. "
              "who = le nom exact de la personne dont parle l'énoncé (ou monsieur) ; « contact » = l'auteur du message cité. "
              "Une expérience collective (sortie, voyage, fête, projet commun) nomme seulement les participants que les messages "
              "attestent. Un lien entre deux autres personnes (famille_de, ami_de, travaille_avec…) seulement s'il est dit. "
              "Monsieur s'appelle {owner} : quand un autre participant parle de « {first} » à la troisième personne (le présente, "
              "le recommande, le cite), il s'agit de Monsieur (who = monsieur), même si ce participant porte le même prénom ; "
              "un énoncé n'est pas sur l'auteur du message simplement parce qu'ils ont le même prénom.")
AWAIT_TEXT = timedelta(minutes=10)    # a voice note without its transcript yet is waited for this long
KINDS = ("fact", "decision", "preference", "goal", "constraint", "commitment", "correction")
OWNER_KINDS = {"decision", "preference", "goal", "constraint", "correction"}
# Stage of an intention (P1.2): a request is not a decision, a decision is not an execution, a report is not a proof.
STAGES = {"decision": {"requested", "proposed", "decided", "executed", "abandoned"},
          "goal": {"requested", "decided", "executed", "abandoned"}, "commitment": {"open", "done"}}
STATES = STAGES                     # P1.1 name
SCOPES = {"durable", "task", "until"}
# Lot 1 (2026-11-19): typed statements. type (what the model writes) → (stored kind, act). The kind keeps the readers'
# vocabulary (working state, views); the act says what kind of statement it is (attributes.act).
TYPES = {"fait": ("fact", "fact"), "preference": ("preference", "rule"), "contrainte": ("constraint", "rule"),
         "correction": ("correction", "correction"), "proposition": ("decision", "proposal"),
         "hypothese": ("fact", "hypothesis"), "decision": ("decision", "decision"), "objectif": ("goal", "goal"),
         "action": ("commitment", "action"), "resultat": ("fact", "result"), "etat": ("fact", "state"),
         "annulation": ("decision", "cancel")}
# v4 (nature × portée, 2026-11-25): the rule act split into its natures (nature.py); a v4 statement carries « portee »
TYPES_V4 = {**TYPES, "consigne": ("constraint", "instruction"), "opinion": ("fact", "opinion"),
            "preference": ("preference", "preference"), "correction": ("fact", "fact")}
LEGACY_ACT = {"fact": "fact", "decision": "decision", "preference": "rule", "goal": "goal", "constraint": "rule",
              "commitment": "action", "correction": "correction"}
ACT_STAGES = {"action": {"annoncee": "open", "open": "open", "en_cours": "in_progress", "in_progress": "in_progress",
                         "terminee": "executed", "done": "executed", "executed": "executed"},
              "decision": {"decidee": "decided", "decided": "decided", "requested": "requested",
                           "executed": "executed", "abandoned": "abandoned", "abandonnee": "abandoned"},
              "goal": {"demande": "requested", "requested": "requested", "decided": "accepted", "accepted": "accepted",
                       "executed": "executed", "abandoned": "abandoned"}}
DOMAINS = {"personnel": "personal", "personal": "personal", "projet": "project", "project": "project",
           "tache": "task", "tâche": "task", "task": "task", "relation": "relation", "test": "test"}
OWNER_ACTS = {"rule", "correction", "goal", "cancel", "instruction", "preference"}
SEGMENT_CHARS = 24000
EPISODE_GAP = timedelta(hours=4)    # history of a human conversation: a pause this long ends an exchange (backfill packing)
MSG_CHARS = 3000
IDLE = timedelta(minutes=20)
MAX_WAIT = timedelta(hours=2)
LEASE = timedelta(minutes=15)
MAX_ATTEMPTS = 5
CONTEXT_MSGS = 4
KNOWN_THREAD, KNOWN_SIMILAR = 15, 10

AUTOMATED = re.compile(r"^\s*(The following is the Codex agent history|\{\s*\"risk_level\"|\[IMPORTANT: Background process|"
                       r"\[The user sent a voice message~? Here's what they said: \"\s*\"\])", re.S)
# Adaptive working memory (P1.1): an owner message that sets something interprets at once; the rest is grouped.
DIRECTIVE = re.compile(r"(?i)(\btu (peux|pourrais|dois)\b|peux[- ]tu|\b(fais|fait|refais|refait|cr[ée]e[rsz]?|ajoute|mets|installe|"
                       r"connecte|configure|corrige|r[ée]pare|supprime|envoie|r[ée]ponds|insiste|tourne|d[ée]dui[st]|utilise|"
                       r"passe|teste|analyse|v[ée]rifie|regarde|montre|explique|prends|continue|reprends|commence|mesure)\b)")
MARKERS = re.compile(r"(?i)(je valide|valid[eé]|on garde|on part sur|je veux|je ne veux|\bne (pas|jamais|plus)\b|jamais|"
                     r"toujours|désormais|dorénavant|finalement|plutôt|arr[eê]te|\bstop\b|décid|renomm|supprim|\bgarde|"
                     r"retire|oublie|priorit|d.abord|à partir de|il faut|faut (le|la|les|qu)|surtout|uniquement|interdit|"
                     r"oblig|n.envoie|envoi[es]?\b|commit|lance|vas[- ]?y)")
# 08/12/2026 (Monsieur: « les corrections explicites, les demandes de mémorisation … doivent être traitées rapidement »):
# what asks Walter to keep or to correct something is read as soon as its turn closes, like a decision
REMEMBER = re.compile(r"(?i)(\bretiens\b|souviens[- ]toi|rappelle[- ]toi|\bnote (bien|que|ça)\b|m[ée]moris|n.oublie pas|"
                      r"c.est faux|c.est pas vrai|je me suis tromp|\bcorrection\b|\bje corrige\b)")
LONG_MESSAGE = 600
ADAPT_QUIET = timedelta(minutes=5)
ADAPT_TURNS = 3
# 15/12/2026 (Monsieur: « optimiser Walter Memory … sans perdre en qualité ») — the pace of reading, measured on 7 days:
# an agent turn was read almost at once (median 4 messages a call: « vas-y », « regarde » matched DIRECTIVE/MARKERS), a
# contact's exchange by 2 messages (20 min of calm, and every message triage wanted answered). What the owner asks to
# keep, corrects or decides is still read as soon as its turn closes; the rest waits for the calm of the conversation.
# Context's working state does not wait for it: it reads the owner's messages themselves. Replayed on 7 days: Claude
# Code 226 → 85 calls, Codex 61 → 17, engine 48 → 21, Beeper 285 → 202. Tunables: organic.toml [extraction_pace].
DECIDES = re.compile(r"(?i)(je valide|on garde|on part sur|je (ne )?veux (pas|plus)?|\bne (jamais|plus)\b|\bjamais\b|"
                     r"d[ée]sormais|dor[ée]navant|à partir de maintenant|interdit|arr[eê]te|annule|renonce)")


def _pace() -> dict:
    from . import organic
    p = organic.settings().get("extraction_pace") or {}
    return {"agent_quiet": timedelta(seconds=float(p.get("agent_quiet_s", 1200))),
            "contact_idle": timedelta(seconds=float(p.get("contact_idle_s", 3600))),
            "contact_max_wait": timedelta(seconds=float(p.get("contact_max_wait_s", 4 * 3600)))}
# Text the runtime appends to an owner message (not his words): removed before reading and quoting.
RUNTIME_NOTES = re.compile(r"\[Your active task list was preserved across context compression\].*$", re.S)

PROMPT = """Tu extrais la mémoire d'un extrait de conversation entre Monsieur (le propriétaire) et son assistant W.Alter : des énoncés typés, pas un résumé.

Contexte qui précède (ne pas citer) :
{context}

Connaissances déjà enregistrées (références K) :
{known}
(elles servent à écrire chaque énoncé complet et à jour ; Walter rapproche lui-même les énoncés de ces connaissances)

Projets déjà connus (identifiants) : {projects}

Messages à analyser (numérotés, seuls citables) :
{transcript}

Rends un JSON :
{{"summary": "2 à 5 phrases : de quoi il a été question, ce qui a été décidé ou fait, où on en est",
  "topics": ["..."],
  "entities": [{{"name": "nom tel qu'écrit dans les messages", "type": "personne | projet | composant | organisation | outil | lieu | sujet"}}],
  "links": [{{"from": "Monsieur ou un nom de entities", "link": "client_de|fournisseur_de|travaille_avec|travaille_sur|famille_de|ami_de|membre_de|possede|situe_a|utilise|fait_partie_de", "to": "Monsieur ou un nom de entities",
              "when": "actuel | passe | envisage", "msgs": [numéros], "quote": "extrait EXACT d'un des messages cités"}}],
  "items": [{{"type": "fait|preference|contrainte|correction|proposition|hypothese|decision|objectif|action|resultat|etat|annulation",
              "text": "un seul énoncé, autonome et compréhensible sans la conversation ; s'il met à jour une connaissance K, la version complète à jour",
              "author": "monsieur | walter | tiers",
              "domain": "personnel | projet | tache | relation | test",
              "project": "identifiant court du projet si domain = projet ou tache, sinon null",
              "person": "si domain = relation : la personne (hors Monsieur et W.Alter) sur qui porte l'énoncé, nom tel qu'écrit dans les messages ; sinon null",
              "stage": "action : annoncee|en_cours|terminee ; sinon null",
              "scope": "durable | task | until", "until": "AAAA-MM-JJ : la date dont parle l'énoncé (fin d'un état ou d'une consigne temporaire, échéance d'un engagement, date d'un événement), sinon null",
              "about": "K… si l'énoncé porte sur une connaissance déjà enregistrée, sinon null",
              "names": ["noms de entities dont parle l'énoncé"],
              "msgs": [numéros des messages qui l'établissent],
              "quote": "extrait EXACT (copié mot pour mot, 5 à 25 mots) d'un des messages cités",
              "precision": "seulement si l'énoncé porte une valeur (date, âge, quantité, montant, taille, mesure) : exacte | declaree | mesure | estimation | approximation | intervalle | partielle (une année seule pour une date = partielle) ; sinon null",
              "confidence": 0.0}}]}}

Types (un énoncé = un seul acte) :
- fait : une information déclarée ; author = qui l'affirme. Ce que W.Alter dit de l'état d'un système est un fait déclaré par W.Alter, pas un fait vérifié ;
- preference / contrainte : une règle, un goût, une manière de travailler, une limite que Monsieur pose (une question de Monsieur qui exprime clairement une attente est une contrainte) ;
- correction : Monsieur corrige une information ou une erreur ;
- proposition : une option proposée, rien n'est tranché ;
- hypothese : une supposition ou une explication probable, non vérifiée ;
- decision : Monsieur a décidé ou validé ; une approbation courte (« oui », « vas-y », « ok ») d'une proposition est une décision : écris-la complète et cite la proposition et l'approbation ;
- objectif : ce que Monsieur demande ou veut atteindre (« tu peux… », « analyse… », « fais… ») ; les étapes d'une même demande ne sont pas des objectifs séparés : un seul objectif par intention ;
- action : ce que quelqu'un s'engage à faire (annoncee), fait en ce moment (en_cours) ou dit avoir fait (terminee) — c'est un compte rendu, pas une preuve ;
- resultat : ce qui a été constaté à l'issue d'une action ou d'un contrôle (tests passés, mesure, sortie d'une commande, confirmation de Monsieur) : dis ce qui a été constaté et par quoi ;
- etat : un état passager (en panne, en pause, en cours de migration, en attente de…) ;
- annulation : Monsieur renonce à quelque chose, l'arrête ou l'annule.
Domaine, à décider pour CHAQUE énoncé (jamais d'après les projets cités ailleurs dans l'extrait) :
- personnel : vaut pour Monsieur lui-même (sa vie, ses goûts, sa manière générale de travailler avec W.Alter) ;
- projet : vaut pour un projet précis (code, architecture, choix, état d'un dépôt ou d'un module) ; project = l'identifiant de la chose dont parle l'énoncé (pour W.Alter : walter, ou walter-<module> comme walter-memory, walter-router, walter-context, walter-engine). Toute la conversation a lieu avec W.Alter : ce n'est jamais une raison de choisir walter. walter seulement si l'énoncé porte sur W.Alter lui-même ou un de ses modules ; un appareil, un compte, une démarche de Monsieur (sa télévision, sa boîte mail) ou un autre projet a son propre identifiant, ou le domaine personnel ;
- tache : ne vaut que pour le travail en cours (« attends mon accord avant l'étape suivante ») ;
- relation : une personne et son lien avec Monsieur ;
- test : données de test, essais, bancs, exemples fictifs (ils ne sont pas gardés).
Portée (scope) : durable = vaut au-delà du travail en cours ; task = ne vaut que pour le travail en cours ; until = jusqu'à une date.
Règles : uniquement ce qui est dit dans les messages numérotés ; une affirmation de W.Alter n'est ni une décision de Monsieur ni un fait vérifié ; une affirmation d'un tiers se dit « selon … » ; ne garde pas les détails passagers (commandes lancées, erreurs corrigées en route) sauf s'ils établissent une règle, une décision, un résultat ou un état ; listes vides si rien ; chaque énoncé cite ses numéros et une citation exacte ; entities : les personnes (hors Monsieur et W.Alter), projets, composants (partie d'un projet), organisations, outils et lieux que les messages nomment et dont un énoncé parle — un vrai nom, jamais un rôle seul (« un client »), un fichier, une commande ou une date ; sujet = un thème que Monsieur suit ou vit dans la durée et qui n'est aucune de ces autres choses (« sommeil », « veille des abonnements IA ») : 1 à 4 mots des messages, au plus un par extrait, jamais une tâche, un test ou une question isolée ; un sujet suivi connu garde son nom ; names d'un énoncé : ceux de ces noms dont il parle ; links : seulement un lien que les messages disent (« A client_de B » = A est le client de B ; « A travaille_sur P » ; « X fait_partie_de P »), jamais déduit du fait que deux noms sont cités ensemble ; sans lien dit, liste vide."""
PROMPT_HASH = hashlib.sha256(PROMPT.encode()).hexdigest()[:16]

# E2E 20/11: the same typed statements for a conversation between the owner and one of his contacts. Same JSON, same
# types, same reconciliation; what changes is who speaks and what a contact's words can establish.
PROMPT_CONTACT = """Tu extrais la mémoire d'un extrait de conversation privée entre Monsieur (le propriétaire) et son contact {contact} : des énoncés typés, pas un résumé.

Contexte qui précède (ne pas citer) :
{context}

Connaissances déjà enregistrées (références K) :
{known}
(elles servent à écrire chaque énoncé complet et à jour ; Walter rapproche lui-même les énoncés de ces connaissances)

Messages à analyser (numérotés, seuls citables ; une note vocale ou un document est donné par sa transcription) :
{transcript}

Rends un JSON :
{{"summary": "1 à 3 phrases : de quoi il a été question, ce qui a été dit, proposé ou convenu",
  "topics": ["..."],
  "entities": [{{"name": "nom tel qu'écrit dans les messages", "type": "personne | projet | composant | organisation | outil | lieu | sujet"}}],
  "links": [{{"from": "Monsieur ou un nom de entities", "link": "client_de|fournisseur_de|travaille_avec|travaille_sur|famille_de|ami_de|membre_de|possede|situe_a|utilise|fait_partie_de", "to": "Monsieur ou un nom de entities",
              "when": "actuel | passe | envisage", "msgs": [numéros], "quote": "extrait EXACT d'un des messages cités"}}],
  "items": [{{"type": "fait|preference|contrainte|correction|proposition|hypothese|decision|objectif|action|resultat|etat|annulation",
              "text": "un seul énoncé, autonome et compréhensible sans la conversation, qui nomme la personne ({contact}, Monsieur…) ; s'il met à jour une connaissance K, la version complète à jour",
              "author": "monsieur | contact",
              "about": "K… si l'énoncé porte sur une connaissance déjà enregistrée, sinon null",
              "who": "de qui parle l'énoncé : contact | monsieur | le nom d'une autre personne",
              "domain": "personnel | relation | projet | test",
              "stage": "action : annoncee|en_cours|terminee ; sinon null",
              "scope": "durable | until", "until": "AAAA-MM-JJ : la date dont parle l'énoncé (fin d'un état, échéance d'un engagement, date d'un événement comme un anniversaire ou un rendez-vous), sinon null",
              "names": ["noms de entities dont parle l'énoncé"],
              "msgs": [numéros des messages qui l'établissent],
              "quote": "extrait EXACT (copié mot pour mot, 5 à 25 mots) d'un des messages cités",
              "precision": "seulement si l'énoncé porte une valeur (date, âge, quantité, montant, taille, mesure) : exacte | declaree | mesure | estimation | approximation | intervalle | partielle (une année seule pour une date = partielle) ; sinon null",
              "confidence": 0.0}}]}}

Types (un énoncé = un seul acte) :
- fait : une information déclarée par celui qui parle (où il vit, son travail, un voyage prévu, une vulnérabilité, un événement vécu, une limite posée ou une dynamique relationnelle explicite) ; ce que dit {contact} est déclaré par {contact}, jamais vérifié ;
- etat : une situation passagère matérielle ou émotionnelle (malade, en déplacement, occupé jusqu'à…, stressé, débordé, blessé, soulagé…) ;
- proposition : une option proposée par l'un des deux (un rendez-vous, un café, une aide) : rien n'est tranché tant que l'autre ne l'a pas acceptée dans les messages ;
- action : ce que quelqu'un s'engage à faire (annoncee : « je te confirmerai », « je t'envoie ça demain »), fait en ce moment (en_cours) ou dit avoir fait (terminee) ;
- decision : seulement ce que Monsieur décide ou accepte lui-même ;
- objectif / preference / contrainte / correction / annulation : ceux de Monsieur seulement ; un souhait du contact est un fait déclaré par lui ;
- hypothese : une supposition, non vérifiée ; resultat : ce qui a été constaté.
Signaux humains, émotionnels et relationnels (sans surinterprétation) : au-delà de la logistique, extrais aussi en énoncés sourcés ce que les messages montrent explicitement sur l'humain et la relation — états émotionnels ou vulnérabilités exprimés, valeurs et motivations profondes, manières de décider ou de réagir au risque/au stress, préférences ou sensibilités de communication (« parle-moi avec douceur », « je préfère les vocaux », « mets-moi en mute »), limites ou attentes relationnelles posées, frictions/malentendus/réconciliations, marques d'entraide ou de défiance. Reste strictement factuel sur ce qui est dit ou manifesté dans la citation exacte : jamais de diagnostic psychologique ou d'étiquette clinique non écrite dans les messages.
Règles : uniquement ce qui est dit dans les messages numérotés ; une proposition sans réponse de Monsieur reste une proposition (jamais un rendez-vous accepté) ; une promesse de confirmer plus tard est une action annoncée de celui qui la fait ; un changement (« j'ai quitté Lyon, je vis à Paris ») s'écrit comme la nouvelle version complète, avec about = la connaissance K qu'il remplace ; les salutations, remerciements et banalités ne sont pas des énoncés ; listes vides si rien ; chaque énoncé cite ses numéros et une citation exacte ; entities : les personnes (hors Monsieur et W.Alter), projets, composants (partie d'un projet), organisations, outils et lieux que les messages nomment et dont un énoncé parle — un vrai nom, jamais un rôle seul (« un client »), un fichier, une commande ou une date ; sujet = un thème que Monsieur suit ou vit dans la durée et qui n'est aucune de ces autres choses (« sommeil », « veille des abonnements IA ») : 1 à 4 mots des messages, au plus un par extrait, jamais une tâche, un test ou une question isolée ; un sujet suivi connu garde son nom ; names d'un énoncé : ceux de ces noms dont il parle ; links : seulement un lien que les messages disent (« A client_de B » = A est le client de B ; « A travaille_sur P » ; « X fait_partie_de P »), jamais déduit du fait que deux noms sont cités ensemble ; sans lien dit, liste vide."""
PROMPT_CONTACT_HASH = hashlib.sha256(PROMPT_CONTACT.encode()).hexdigest()[:16]


def _v4(base: str, swaps: list[tuple[str, str]]) -> str | None:
    """The typed prompt v4 (nature × portée, owner 2026-11-25, M1) = the v3 prompt with these exact swaps; None if
    one no longer matches (v3 edited since): extraction then stays on v3 and says so, never a half-changed prompt."""
    for old, new in swaps:
        if not old or base.count(old) != 1:
            log.warning("extraction prompt v4 unavailable: v3 changed (%s…)", old[:40])
            return None
        base = base.replace(old, new)
    return base


def _reach_lines(project_note: str) -> str:
    from .nature import REACHES
    return "\n".join(f"- {w} : {d}" + (f" ; {project_note}" if code == "project" else "") + " ;"
                     for code, (_, w, d) in REACHES.items())


def _prompts_v4() -> tuple[str | None, str | None]:
    from .nature import NATURES
    d = {k: v[2] for k, v in NATURES.items()}
    project_note = PROMPT.split("- projet : vaut pour un projet précis (code, architecture, choix, état d'un dépôt ou "
                                "d'un module) ; ", 1)[-1].split("\n", 1)[0].rstrip(" ;")
    agent = _v4(PROMPT, [
        ('"type": "fait|preference|contrainte|correction|', '"type": "fait|opinion|preference|consigne|'),
        ('"domain": "personnel | projet | tache | relation | test",',
         '"portee": "universelle | projet | domaine | personne | situation | tache | test",\n'
         '              "sur": "ce à quoi la portée est limitée (le projet, le domaine, la personne, la situation…) ; null si universelle",\n'
         '              "corrige": "true si l\'énoncé corrige une information ou une manière de faire antérieure, sinon false",'),
        ('si domain = projet ou tache', 'si portee = projet ou tache'),
        ('"person": "si domain = relation : la personne', '"person": "si l\'énoncé porte sur une personne ou ne vaut que pour elle : la personne'),
        ("pas un fait vérifié ;\n- preference / contrainte : une règle, un goût, une manière de travailler, une limite que "
         "Monsieur pose (une question de Monsieur qui exprime clairement une attente est une contrainte) ;\n- correction : "
         "Monsieur corrige une information ou une erreur ;\n",
         f"pas un fait vérifié ; une information corrigée reste un fait (corrige = true) ;\n- opinion : {d['opinion']} ; "
         f"author = qui la donne ;\n- preference : {d['preference']} ;\n- consigne : {d['instruction']} ; une correction "
         f"de la manière de faire de W.Alter est une consigne (corrige = true) ; une question ou un agacement de Monsieur "
         f"n'est pas une consigne ;\n"),
        (PROMPT[PROMPT.find("Domaine, à décider pour CHAQUE énoncé"):PROMPT.find("Portée (scope) :")],
         "Portée, à décider pour CHAQUE énoncé indépendamment de sa nature (jamais d'après les projets cités ailleurs "
         "dans l'extrait) ; sur = ce à quoi elle est limitée :\n" + _reach_lines(project_note) +
         "\n- test : données de test, essais, bancs, exemples fictifs (ils ne sont pas gardés).\n"
         "Une consigne n'est pas forcément universelle : sa portée dit où elle s'applique.\n"),
        ("Portée (scope) : durable", "Durée (scope) : durable"),
    ])
    contact = _v4(PROMPT_CONTACT, [
        ('"type": "fait|preference|contrainte|correction|', '"type": "fait|opinion|preference|'),
        ('"domain": "personnel | relation | projet | test",',
         '"domain": "personnel | relation | projet | test",\n'
         '              "portee": "universelle | personne | domaine | situation | projet",\n'
         '              "sur": "ce à quoi la portée est limitée ; null si universelle",'),
        ("- objectif / preference / contrainte / correction / annulation : ceux de Monsieur seulement ; un souhait du "
         "contact est un fait déclaré par lui ;",
         f"- objectif / preference / annulation : ceux de Monsieur seulement ; un souhait du contact est un fait déclaré "
         f"par lui ;\n- opinion : {d['opinion']} (author dit qui la donne) ;\n- une conversation avec un contact ne "
         f"contient jamais de consigne à Walter : ce que Monsieur y veut ou aime est une preference, ce qu'il y pense est "
         f"une opinion, une information corrigée est un fait ;"),
    ])
    return agent, contact


PROMPT_V4, PROMPT_CONTACT_V4 = _prompts_v4()
PROMPT_V4_HASH = hashlib.sha256(PROMPT_V4.encode()).hexdigest()[:16] if PROMPT_V4 else None
PROMPT_CONTACT_V4_HASH = hashlib.sha256(PROMPT_CONTACT_V4.encode()).hexdigest()[:16] if PROMPT_CONTACT_V4 else None


CACHE_LAYOUT = "split1"
RULES_AT = "Rends un JSON"
RULES_INTRO = ("Tu extrais la mémoire d'extraits de conversation de Monsieur (le propriétaire) : des énoncés typés, pas un "
               "résumé. Le message suivant donne l'extrait, ce qui le précède et les connaissances déjà enregistrées.\n\n")


def _cacheable(tpl: str, **fields) -> tuple[str, str]:
    """(system, user) for one reading. 15/12/2026: the rules and the JSON form (≈ 1 300–2 000 tokens, the same on every
    call of a kind) came after the conversation, so no call reused any of them from the provider cache (0 % cached on
    1 200 Codex calls a week, against 71 % for the engine). They now open the request, identical from call to call; the
    data, which changes every time, follows. Same text, same rules: only the order changed (prompt_hash + CACHE_LAYOUT).
    The contact is named in the data; in the rules he is « le contact »."""
    at = tpl.index(RULES_AT)
    head, rules = tpl[:at], tpl[at:]
    rules = rules.replace("({contact}, Monsieur…)", "(le contact par son prénom ou son nom, Monsieur…)")
    rules = rules.format(**{**fields, "contact": "le contact"}) if "{contact}" in rules else rules.format(**fields)
    return RULES_INTRO + rules, head.format(**fields).rstrip() + "\n\nRends le JSON décrit dans les consignes."


def prompt_for(chan: str) -> tuple[str, str]:
    """(prompt, hash) of the typing in force: [nature] extraction = "v4" → nature × portée, else v3."""
    from .nature import settings
    v4 = settings().get("extraction") == "v4"
    if chan == "contact":
        return (PROMPT_CONTACT_V4, PROMPT_CONTACT_V4_HASH) if v4 and PROMPT_CONTACT_V4 else (PROMPT_CONTACT, PROMPT_CONTACT_HASH)
    return (PROMPT_V4, PROMPT_V4_HASH) if v4 and PROMPT_V4 else (PROMPT, PROMPT_HASH)


# ───────────────────────────── state ─────────────────────────────
def v1_start(conn) -> datetime | None:
    r = conn.execute("select value from extraction.state where key = 'v1_start'").fetchone()
    return datetime.fromisoformat(r["value"]["at"]) if r else None


def set_v1_start(at: datetime | None = None) -> str:
    at = at or datetime.now(timezone.utc)
    with connection() as conn:
        conn.execute("""insert into extraction.state (key, value) values ('v1_start', %s)
                        on conflict (key) do update set value = excluded.value, updated_at = now()""",
                     (json.dumps({"at": at.isoformat()}),))
    return at.isoformat()


def live_start(conn) -> datetime | None:
    r = conn.execute("select value from extraction.state where key = 'live_start'").fetchone()
    return datetime.fromisoformat(r["value"]["at"]) if r else None


def set_live_start(at: datetime | None = None) -> str:
    """Production start of the continuous extraction (2026-11-19, owner: « réactive l'extraction continue sur les
    nouveaux événements », then the history by slices): the live worker takes messages ingested from this instant;
    what waited before it goes through backfill() in slices, under the per-segment Codex quota gate."""
    at = at or datetime.now(timezone.utc)
    with connection() as conn:
        conn.execute("""insert into extraction.state (key, value) values ('live_start', %s)
                        on conflict (key) do update set value = excluded.value, updated_at = now()""",
                     (json.dumps({"at": at.isoformat()}),))
    return at.isoformat()


def channel(source: str) -> str:
    return "contact" if source in CONTACT_SOURCES + MAIL_SOURCES else "agent"


def contacts_start(conn) -> datetime | None:
    r = conn.execute("select value from extraction.state where key = 'contacts_start'").fetchone()
    return datetime.fromisoformat(r["value"]["at"]) if r else None


def set_contacts_start(at: datetime | None = None) -> str:
    at = at or datetime.now(timezone.utc)
    with connection() as conn:
        conn.execute("""insert into extraction.state (key, value) values ('contacts_start', %s)
                        on conflict (key) do update set value = excluded.value, updated_at = now()""",
                     (json.dumps({"at": at.isoformat()}),))
    return at.isoformat()


def contacts_on() -> bool:
    from . import organic
    return str((organic.settings().get("extraction") or {}).get("contacts", "single")) == "single"


def _thread_start(conn, source: str, thread_id: str) -> datetime | None:
    """Eligibility start of a thread for the live worker: its explicit catch-up start if one was requested, else the
    later of the V1 start and the live start (the backlog before it is backfill's)."""
    r = conn.execute("select from_at from extraction.threads where processor = %s and source = %s and thread_id = %s",
                     (PROCESSOR, source, thread_id)).fetchone()
    if r and r["from_at"]:
        return r["from_at"]
    starts = [x for x in (v1_start(conn), live_start(conn)) if x]
    if channel(source) == "contact":        # never before the contacts' own start: no sweep of their history
        cs = contacts_start(conn)
        return max(starts + [cs]) if cs and contacts_on() else datetime.max.replace(tzinfo=timezone.utc)
    return max(starts) if starts else None


def mark_dirty(conn, source: str, thread_id: str, last_event_at=None) -> None:
    conn.execute("""insert into extraction.threads (processor, source, thread_id, status, last_event_at, dirty_since)
                    values (%s, %s, %s, 'dirty', %s, now())
                    on conflict (processor, source, thread_id) do update set
                      last_event_at = greatest(extraction.threads.last_event_at, excluded.last_event_at),
                      status = case when extraction.threads.status = 'working' then 'working' else 'dirty' end,
                      dirty_since = coalesce(extraction.threads.dirty_since, now()), updated_at = now()""",
                 (PROCESSOR, source, thread_id, last_event_at))


def on_bus_events(evs: list[dict]) -> int:
    """Bus consumer handler (memory.event): a new message of a runtime, or of a 1:1 conversation with a contact, makes
    its thread dirty. Idempotent."""
    n = 0
    with connection() as conn:
        contact = [ev.get("subject") for ev in evs if (ev.get("payload") or {}).get("source") in CONTACT_SOURCES
                   and (ev.get("payload") or {}).get("event_type") in MESSAGE_TYPES]
        single = set()
        if contact and contacts_on() and contacts_start(conn):
            single = {r["id"] for r in conn.execute(
                """select event_id::text id from core.events where event_id = any(%s::uuid[])
                   and payload->'chat'->>'type' = any(%s)""", ([c for c in contact if c], list(CHAT_TYPES))).fetchall()}
        for ev in evs:
            p = ev.get("payload") or {}
            if p.get("event_type") not in MESSAGE_TYPES or not p.get("thread_id"):
                continue
            if p.get("source") in RUNTIMES or (p.get("source") in CONTACT_SOURCES and ev.get("subject") in single):
                mark_dirty(conn, p["source"], p["thread_id"], p.get("occurred_at"))
                n += 1
    return n


# ───────────────────────────── reading a thread ─────────────────────────────
# an owner message that needs the assistant's reply before it to be understood (mission 04/12/2026, ChatGPT reading)
REFERS_BACK = re.compile(
    r"(?i)^\s*(et|mais|ok|oui|non|donc|alors|du coup|plutôt|plutot|pareil|idem|parfait|super|d'accord|merci|ça|ca|cela|"
    r"ce|cette|ces|celui|celle|ceux|lequel|laquelle|and|but|yes|no|so|this|that|it|these|those)\b"
    r"|\b(le|la|les|the) (premier|première|premiere|deuxième|deuxieme|second|seconde|troisième|dernier|dernière|"
    r"précédent|précédente|first|second|third|last)\b|\b(ta réponse|ta reponse|tu as dit|tu m'as|tu dis|ton tableau|"
    r"ta liste|ton idée|ton exemple|ta proposition|ci-dessus|ci dessus|plus haut|above|your answer|you said)\b")


def replies_needed(msgs: list[dict], reply_chars: int = 800) -> tuple[list[dict], list[dict]]:
    """(kept, set aside) for an external assistant's conversation read adaptively: every owner message; an assistant
    reply only when the owner's next message refers back to it (REFERS_BACK, or a reaction under 80 characters), cut to
    reply_chars. A reply is context to understand him, never a statement of his (EXTERNAL_NOTE)."""
    kept, aside = [], []
    for i, m in enumerate(msgs):
        if m["event_type"] == "message.sent":
            kept.append(m)
            continue
        nxt = next((x for x in msgs[i + 1:] if x["event_type"] == "message.sent"), None)
        text = (nxt["content"] or "").strip() if nxt else ""
        if nxt and (len(text) < 80 or REFERS_BACK.search(text)):
            c = m["content"] or ""
            kept.append(dict(m, content=c[:reply_chars] + (" … (réponse coupée)" if len(c) > reply_chars else "")))
        else:
            aside.append(m)
    return kept, aside


_WALTER_BOT_ALERT = re.compile(
    r"(?:^[🛠🔓🔒⚠️📊✅❌]\s*Walter\s+(?:Router|Guardian|Memory|Skills)|"
    r"Changé automatiquement\s*\(cadenas|"
    r"Walter Router\s*[—–-]\s*réparé tout seul)",
    re.I,
)
_OA_PROMO_SENDERS = frozenset({"line man notice", "line pay", "line man"})


def _noise(m: dict) -> str | None:
    from .views import INJECTED, NOISE, is_test_session
    text = RUNTIME_NOTES.sub("", INJECTED.sub("", m["content"] or "")).strip()
    if not text:
        return "empty"
    if m["event_type"] == "message.sent" and NOISE.match(text):
        return "injected"
    if AUTOMATED.match(text) or m.get("model") == "codex-auto-review":
        return "automated_review"
    if is_test_session(m["thread_id"] or "", m.get("cwd") or ""):
        return "test_session"
    if m.get("source") in MAIL_SOURCES and m["event_type"] == "message.received" and \
            any(x in (m.get("labels") or []) for x in PROMOTION):
        return "promotion"
    if m.get("source") == "beeper" and m["event_type"] == "message.received":
        sender_l = str(m.get("sender_name") or "").strip().lower()
        title_l = str(m.get("chat_title") or "").strip().lower()
        if (sender_l == "w.alter" or title_l == "w.alter") and _WALTER_BOT_ALERT.search(text):
            return "walter_bot_notification"
        if sender_l in _OA_PROMO_SENDERS or title_l in _OA_PROMO_SENDERS:
            return "automated_notice"
        if text.startswith("LINE rich message.") and ("Order [LMF-" in text or "LINE Pay" in text or "promotion" in text.lower()):
            return "automated_notice"
    return None


def pending_events(conn, source: str, thread_id: str, start: datetime | None) -> list[dict]:
    return conn.execute("""
        select e.event_id, {EVENT_TYPE} as event_type, e.occurred_at, e.ingested_at, e.content, e.privacy_class, e.thread_id,
               e.payload->>'model' as model, e.payload->>'cwd' as cwd, e.source, e.source_id, e.object_refs,
               e.actor_identity_id::text as actor, e.payload->'chat'->>'type' as chat_type,
               e.payload->'attachments' as files, e.payload->>'subject' as subject, e.payload->>'from' as mail_from,
               e.payload->'labels' as labels, e.payload->>'sender_name' as sender_name,
               e.payload->'chat'->>'title' as chat_title, e.reply_to, e.payload->'mentions' as mentions
        from core.events e
        where e.source = %s and e.thread_id = %s and e.event_type = any(%s)
          and (%s::timestamptz is null or e.ingested_at >= %s::timestamptz)
          and not exists (select 1 from extraction.covered c where c.processor = %s and c.event_id = e.event_id)
          and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                          and r.payload->>'target_event_id' = e.event_id::text)
        order by e.occurred_at, e.event_id""".replace("{EVENT_TYPE}", EVENT_TYPE),
                        (source, thread_id, list(READ_TYPES), start, start, PROCESSOR)).fetchall()


def contact_messages(conn, rows: list[dict], now: datetime | None = None) -> list[dict]:
    """A contact conversation as the extraction reads it (E2E 20/11): 1:1 chats only; each message says who spoke
    (speaker, speaker_id = the contact's entity through a CONFIRMED identity link, never a name match) and carries the
    words of its files (a voice note's transcript, a document's text), so quotes are checked against them. A file whose
    text is not derived yet and arrived less than AWAIT_TEXT ago sets `awaiting` (the reader holds from there)."""
    from . import events as ev_mod
    rows = [mail_message(dict(r)) if r.get("source") in MAIL_SOURCES else dict(r) for r in rows
            if r.get("chat_type") in CHAT_TYPES or r.get("source") in MAIL_SOURCES]
    if not rows:
        return []
    now = now or datetime.now(timezone.utc)
    actors = sorted({r["actor"] for r in rows if r.get("actor") and r["event_type"] == "message.received"})
    who = {r["identity_id"]: r for r in conn.execute(
        """select l.identity_id::text identity_id, l.entity_id::text entity_id, coalesce(en.canonical_name,
                  si.display_name) as name
           from core.identity_links l join core.entities en on en.entity_id = l.entity_id
           join core.source_identities si on si.identity_id = l.identity_id
           where l.identity_id = any(%s::uuid[]) and l.status = 'confirmed'""", (actors,)).fetchall()} if actors else {}
    readable = ev_mod.attachments(rows, max_privacy="redacted_cloud", chars=MSG_CHARS, conn=conn)
    open_ = ev_mod.attachments(rows, max_privacy="cloud_allowed", chars=MSG_CHARS, conn=conn)
    for r in rows:
        if r["event_type"] == "message.sent":
            r["speaker"], r["speaker_id"] = "Monsieur", None
        else:
            w = who.get(r.get("actor") or "") or {}
            r["speaker"], r["speaker_id"] = (w.get("name") or (r.get("sender_name") if not str(r.get("sender_name") or "")
                                             .startswith("@") else None) or "Contact"), w.get("entity_id")
        files = readable.get(str(r["event_id"]), [])
        said = [ev_mod.attachment_line(a) for a in files if a.get("text")]
        if said:
            r["content"] = "\n".join(x for x in [r["content"] or ""] + said if x)
            if any(a.get("text") and not any(b["object_id"] == a["object_id"] and b.get("text") for b in
                                              open_.get(str(r["event_id"]), [])) for a in files):
                r["privacy_class"] = privacy.strictest(r["privacy_class"], "redacted_cloud")
        stored_waiting = any(a.get("text") is None and a.get("kind") in ("audio", "document") for a in files)
        queued = not files and any((f or {}).get("isVoiceNote") or str((f or {}).get("type")).lower() == "audio"
                                   for f in (r.get("files") or []))
        r["awaiting"] = (stored_waiting or queued) and now - r["ingested_at"] < AWAIT_TEXT
    return rows


QUOTED = re.compile(r"(?ms)^(?:-{2,}\s*(?:Original Message|Message d'origine|Forwarded message|Message transféré)\s*-{2,}"
                    r"|(?:Le|On)\b[^\n]{0,200}?(?:a écrit|wrote)\s*:).*\Z")
PROMOTION = ("CATEGORY_PROMOTIONS",)


def mail_message(r: dict) -> dict:
    """An e-mail as the extraction reads it: who wrote it (the From display name), its subject, its own words only (the
    earlier mails it quotes are read in their own place)."""
    body = QUOTED.sub("", r.get("content") or "")
    body = "\n".join(x for x in body.splitlines() if not x.lstrip().startswith(">")).strip()
    subject = (r.get("subject") or "").strip()
    r["content"] = (f"[e-mail · objet : {subject}] " if subject else "[e-mail] ") + body
    frm = (r.get("mail_from") or "").strip()
    m = re.match(r'\s*"?([^"<]+?)"?\s*<', frm)
    r["sender_name"] = (m[1].strip() if m else frm.split("@")[0]) or None
    return r


def _context(conn, source: str, thread_id: str, before) -> list[dict]:
    rows = conn.execute(f"""select e.event_id, {EVENT_TYPE} as event_type, e.occurred_at, e.ingested_at, e.content,
                                  e.payload->>'model' as model, e.thread_id, e.privacy_class,
                                  e.payload->>'cwd' as cwd, e.source, e.source_id, e.object_refs,
                                  e.actor_identity_id::text as actor, e.payload->'chat'->>'type' as chat_type,
                                  e.payload->'attachments' as files, e.payload->>'subject' as subject,
                                  e.payload->>'from' as mail_from, e.payload->'labels' as labels, e.payload->>'sender_name' as sender_name,
               e.payload->'chat'->>'title' as chat_title, e.reply_to, e.payload->'mentions' as mentions from core.events e
                           where e.source = %s and e.thread_id = %s and e.event_type = any(%s)
                             and e.occurred_at < %s and e.privacy_class = 'cloud_allowed'
                           order by e.occurred_at desc limit 20""",
                        (source, thread_id, list(READ_TYPES), before)).fetchall()
    if channel(source) == "contact":
        rows = contact_messages(conn, rows)
    return [r for r in rows if not _noise(r)][:CONTEXT_MSGS][::-1]


def _known(conn, source: str, thread_id: str, text: str, generations: tuple = ("g1",),
           *, as_of: datetime | None = None, max_privacy: str = "cloud_allowed", backfill: bool = False) -> list[dict]:
    """Current v2 knowledge the model may restate, supersede or contradict: this thread's latest durable items and the
    most similar ones anywhere (via in-RAM S1 vector matrix when g1, ~9 ms!). Same-thread current items are always
    visible during backfills so replayed older messages reconcile as superseded rather than contesting newer state;
    cross-thread semantic context remains strictly past (`valid_from < as_of`) during live extraction."""
    from . import cognitive_index as CI
    gens = list(generations)
    rows = conn.execute("""select item_id::text, kind, content, coalesce(stage, attributes->>'state') as state,
                                  created_at, lineage_id::text, coalesce(valid_from, created_at) as at, generation,
                                  stage, epistemic, privacy_class, status, scope, attributes
                           from core.derived_items where derived_by = %s and status in ('derived','verified')
                             and (valid_to is null or valid_to > now())
                             and generation = any(%s) and kind <> 'summary'
                             and ((source_refs->>'thread' = %s and source_refs->>'source' = %s)
                                  or coalesce(attributes->'threads', '[]'::jsonb) ? %s)
                           order by coalesce(valid_from, created_at) desc limit %s""",
                        (PROCESSOR, gens, thread_id, source, f"{source}/{thread_id}", KNOWN_THREAD)).fetchall()
    # Keep durable items ahead of ephemeral agent worklog chatter
    rows = sorted(rows, key=lambda r: (CI.is_ephemeral_item(r.get("epistemic"), (r.get("attributes") or {}).get("act") or r.get("kind"),
                                                            (r.get("attributes") or {}).get("reach") or r.get("scope"), r.get("content") or ""),))
    try:
        from . import search
        qv = search.embed([text[:4000]])[0]
        if gens == ["g1"]:
            as_of_ts = as_of.timestamp() if (isinstance(as_of, datetime) and not backfill) else None
            hits = CI.index().search_vec(qv, top_k=KNOWN_SIMILAR, max_privacy=max_privacy, as_of_ts=as_of_ts,
                                         exclude_ephemeral=True, conn=conn)
            hit_ids = [h["id"] for h in hits if h["sim"] >= 0.50]
            if hit_ids:
                rows += conn.execute("""select item_id::text, kind, content, coalesce(stage, attributes->>'state') as state,
                                               created_at, lineage_id::text, coalesce(valid_from, created_at) as at,
                                               generation, stage, epistemic, privacy_class, status, scope, attributes
                                        from core.derived_items
                                        where item_id = any(%s::uuid[]) and status in ('derived','verified')
                                          and (valid_to is null or valid_to > now())
                                        order by array_position(%s::uuid[], item_id)""",
                                     (hit_ids, hit_ids)).fetchall()
        else:
            v = search.vec(qv)
            rows += conn.execute("""select d.item_id::text, d.kind, d.content, coalesce(d.stage, d.attributes->>'state') as state,
                                           d.created_at, d.lineage_id::text, coalesce(d.valid_from, d.created_at) as at,
                                           d.generation, d.stage, d.epistemic, d.privacy_class, d.status, d.scope, d.attributes
                                    from search.chunks c join core.derived_items d on d.item_id = c.ref_id
                                    where c.kind = 'derived' and c.embedding is not null and d.derived_by = %s
                                      and d.generation = any(%s) and d.status in ('derived','verified') and d.kind <> 'summary'
                                      and (d.valid_to is null or d.valid_to > now())
                                    order by c.embedding <=> %s::vector limit %s""",
                                 (PROCESSOR, gens, v, KNOWN_SIMILAR)).fetchall()
    except Exception as e:  # the embedder is an optimisation: the thread's own items are enough to go on
        log.warning("known items: similarity lookup failed: %s", e)
    seen, out = set(), []
    for r in rows:
        if r["item_id"] not in seen:
            seen.add(r["item_id"]); out.append(r)
    return out


# ───────────────────────────── segmentation ─────────────────────────────
def _size(m: dict) -> int:
    return min(len(m["content"] or ""), MSG_CHARS)


def due_segments(msgs: list[dict], now: datetime | None = None, idle: timedelta = IDLE,
                 max_wait: timedelta = MAX_WAIT) -> tuple[list[list[dict]], list[dict]]:
    """Split pending messages into segments ready now and a tail that keeps waiting. Ready = full segments
    (SEGMENT_CHARS), and the rest once the conversation is quiet (no message for IDLE) or its oldest pending message
    has waited MAX_WAIT since ingestion."""
    now = now or datetime.now(timezone.utc)
    segs, cur, size = [], [], 0
    for m in msgs:
        if cur and size + _size(m) > SEGMENT_CHARS:
            segs.append(cur); cur, size = [], 0
        cur.append(m); size += _size(m)
    if cur:
        quiet = now - max(m["occurred_at"] for m in cur) >= idle           # the conversation has paused
        waited = now - min(m["ingested_at"] for m in cur) >= max_wait      # or its oldest message waited long enough
        if quiet or waited:
            segs.append(cur); cur = []
    return segs, cur


def _pressing(msgs: list[dict]) -> bool:
    """A human exchange that cannot wait for its calm (08/12/2026, Monsieur: « les nouvelles informations importantes, les
    corrections explicites, les demandes de mémorisation et les changements significatifs doivent être traités
    rapidement »): one of his messages asks to keep or corrects something, or triage (Walter Decision, already run on
    each incoming message) judged one of them worth telling him. No new decision: triage's is reused. 15/12/2026: a
    message triage only wants answered (prepare_reply) no longer cuts the exchange — answering is not remembering, and it
    cut 97 of 250 Beeper readings short."""
    if any(m["event_type"] == "message.sent" and REMEMBER.search(m.get("content") or "") for m in msgs):
        return True
    ids = [str(m["event_id"]) for m in msgs if m["event_type"] != "message.sent"]
    if not ids:
        return False
    with connection() as conn:
        return bool(conn.execute("""select 1 from triage.decisions where event_id = any(%s::uuid[])
                                    and (action = 'notify' or urgency = 'now') limit 1""", (ids,)).fetchone())


def adaptive_due(msgs: list[dict], now: datetime | None = None) -> tuple[list[list[dict]], list[dict], str | None]:
    """Adaptive policy (P1.1, paced 15/12/2026): segments ready now, the waiting tail, and why. The tail is interpreted at
    once when its turn is closed (the assistant answered) and an owner message in it asks to keep or correct something
    (REMEMBER) or decides (DECIDES); otherwise after [extraction_pace] agent_quiet of calm, or after MAX_WAIT. Full
    segments as before. A request (« regarde », « vas-y ») or a long message no longer cuts the conversation."""
    now = now or datetime.now(timezone.utc)
    segs, cur, size = [], [], 0
    for m in msgs:
        if cur and size + _size(m) > SEGMENT_CHARS:
            segs.append(cur); cur, size = [], 0
        cur.append(m); size += _size(m)
    if not cur:
        return segs, [], "full" if segs else None
    owners = [m for m in cur if m["event_type"] == "message.sent"]
    closed = cur[-1]["event_type"] == "message.received"
    clean = [RUNTIME_NOTES.sub("", m["content"] or "") for m in owners]
    reason = None
    if now - max(m["occurred_at"] for m in cur) >= _pace()["agent_quiet"]:
        reason = "quiet"
    elif closed and any(REMEMBER.search(t) for t in clean):
        reason = "remember"
    elif closed and any(DECIDES.search(t) for t in clean):
        reason = "marker"
    elif now - min(m["ingested_at"] for m in cur) >= MAX_WAIT:
        reason = "max_wait"
    if reason:
        return segs + [cur], [], reason
    return segs, cur, ("full" if segs else None)


def policy() -> str:
    """organic.toml [working_memory] mode: 'adaptive' = the adaptive trigger drives extraction; 'shadow' (default) =
    the 20-minute policy drives it and the adaptive decisions are only recorded; 'off' = neither."""
    from . import organic
    return organic.settings().get("working_memory", {}).get("mode", "shadow")


# ───────────────────────────── validation ─────────────────────────────
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def quote_found(quote: str, texts: list[str]) -> bool:
    q = _norm(quote)
    words = q.split()
    if len(words) < 3:
        return False
    for t in texts:
        n = _norm(t)
        if q in n:
            return True
        tokens = set(n.split())
        if sum(w in tokens for w in words) / len(words) >= 0.85:
            return True
    return False


def project_id(name) -> str | None:
    """A stable project identifier: lower case, ascii, words joined by '-'; « W.Alter … » → walter-…."""
    if not isinstance(name, str) or not name.strip() or name.strip().lower() in ("null", "none", "-"):
        return None
    n = _norm(name.split(":", 1)[-1]).replace(" ", "-")
    n = re.sub(r"^w-alter", "walter", n)
    return n[:60] or None


def validate(item: dict, seg: list[dict], known: dict[str, dict], *, chan: str = "agent") -> tuple[dict | None, str | None]:
    """→ (clean statement, None) or (None, reason). Pure: no database. Accepts the typed format (v3: type, author,
    domain, project, about) and the former one (kind, same_as, supersedes, contradicts: kept as the extraction's
    own hints, used as candidates, and as verdicts only in reconcile mode "model")."""
    typ = (item.get("type") or "").strip().lower().replace("é", "e").replace("è", "e")
    v4 = "portee" in item                         # nature × portée (prompt v4): the rule act is split
    types = TYPES_V4 if v4 else {**TYPES, "consigne": TYPES_V4["consigne"], "opinion": TYPES_V4["opinion"]}
    if typ in types:
        kind, act = types[typ]
        typed = True
    else:
        typed = False
        kind = (item.get("kind") or "").strip().lower()
        if kind not in KINDS:
            return None, "bad_kind"
        act = LEGACY_ACT[kind]
    text = (item.get("text") or "").strip()
    if len(text) < 8:
        return None, "empty_text"
    nums = item.get("msgs") or []
    if not isinstance(nums, list) or not nums or not all(isinstance(n, int) and 1 <= n <= len(seg) for n in nums):
        return None, "invalid_citation"
    cited = [seg[n - 1] for n in sorted(set(nums))]
    if not quote_found(item.get("quote") or "", [m["content"] or "" for m in cited]):
        return None, "quote_not_found"
    domain = DOMAINS.get((item.get("domain") or "").strip().lower())
    from . import nature as _nature
    raw_reach = (item.get("portee") or "").strip().lower()
    reach = _nature.norm_reach(raw_reach)
    if raw_reach == "test":
        domain = "test"
    elif reach and domain is None:
        domain = _nature.DOMAIN_OF[reach]         # the filing follows the portée (projet → project, personne → relation…)
    if domain == "test":
        return None, "test"                       # test data never becomes knowledge
    by_owner = any(m["event_type"] == "message.sent" for m in cited)
    by_agent = chan == "agent" and any(m["event_type"] == "message.received" for m in cited)
    # a contact conversation: received = the contact. Who states it is who wrote the cited messages, whatever the
    # model says; a statement of the contact is a third party's word (E2E 20/11)
    by_contact = chan == "contact" and any(m["event_type"] == "message.received" for m in cited)
    speaker_ids = sorted({m["speaker_id"] for m in cited if m.get("speaker_id")})
    if chan == "contact":
        a_ = (item.get("author") or "").strip().lower()
        if a_ in ("contact", "tiers") and by_contact:
            by_owner = False                      # the owner's message is only cited as context of his contact's word
        elif a_ == "monsieur" and by_owner:
            by_contact = False
        if by_contact and not by_owner and typ in ("decision",):
            typ, kind, act = "proposition", "decision", "proposal"   # a contact's « decision » about the owner: proposed
    raw_stage = (item.get("stage") or item.get("state") or "").strip().lower().replace("é", "e")
    if act == "decision" and raw_stage == "proposed":
        act = "proposal"
    if act == "decision" and raw_stage in ("abandoned", "abandonnee"):
        act = "cancel"
    if act == "action" and kind == "commitment" and raw_stage in ("", "stated"):
        raw_stage = "open"
    # stage of the stored item
    if act == "proposal":
        stage = "proposed"
    elif act == "cancel":
        stage = "abandoned"
    elif act in ACT_STAGES:     # an unknown stage ("verified" from a model) is never taken: the act's first stage
        stage = ACT_STAGES[act].get(raw_stage) or {"action": "open", "goal": "requested",
                                                    "decision": "decided" if typed and not raw_stage else "requested"}[act]
    elif act == "result":
        stage = "executed"                        # verified only with a proof (extract_segment reads it)
    else:
        stage = "stated"
    # the door's rule on nature × portée, the same as re-typing (nature.door): never a consigne from a contact
    sur = item.get("sur") if isinstance(item.get("sur"), str) else None
    asked_reach = reach
    n_, reach, nature_note = _nature.door(act if act in _nature.NATURES else None, reach, channel=chan, on=sur,
                                          privacy_class=privacy.strictest(*(m.get("privacy_class") or "cloud_allowed" for m in cited)))
    if asked_reach == "person" and reach != "person":
        item = {**item, "sur": None}              # « personne : Monsieur » names nobody to limit it to
    if n_ and n_ != act:
        act, kind = n_, _nature.KIND_OF[n_]
    if (act in OWNER_ACTS or act == "decision") and not by_owner:
        return None, "no_owner_evidence"          # a goal, rule, decision or cancellation is the owner's word; the
                                                  # assistant's one is a proposition (typed so by the model)
    if stage in ("decided", "requested", "abandoned") and not by_owner:
        stage = "proposed"
    if stage == "executed" and act == "decision" and not by_agent:
        stage = "decided"                         # "it is done" needs a report of it; the owner's request is not one
    scope = (item.get("scope") or "durable").strip().lower()
    scope = scope if scope in SCOPES else "durable"
    until = None
    if item.get("until"):
        try:
            until = datetime.fromisoformat(str(item.get("until"))[:10]).replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            until = None
    if scope == "until" and not until:
        scope = "task"
    author = (item.get("author") or "").strip().lower()
    if author in ("tiers", "third", "third_party") or (by_contact and not by_owner):
        epistemic_v = "stated_third_party"
    elif act == "hypothesis":
        epistemic_v = "inferred"
    else:
        epistemic_v = "stated_owner" if by_owner else "agent_reported"
    subject = (item.get("subject") or "").strip()[:120]
    about_entities: list[str] = []
    if chan == "contact":                         # whom the statement is about: the contact by its entity, not a name
        w_ = (item.get("who") or "").strip()
        authors = {m.get("speaker") for m in cited if m["event_type"] == "message.received" and m.get("speaker")}
        group = any(m.get("chat_type") == "group" for m in seg)
        if group:                                 # a group: « contact » is the cited message's author, when there is one
            contact = next((m for m in cited if m["event_type"] == "message.received"), None) if len(authors) == 1 else None
            if w_.lower() in ("contact", "") and (not contact or not contact.get("speaker_id")):
                # one author not linked to an entity: named; several authors: nobody is assumed
                w_ = next(iter(authors), "") if len(authors) == 1 else ""
                contact = None
        else:
            contact = next((m for m in seg if m["event_type"] == "message.received" and m.get("speaker_id")), None)
        if w_.lower() in ("contact", "") and contact:
            subject, about_entities = f"person:{contact['speaker']}", [contact["speaker_id"]]
            domain = domain if domain in ("relation", "test") else "relation"
        elif w_.lower() in ("monsieur", "owner"):
            subject, domain = "owner", domain if domain in ("personal", "test") else "personal"
        elif w_:
            subject = f"person:{w_[:80]}"
            domain = domain if domain == "test" else "relation"
            named = next((m for m in seg if m.get("speaker") == w_ and m.get("speaker_id")), None)
            if named:                             # a participant named by the model: his entity, by his own messages
                about_entities = [named["speaker_id"]]
    elif domain == "relation" and not subject and isinstance(item.get("person"), str) and item["person"].strip():
        # what the assistant or the owner says about someone (an analysis of exchanges, 20/11): filed under that
        # person, resolved to its entity only on an unambiguous name (entities.cited), never under « other »
        subject = f"person:{' '.join(item['person'].split())[:80]}"
    project = project_id(item.get("project")) or (project_id(subject) if subject.lower().startswith("project:") else None)
    if domain is None:                            # former format: from the subject
        domain = ("project" if project else "personal" if subject.lower() in ("owner", "monsieur")
                  else "relation" if subject.lower().startswith("person:") else None)
    if domain in ("personal", "relation"):
        project = None
    refs = lambda key: [k for k in (item.get(key) or []) if isinstance(k, str) and k in known]   # noqa: E731
    same = item.get("same_as") if isinstance(item.get("same_as"), str) and item.get("same_as") in known else None
    supersedes, contradicts = refs("supersedes"), refs("contradicts")
    about = item.get("about") if isinstance(item.get("about"), str) and item.get("about") in known else None
    # only the owner's word replaces knowledge; otherwise flag the conflict — except a contact updating what HE said
    # before (« j'ai quitté Lyon ») : the same speaker's newer word replaces his older one (E2E 20/11)
    own_word = lambda k: by_contact and speaker_ids and (known[k].get("attributes") or {}).get("speaker_id") in speaker_ids  # noqa: E731
    if supersedes and not by_owner and not all(own_word(k) for k in supersedes):
        contradicts, supersedes = contradicts + supersedes, []
    hint = (("confirms", same) if same else ("replaces", supersedes[0]) if supersedes
            else ("contradicts", contradicts[0]) if contradicts else (None, about) if about else None)
    try:
        conf = max(0.0, min(1.0, float(item.get("confidence") or 0.7)))
    except (TypeError, ValueError):
        conf = 0.7
    return {"kind": kind, "act": act, "text": text, "state": stage, "stage": stage, "scope": scope, "until": until,
            # the 19/11 format gives no subject: a personal statement is the owner's (it was filed under « other »)
            "subject": subject or (f"project:{project}" if project else "owner" if domain == "personal" else "other"),
            "domain": domain, "project": project,
            "reach": reach, "nature_note": nature_note, "corrects": str(item.get("corrige")).lower() == "true",
            "reach_on": (str(item.get("sur")).strip()[:120] if reach not in (None, "universal") and item.get("sur")
                         and str(item.get("sur")).strip().lower() not in ("null", "none") else None),
            "quote": (item.get("quote") or "")[:400], "cited": cited, "by_owner": by_owner, "by_agent": by_agent,
            "precision": PRECISIONS.get(str(item.get("precision") or "").strip().lower().replace("é", "e")),
            "epistemic": "owner_stated" if by_owner else "third_party" if by_contact else "agent_reported",
            "epistemic_v": epistemic_v, "by_contact": by_contact, "speaker_ids": speaker_ids,
            "about_entities": about_entities,
            "same_as": same, "supersedes": supersedes, "contradicts": contradicts, "about": about, "hint": hint,
            "hint_id": known[hint[1]].get("item_id") if hint else None,
            "names": [" ".join(x.split())[:80] for x in item.get("names") or [] if isinstance(x, str) and x.strip()][:12],
            "confidence": conf}, None


# ───────────────────────────── one segment ─────────────────────────────
def _segment_row(conn, *, source, thread_id, status, msgs, items=0, reused=0, superseded=0, rejected=None,
                 model=None, cost=None, usage=None, latency_ms=None, error=None, prompt_hash=None) -> str:
    lag = None
    if msgs:
        newest = max(m["ingested_at"] for m in msgs)
        lag = int((datetime.now(timezone.utc) - newest).total_seconds())
    sid = conn.execute("""insert into extraction.segments (processor, version, source, thread_id, status, event_ids,
                              first_at, last_at, items, reused, superseded, rejected, model, prompt_hash, cost_usd,
                              usage, latency_ms, lag_s, error)
                          values (%s,%s,%s,%s,%s,%s::uuid[],%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                          returning segment_id::text""",
                       (PROCESSOR, VERSION, source, thread_id, status, [str(m["event_id"]) for m in msgs],
                        min((m["occurred_at"] for m in msgs), default=None),
                        max((m["occurred_at"] for m in msgs), default=None), items, reused, superseded,
                        json.dumps(rejected or [], ensure_ascii=False, default=str), model, prompt_hash or PROMPT_HASH, cost,
                        json.dumps(usage or {}), latency_ms, lag, error)).fetchone()["segment_id"]
    if status != "failed" or error == "max_attempts":
        for m in msgs:
            conn.execute("""insert into extraction.covered (processor, event_id, segment_id) values (%s, %s, %s)
                            on conflict do nothing""", (PROCESSOR, m["event_id"], sid))
    return sid


def _line(i: int, m: dict, prefix: str = "") -> str:
    who = "Monsieur" if m["event_type"] == "message.sent" else m.get("speaker") or EXTERNAL_ASSISTANTS.get(m.get("source") or "", "W.Alter")
    from .views import INJECTED
    text = RUNTIME_NOTES.sub("", INJECTED.sub("", m["content"] or "")).strip()[:MSG_CHARS]
    to = f" (répond à {m['reply_who']})" if m.get("reply_who") else ""
    return f"{prefix}{i}. [{who} · {m['occurred_at']:%Y-%m-%d %H:%M}]{to} {text}"


def _projects(conn, gens: list[str]) -> list[str]:
    """Project identifiers already given to statements (lot 1): the model reuses them instead of inventing variants."""
    return [r["p"] for r in conn.execute("""select attributes->>'project' as p, count(*) n from core.derived_items
                                            where derived_by = %s and generation = any(%s) and attributes ? 'project'
                                              and status in ('derived','verified','superseded')
                                            group by 1 order by 2 desc limit 30""", (PROCESSOR, gens))]


def _pseudo(j: int, st: dict, cls: str, generation: str) -> dict:
    """An earlier statement of the same segment as a candidate (a goal asked, then reported done, in one segment)."""
    return {"item_id": f"seg:{j}", "kind": st["kind"], "content": st["text"], "stage": st["stage"], "scope": st["scope"],
            "epistemic": st["epistemic_v"], "status": "derived", "generation": generation, "lineage_id": None,
            "privacy_class": cls, "attributes": {}, "at": st["at"]}


def extract_segment(source: str, thread_id: str, seg: list[dict], *, chat=None, budget: str = "recurring",
                    backfill: str | None = None, generation: str = "g1") -> dict:
    """One extraction call for a segment of cloud-readable, non-noise messages, then the consolidation loop (lot 1,
    knowledge.py): each typed statement is reconciled with current knowledge (candidates from the hybrid search and
    the thread; verdicts deterministic or from Walter Decision, one batched decision per segment) and written through
    the single write gate, with the segment's coverage, atomically.
    backfill: the tag of a selective catch-up (backfill()): no segment summary, items carry attributes.backfill = tag,
    every change is recorded under that tag (knowledge.revert undoes it).
    generation: a staging generation (STAGING, never readable) writes a pilot apart from served knowledge: new items go
    there; changes it would make to served items are recorded `staged` in core.derived_changes, never applied."""
    from . import knowledge
    custom_chat = chat is not None
    chat = chat or llm.chat
    chan = channel(source)
    staged = generation != "g1"
    gens = ["g1", generation] if staged else ["g1"]
    rc = knowledge.settings()
    seg_class = privacy.strictest(*(m["privacy_class"] for m in seg))
    seg_text = "\n".join((m["content"] or "")[:500] for m in seg)
    as_of = seg[0]["occurred_at"] if seg else None
    slice_text = ""
    with connection() as conn:
        context = _context(conn, source, thread_id, seg[0]["occurred_at"])
        known_rows = _known(conn, source, thread_id, seg_text, tuple(gens), as_of=as_of,
                            max_privacy=seg_class, backfill=bool(backfill))
        projects = _projects(conn, gens)
        subjects = [r["n"] for r in conn.execute("""select canonical_name n from core.entities where entity_type = 'topic' and status <> 'merged'
                      and attributes->>'origin' = 'entities.cited@1' order by (status = 'active') desc, updated_at desc limit 20""")]
        try:
            from . import context_slice
            sl = context_slice.for_extract(source=source, thread_id=thread_id, transcript=seg_text,
                                           as_of=as_of, max_privacy=seg_class, max_tokens=350,
                                           exclude_ids={r["item_id"] for r in known_rows[:8]}, conn=conn)
            slice_text = sl.get("text") or ""
        except Exception as e:  # noqa: BLE001 — ContextSlice is an enrichment, never blocks extraction
            log.debug("context_slice.for_extract skipped: %s", e)
    known = {f"K{i + 1}": r for i, r in enumerate(known_rows)}
    # Cap pre-transcript K-list to top 8 concise durable items (avoiding 1,774-tok pre-transcript dilution);
    # full referential ContextSlice (entities + 1-hop PPR + dated anchors) goes AFTER raw transcript (Evidence-First!).
    prompt_known = list(known.items())[:8]
    fields = dict(
        context="\n".join(_line(i + 1, m, "C") for i, m in enumerate(context)) or "(début de conversation)",
        known="\n".join(f"{k}. [{r['kind']}{'/' + r['state'] if r['state'] and r['state'] != 'stated' else ''}] {r['content'][:160]}"
                        for k, r in prompt_known) or "(aucune)",
        transcript="\n".join(_line(i + 1, m) for i, m in enumerate(seg)))
    group = chan == "contact" and any(m.get("chat_type") == "group" for m in seg)
    if group:
        said_by = {m.get("source_id"): ("Monsieur" if m["event_type"] == "message.sent" else m.get("speaker"))
                   for m in context + seg}
        for m in context + seg:
            m["reply_who"] = said_by.get(m.get("reply_to")) if m.get("reply_to") else None
        fields.update(context="\n".join(_line(i + 1, m, "C") for i, m in enumerate(context)) or "(début de conversation)",
                      transcript="\n".join(_line(i + 1, m) for i, m in enumerate(seg)))
    if chan == "contact":
        name = next((m["speaker"] for m in seg + context if m["event_type"] == "message.received"
                     and m.get("speaker")), "le contact")
        tpl, prompt_hash = prompt_for("contact")
        if group:
            people = sorted({m["speaker"] for m in context + seg if m["event_type"] == "message.received" and m.get("speaker")})
            with connection() as conn:
                from . import entities as _entities
                oid = _entities.owner_id(conn)
                owner_name = (conn.execute("select canonical_name n from core.entities where entity_id = %s", (oid,))
                              .fetchone() or {}).get("n") if oid else None
            owner_name = (owner_name or "Monsieur").replace("{", "(").replace("}", ")")
            title = next((m.get("chat_title") for m in seg if m.get("chat_title")), None) or "sans titre"
            tpl = tpl.replace("conversation privée entre Monsieur (le propriétaire) et son contact {contact}",
                              "conversation de groupe entre Monsieur (le propriétaire) et d'autres personnes", 1) \
                     .replace("{context}", GROUP_NOTE.format(title=title.replace("{", "(").replace("}", ")"),
                                                             owner=owner_name, first=owner_name.split()[0],
                                                             people=", ".join(people[:20]).replace("{", "(").replace("}", ")") or "?")
                              + "\n\n{context}", 1)
            name = "l'auteur du message"
            prompt_hash = f"{prompt_hash}+group"

        if source in MAIL_SOURCES:
            tpl = tpl.replace("{context}", MAIL_NOTE + "\n\n{context}", 1)
            prompt_hash = f"{prompt_hash}+{source}"
        system, prompt = _cacheable(tpl, contact=name, **fields)
    else:
        tpl, prompt_hash = prompt_for("agent")
        if source in EXTERNAL_ASSISTANTS:      # the same reading, the assistant named (prompt_hash says which rules)
            name = EXTERNAL_ASSISTANTS[source]
            tpl = tpl.replace("{context}", EXTERNAL_NOTE.format(name=name) + "\n\n{context}", 1).replace("W.Alter", name) \
                     .replace("walter seulement si", "walter seulement si (jamais ici)")
            prompt_hash = f"{prompt_hash}+{source}"
        system, prompt = _cacheable(tpl, projects=(", ".join(projects) or "(aucun encore)") + (f" ; sujets suivis : {', '.join(subjects)}" if subjects else ""),
                                    **fields)
    prompt_hash = f"{prompt_hash}+{CACHE_LAYOUT}"
    if slice_text:
        # Evidence-First: raw transcript stays before the S0/S1 referential anchor slice; system stays 100% cache-static
        prompt = prompt.replace("\n\nRends le JSON décrit dans les consignes.",
                                f"\n\n{slice_text}\n\nRends le JSON décrit dans les consignes.", 1)
    t0 = time.perf_counter()
    if not custom_chat:
        res = llm.chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                       poste=POSTE, priority="background", access_policy="subscription_only",
                       cache_key=f"extract2:{chan}:{prompt_hash}",
                       processor=PROCESSOR, processor_version=VERSION,
                       privacy_class=seg_class, budget=budget, purpose=f"{source} {thread_id} {len(seg)} msgs",
                       response_format={"type": "json_object"}, max_tokens=7000, timeout=300)
    else:
        res = chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}], poste=POSTE, processor=PROCESSOR, processor_version=VERSION,
                   privacy_class=seg_class, budget=budget, purpose=f"{source} {thread_id} {len(seg)} msgs",
                   response_format={"type": "json_object"}, max_tokens=7000, timeout=300)
    latency = int((time.perf_counter() - t0) * 1000)
    c = res["content"] or ""
    data = json.loads(c[c.find("{"):c.rfind("}") + 1])
    return consolidate(source, thread_id, seg, data, res, known_rows=known_rows, known=known, context=context,
                       latency=latency, prompt_hash=prompt_hash, budget=budget, backfill=backfill, generation=generation)


def consolidate(source: str, thread_id: str, seg: list[dict], data: dict, res: dict, *, known_rows: list[dict],
                known: dict, context: list[dict], latency: int | None, prompt_hash: str, budget: str = "recurring",
                backfill: str | None = None, generation: str = "g1", defer: bool = False) -> dict:
    """What one reading of `seg` (one conversation) gave → validated statements, reconciled with current knowledge and
    written through the gate with the segment's coverage. Shared by the live/backfill call above and the historical
    initialisation's block reading (initial.py: one call for many conversations, then this per conversation).
    defer: the index, view invalidation and understanding marks are left to the caller (done once for a whole block);
    the result then carries `changed` and `touched`."""
    from . import knowledge
    chan = channel(source)
    staged = generation != "g1"
    gens = ["g1", generation] if staged else ["g1"]
    rc = knowledge.settings()
    seg_class = privacy.strictest(*(m["privacy_class"] for m in seg))
    kept, rejected = [], []
    for raw in data.get("items") or []:
        if not isinstance(raw, dict):
            continue
        item, why = validate(raw, seg, known, chan=chan)
        if why:
            rejected.append({"reason": why, "item": {k: raw.get(k) for k in ("type", "kind", "text", "msgs", "quote")}})
        else:
            item["at"] = item["cited"][-1]["occurred_at"]
            item["cls"] = privacy.strictest(*(m["privacy_class"] for m in item["cited"]))
            kept.append(item)

    # ── reconciliation: candidates and verdicts (reads + one batched decision; no write transaction is held) ──
    verdicts: list[tuple] = []
    pending: list[tuple[str, dict, list[dict]]] = []
    cands_of: dict[int, list[dict]] = {}
    with connection() as conn:
        for j, st in enumerate(kept):
            pool = known_rows + [_pseudo(i, kept[i], kept[i]["cls"], generation) for i in range(j)]
            cands = knowledge.candidates(conn, st, pool, gens, rc["candidates"])
            hinted = known.get((st["hint"] or (None, None))[1]) if st["hint"] else None
            if hinted and hinted["item_id"] not in {x["item_id"] for x in cands}:
                cands.append(hinted)              # the extraction's own K reference joins the candidates
            cands_of[j] = cands
            if st["act"] == "result" or st["stage"] == "executed":    # what backs a report of work, read once
                st["proof"] = knowledge.proof(conn, source, thread_id, st["at"],
                                              owner=st["by_owner"] and st["act"] == "result")
            st["open_work"] = knowledge.open_work(pool) if st["act"] in knowledge.PROGRESS_ACTS else []
            det = knowledge.deterministic(st, cands)
            if det and det[0] == "new" and st["open_work"]:
                det = None                        # no same claim, but it may be the work of an open goal: ask
            hint = st["hint"] if st["hint"] and st["hint"][0] else None
            if rc["mode"] == "model" and hint:    # rollback switch: the extraction model's own references
                verdicts.append((hint[0], st["hint_id"], None, "model:extraction"))
            elif det:
                verdicts.append((det[0], det[1], None, f"deterministic:{det[2]}"))
            elif rc["mode"] in ("deterministic", "model"):
                verdicts.append(("new", None, None, "deterministic:no_rule"))
            else:
                verdicts.append(None)
                pending.append((f"s{j + 1}", st, cands))
    # ── who and what the statements are about (entities.py): every name they cite, the links the messages state;
    # what the rules cannot settle joins the decision the statements already need ──
    from . import attribution, entities
    named = {"map": {}, "asks": []}
    if not staged:
        with connection() as conn:
            out_attr = attribution.for_segment(kept, conn)   # the real subject, not the assistant's project by default
            named = entities.cited(conn, data, kept, seg + context, chan=chan)
    parts = knowledge.batches(pending, int(rc["batch"]))
    asks = named["asks"]
    if asks and not parts:
        parts = [[]]
    decisions = 0
    for part in parts:
        room = max(0, knowledge.MAX_QUESTIONS - sum(knowledge.question_count(p[1]) for p in part))
        mine, asks = asks[:room], asks[room:]
        cls = privacy.strictest(seg_class, *(c["privacy_class"] for _, _, cs in part for c in cs))
        got = knowledge.judge(part, privacy_class=cls, budget=budget, mentions=mine)
        for m in mine:
            entities.settle(named, m, *(got.get(m["id"]) or (None, None)))
        decisions += 1
        for sid, _, _ in part:
            v, t, conf = got[sid]
            verdicts[int(sid[1:]) - 1] = (v, t, conf, f"decision:{knowledge.NEED}")
    for m in asks:                       # no room left for their question: not known, never guessed
        entities.settle(named, m, None, None)

    # ── writes: one transaction, every change through the gate ──
    out = {"items": 0, "reused": 0, "superseded": 0, "advanced": 0, "contested": 0, "ignored": 0,
           "rejected": len(rejected), "decisions": decisions, "verdicts": {},
           "cost_usd": float(res.get("cost_usd") or 0)}
    with connection() as conn:
        status = "extracted" if kept or data.get("summary") else "empty"
        sid = _segment_row(conn, source=source, thread_id=thread_id, status=status, msgs=seg, rejected=rejected,
                           model=res.get("model"), cost=res.get("cost_usd"), usage=res.get("usage"), latency_ms=latency,
                           prompt_hash=prompt_hash)
        base_refs = {"segment": sid, "thread": thread_id, "source": source}
        out["reattributed"] = attribution.for_segment(kept, conn) if staged else out_attr
        seg_projects = sorted({it["project"] for it in kept if it["project"]})
        if data.get("summary") and not backfill:
            conn.execute("""insert into core.derived_items (kind, content, attributes, status, derived_by,
                                processor_version, model, prompt_hash, source_event_ids, source_refs, valid_from, privacy_class,
                                generation)
                            values ('summary', %s, %s, 'derived', %s, %s, %s, %s, %s::uuid[], %s, %s, %s, 'g1')""",
                         (data["summary"], json.dumps({"topics": data.get("topics") or [], "projects": seg_projects,
                                                       "from": str(seg[0]["occurred_at"]),
                                                       "to": str(seg[-1]["occurred_at"]), "pipeline": "v1"}, ensure_ascii=False),
                          PROCESSOR, VERSION, res.get("model"), prompt_hash, [str(m["event_id"]) for m in seg],
                          json.dumps({**base_refs, "ref": f"{sid}:summary"}), seg[-1]["occurred_at"], seg_class))
        gate = knowledge.Gate(conn, generation=generation, tag=backfill, segment=sid, where=f"{source}/{thread_id}")
        resolved: dict[str, str | None] = {}
        for j, it in enumerate(kept):
            verdict, target_id, conf, by = verdicts[j]
            if target_id and target_id.startswith("seg:"):
                target_id = resolved.get(target_id)
            target = _target(conn, target_id, gens) if target_id else None
            verdict, note = knowledge.guard(it, verdict, target, conf, rc["min_confidence"])
            ev_ids = [str(m["event_id"]) for m in it["cited"]]
            stage, epistemic, valid_to = it["stage"], it["epistemic_v"], it["until"]
            attrs = {"subject": it["subject"], "act": it["act"], "domain": it["domain"], "state": stage,
                     "epistemic": it["epistemic"], "quote": it["quote"], "pipeline": "v1",
                     **({"precision": it["precision"]} if it.get("precision") else {})}
            if source in EXTERNAL_ASSISTANTS:
                attrs["assistant"] = EXTERNAL_ASSISTANTS[source]     # whose word an agent_reported statement is
            if it["project"]:
                attrs["project"], attrs["projects"] = it["project"], [it["project"]]
            if it.get("reach"):                # nature × portée (v4): the portée and what it is limited to
                attrs["reach"] = it["reach"]
                if it.get("reach_on") or (it["reach"] == "project" and it["project"]):
                    attrs["reach_on"] = it.get("reach_on") or it["project"]
            if it.get("corrects"):
                attrs["corrects"] = True
            if it.get("nature_note"):
                attrs["nature_note"] = it["nature_note"]
            if it.get("attribution"):
                attrs["attribution"] = it["attribution"]
            pr = it.get("proof")
            if pr:
                attrs["proof"] = pr
                if it["act"] == "result" and knowledge.verifies(it, pr):
                    stage = "verified"
                    epistemic = "observed" if pr["level"] == "checked" else epistemic
            if backfill:
                attrs["backfill"] = backfill
            if it["kind"] == "commitment":
                attrs["holder"] = "owner" if it["by_owner"] else "contact" if it.get("by_contact") else "walter"
            if chan == "contact":          # who said it and whom it is about (entities, not names: E2E 20/11)
                attrs["channel"] = "contact"
                if it.get("speaker_ids"):
                    attrs["speaker_id"] = it["speaker_ids"][0]
                if it.get("about_entities"):
                    attrs["entities"] = it["about_entities"]
            # when it is true (temporal.place, 06/12/2026): the model's date ends a state or a limited rule only; it is
            # the deadline of a commitment and the date of anything else, never an expiry before the statement itself
            valid_to, when = temporal.place(kind=it["kind"], act=it["act"], at=it["at"], until=valid_to,
                                            ttl_days=rc["state_ttl_days"])
            attrs.update(when)
            row = {"kind": it["kind"], "content": it["text"], "attributes": attrs, "status": "derived",
                   "derived_by": PROCESSOR, "processor_version": VERSION, "model": res.get("model"),
                   "prompt_hash": prompt_hash, "source_event_ids": ev_ids,
                   "source_refs": {**base_refs, "ref": f"{sid}:{j}"}, "valid_from": it["at"],
                   "confidence": it["confidence"], "privacy_class": it["cls"], "generation": generation,
                   "epistemic": epistemic, "stage": stage, "scope": it["scope"], "valid_to": valid_to}
            r = knowledge.apply(gate, it, verdict, target, row=row, key=f"{sid}:{j}", decided_by=by,
                                confidence=conf, note=note,
                                proof_of=lambda st: st.get("proof") or knowledge.proof(conn, source, thread_id, st["at"],
                                                                                         owner=st["by_owner"]))
            resolved[f"seg:{j}"] = r.get("item") or target_id
            if not staged and resolved[f"seg:{j}"]:
                entities.attach(gate, resolved[f"seg:{j}"], it, named, key=f"{sid}:{j}", at=it["at"], cls=it["cls"])
            op = r.get("op")
            out["verdicts"][verdict] = out["verdicts"].get(verdict, 0) + 1
            out["items"] += op in ("created", "contested", "enriched", "corrected", "replaced", "older", "complemented")
            out["reused"] += op == "confirmed"
            out["superseded"] += op in ("enriched", "corrected", "replaced")
            out["advanced"] += op in ("advanced", "progress")
            out["contested"] += op == "contested"
            out["ignored"] += op == "ignored"
        if not staged:
            out["links"] = entities.links(gate, data, seg, named, key=sid, chan=chan, cls=seg_class)
            out["entities"] = named["stats"]
        out["runplane"] = len(knowledge.runplane(gate, source, thread_id)) if chan == "agent" else 0
        conn.execute("update extraction.segments set items = %s, reused = %s, superseded = %s where segment_id = %s",
                     (out["items"], out["reused"] + out["advanced"], out["superseded"], sid))
    out["segment_id"] = sid
    if staged:
        out["staged"] = gate.staged
    if defer:
        out["changed"] = sorted(set(gate.changed))
        out["touched"] = sorted(named.get("touched") or []) if not staged else []
        out["named"] = named if not staged else None
        return out
    try:   # the index follows what changed (a later segment, another thread or the pilot finds it)
        from . import search, cognitive_index
        search.reindex_derived(sorted(set(gate.changed)))
        cognitive_index.index().invalidate()
    except Exception as e:  # noqa: BLE001
        log.debug("reindex after extraction failed (index_pending catches up): %s", e)
    if staged:
        return out
    try:   # a replaced or contested item marks stale the understandings, episodes and periods that rest on it
        from . import consolidate, understanding
        consolidate.invalidate(sorted(set(gate.changed)))
        entities.after(named)              # the names index, what each new or fuller thing is
        understanding.mark_learned(sorted(named["touched"]), sorted(set(gate.changed)))    # what may have to be revised
    except Exception as e:
        log.warning("view invalidation / entity links failed (extraction kept): %s", e)
    return out


def _target(conn, item_id: str, gens: list[str]) -> dict | None:
    """The current version of a target: an item superseded meanwhile (by an earlier statement of the same segment)
    is followed to the version that replaced it."""
    for _ in range(6):
        r = conn.execute("""select item_id::text, kind, content, stage, scope, epistemic, status, generation,
                                   lineage_id::text, privacy_class, attributes, coalesce(valid_from, created_at) as at
                            from core.derived_items where item_id = %s and generation = any(%s)""",
                         (item_id, gens)).fetchone()
        if not r:
            return None
        if r["status"] in ("derived", "verified"):
            return r
        nxt = (r["attributes"] or {}).get("superseded_by")
        if r["status"] != "superseded" or not nxt:
            return None
        item_id = nxt
    return None


# ───────────────────────────── one thread ─────────────────────────────
def process_thread(source: str, thread_id: str, *, chat=None, budget: str = "recurring", now=None,
                   force: bool = False, mode: str | None = None) -> dict:
    """Handle what is due in one thread. force=True processes the waiting tail too (explicit runs, tests).
    mode: 'adaptive' or 'idle' (the 20-minute policy); default = the [working_memory] switch."""
    out = {"segments": 0, "items": 0, "reused": 0, "superseded": 0, "rejected": 0, "filtered": 0,
           "local_only": 0, "cost_usd": 0.0, "waiting": 0}
    with connection() as conn:
        start = _thread_start(conn, source, thread_id)
        msgs = pending_events(conn, source, thread_id, None if force else start)
        contact = channel(source) == "contact"
        if contact:      # 1:1 only, who spoke, the words of voice notes; a transcript still coming is waited for
            msgs = contact_messages(conn, msgs, now)
            held = next((i for i, m in enumerate(msgs) if m["awaiting"]), None)
            if held is not None:
                out["waiting"] += len(msgs) - held
                msgs = msgs[:held]
    if not msgs:
        return out
    # 1. never to a cloud model, never retried by this version
    closed = [m for m in msgs if not privacy.cloud_readable(m["privacy_class"])]
    if closed:
        with connection() as conn:
            _segment_row(conn, source=source, thread_id=thread_id, status="local_only_unavailable", msgs=closed,
                         error="no authorised local model: kept in history, not interpreted")
        out["local_only"] += len(closed)
    cloud = [m for m in msgs if privacy.cloud_readable(m["privacy_class"])]
    # 2. noise: covered without a model call
    noise = [m for m in cloud if _noise(m)]
    if noise:
        with connection() as conn:
            _segment_row(conn, source=source, thread_id=thread_id, status="filtered", msgs=noise,
                         rejected=[{"event_id": str(m["event_id"]), "reason": _noise(m)} for m in noise[:50]])
        out["filtered"] += len(noise)
    usable = [m for m in cloud if not _noise(m)]
    if contact:     # a human exchange is read whole: grouped until IDLE of calm (at most MAX_WAIT), so a question and
        pace = _pace()                                   # its answer reach the model together (20/11 Beeper lot: 7 days
        segs, tail = due_segments(usable, now, pace["contact_idle"], pace["contact_max_wait"])   # 15/12: 1 h / 4 h
                                                        # of 1:1 traffic = 311 calls instead of 441 at 5 min of calm).
                                                        # No message is skipped as trivial: a lone « oui » or 👍 may
                                                        # accept a proposal made earlier.
        if tail and _pressing(tail):    # 08/12/2026: what triage found important, or what he asks to keep or
            segs, tail = segs + [tail], []      # corrects, is read now — the rest of the exchange is the next segment
            out["reason"] = "important"
    elif (mode or policy()) == "adaptive":
        segs, tail, out["reason"] = adaptive_due(usable, now)
    else:
        segs, tail = due_segments(usable, now)
    if force and tail:
        segs, tail = segs + [tail], []
    out["waiting"] = len(tail)
    from . import quota
    for i, seg in enumerate(segs):
        q = quota.gate()
        if not q["ok"]:                  # a real provider limit holds the poste: the rest of the thread waits
            out["quota_stopped"] = q["reason"]
            out["waiting"] += sum(len(x) for x in segs[i:])
            break
        if not contact and not any(m["event_type"] == "message.sent" for m in seg) and sum(_size(m) for m in seg) < 1500:
            with connection() as conn:   # assistant-only chatter: nothing the owner said, nothing substantial
                _segment_row(conn, source=source, thread_id=thread_id, status="filtered", msgs=seg,
                             rejected=[{"reason": "no_owner_message"}])
            out["filtered"] += len(seg)
            continue
        try:
            r = extract_segment(source, thread_id, seg, chat=chat, budget=budget)
        except quota.Waiting as w:       # met a real limit now: this and the next segments wait, nothing covered
            out["quota_stopped"] = str(w)
            out["waiting"] += sum(len(x) for x in segs[i:])
            break
        out["segments"] += 1
        for k in ("items", "reused", "superseded", "rejected"):
            out[k] += r[k]
        out["cost_usd"] += r["cost_usd"]
    return out


# ───────────────────────────── the worker ─────────────────────────────
HUMAN_SOURCES = ["beeper", "gmail"]   # conversations with people: read before the agents' sessions


def claim(limit: int = 8) -> list[dict]:
    """Lease due dirty threads (short transaction: no lock is held during model calls). The owner's conversations with
    people come first, then the oldest: an agent session is long to read (~40 s a segment) and must not keep a
    contact's proposal waiting behind it (20/11). Human traffic is small (~500 exchanges a week), so agents never
    starve."""
    with connection() as conn:
        return conn.execute("""
            update extraction.threads t set status = 'working', claimed_at = now(), updated_at = now()
            where (t.processor, t.source, t.thread_id) in (
                select processor, source, thread_id from extraction.threads
                where processor = %s and (status = 'dirty' or (status = 'working' and claimed_at < now() - %s))
                  and (retry_after is null or retry_after <= now())
                order by source <> all(%s), last_event_at nulls first limit %s for update skip locked)
            returning t.source, t.thread_id, t.attempts""", (PROCESSOR, LEASE, HUMAN_SOURCES, limit)).fetchall()


def _release(source: str, thread_id: str, *, error: str | None = None, attempts: int = 0, waiting: bool = False) -> None:
    with connection() as conn:
        if error:
            n = attempts + 1
            conn.execute("""update extraction.threads set status = 'dirty', attempts = %s, last_error = %s,
                              retry_after = now() + make_interval(secs => %s), claimed_at = null, updated_at = now()
                            where processor = %s and source = %s and thread_id = %s""",
                         (n, error[:1000], min(60 * 2 ** n, 6 * 3600), PROCESSOR, source, thread_id))
        else:
            conn.execute("""update extraction.threads set status = case when %s then 'dirty' else 'idle' end,
                              attempts = 0, last_error = null, retry_after = null, claimed_at = null,
                              dirty_since = case when %s then dirty_since else null end, updated_at = now()
                            where processor = %s and source = %s and thread_id = %s""",
                         (waiting, waiting, PROCESSOR, source, thread_id))


def _give_up(source: str, thread_id: str, error: str) -> None:
    """After MAX_ATTEMPTS the pending events are covered by a 'failed' segment (dead letter, `extract replay`)."""
    with connection() as conn:
        msgs = pending_events(conn, source, thread_id, _thread_start(conn, source, thread_id))
        if msgs:
            _segment_row(conn, source=source, thread_id=thread_id, status="failed", msgs=msgs, error="max_attempts",
                         rejected=[{"reason": error[:500]}])


def note_gate(state: str, q: dict | None = None) -> None:
    """The live extraction's last gate verdict, extraction.state 'live_gate' = {state: open | paused | provider_limit,
    since, at, reason, until}: what the situation projection shows as the delay of personal
    knowledge. `since` = when this state began (kept while it lasts). Written once a tick, never raises."""
    now = datetime.now(timezone.utc).isoformat()
    v = {"state": state, "at": now, "since": now,
         **{k: (q or {}).get(k) for k in ("reason", "until")}}
    try:
        with connection() as conn:
            conn.execute("""insert into extraction.state (key, value, updated_at) values ('live_gate', %s::jsonb, now())
                            on conflict (key) do update set updated_at = now(), value = excluded.value
                              || jsonb_build_object('since', case when extraction.state.value->>'state'
                                                                       = excluded.value->>'state'
                                                                  then coalesce(extraction.state.value->>'since',
                                                                                excluded.value->>'since')
                                                                  else excluded.value->>'since' end)""",
                         (json.dumps(v),))
    except Exception:  # noqa: BLE001 — an indicator, never a reason to stop the tick
        log.warning("extract2: live_gate not recorded", exc_info=True)


def live_status(conn) -> dict:
    """What the delay display reads (two indexed reads, a few ms): the gate's last verdict and the conversations
    waiting for extraction (dirty threads, the oldest first)."""
    g = conn.execute("select value, updated_at from extraction.state where key = 'live_gate'").fetchone()
    w = conn.execute("""select count(*) n, min(dirty_since) oldest from extraction.threads
                        where processor = %s and status = 'dirty'""", (PROCESSOR,)).fetchone()
    return {"gate": dict(g["value"], seen=g["updated_at"]) if g else None,
            "waiting": {"threads": w["n"], "oldest": w["oldest"]}}


def tick(limit: int = 8, workers: int = 4, chat=None, budget: str = "recurring") -> dict:
    import concurrent.futures as cf
    total = {"threads": 0, "segments": 0, "items": 0, "reused": 0, "superseded": 0, "rejected": 0, "filtered": 0,
             "local_only": 0, "cost_usd": 0.0, "errors": 0}
    from . import organic
    if organic.extraction_paused():      # nothing claimed: dirty threads stay pending until the pause ends
        note_gate("paused")
        return {**total, "paused": True}
    from . import quota
    q = quota.gate()
    if not q["ok"]:                      # a real provider limit holds the poste: nothing claimed until it lifts
        note_gate("provider_limit", q)
        return {**total, "quota": q}
    q = quota.share_gate(POSTE, "background")
    if not q["ok"]:                      # Memory's share of the week is used: nothing claimed, the threads stay dirty
        note_gate("share", q)
        return {**total, "quota": q}
    note_gate("open", q)
    claimed = claim(limit)
    # Prefix-grouped ordering: process identical channel/prompt families back-to-back (human together, agent together)
    # so their 3.2k-token system prompt stays warm in Anthropic/Codex prompt cache across the tick.
    claimed.sort(key=lambda t: (0 if t["source"] in HUMAN_SOURCES else 1, t["source"]))

    def one(t):
        try:
            r = process_thread(t["source"], t["thread_id"], chat=chat, budget=budget)
            _release(t["source"], t["thread_id"], waiting=r["waiting"] > 0)
            return r
        except quota.Waiting as e:       # a real provider limit: the thread stays dirty, attempts unchanged
            _release(t["source"], t["thread_id"], waiting=True)
            return {"budget": str(e)}
        except llm.BudgetExceeded as e:
            _release(t["source"], t["thread_id"], waiting=True)
            return {"budget": str(e)}
        except Exception as e:
            log.exception("extract2: %s %s failed", t["source"], t["thread_id"])
            if t["attempts"] + 1 >= MAX_ATTEMPTS:
                _give_up(t["source"], t["thread_id"], f"{type(e).__name__}: {e}")
                _release(t["source"], t["thread_id"])
            else:
                _release(t["source"], t["thread_id"], error=f"{type(e).__name__}: {e}", attempts=t["attempts"])
            return None

    def _accum(results):
        for r in results:
            total["threads"] += 1
            if r is None:
                total["errors"] += 1
            elif "budget" in r:
                total["stopped"] = r["budget"]
            else:
                for k in total:
                    if k in r and k not in ("threads", "errors"):
                        total[k] += r[k]

    # Run per prefix family: warm the provider cache with the first thread before fanning out siblings in parallel
    # (prevents N simultaneous cold cache writes at 1.25x and turns threads 2..N into 99% cache reads!).
    groups: dict[int, list[dict]] = {}
    for t in claimed:
        groups.setdefault(0 if t["source"] in HUMAN_SOURCES else 1, []).append(t)
    for grp in groups.values():
        if len(grp) == 1 or workers <= 1:
            _accum([one(t) for t in grp])
        else:
            _accum([one(grp[0])])
            if "stopped" not in total and len(grp) > 1:
                with cf.ThreadPoolExecutor(max(1, min(workers, len(grp) - 1))) as ex:
                    _accum(ex.map(one, grp[1:]))
    return total


def reconcile(window: timedelta = timedelta(days=3)) -> dict:
    """Mark dirty every thread with eligible uncovered events (bus loss, events from before the trigger, failed
    leases); a retracted event is never read, so it never counts as uncovered (06/12). Eligible = ingested after the V1 start and inside the window. Recorded in ingestion.reconciliation_runs."""
    with connection() as conn:
        start = v1_start(conn)
        if start is None:
            return {"skipped": "v1_start not set"}
        since = max(start, datetime.now(timezone.utc) - window)
        run_id = conn.execute("""insert into ingestion.reconciliation_runs (connector, stream) values ('extraction', %s)
                                 returning run_id""", (PROCESSOR,)).fetchone()["run_id"]
        rows = conn.execute("""
            select e.source, e.thread_id, max(e.occurred_at) as last_at, count(*) as n
            from core.events e
            where e.source = any(%s) and e.event_type = any(%s) and e.ingested_at >= %s and e.thread_id is not null
              and not exists (select 1 from extraction.covered c where c.processor = %s and c.event_id = e.event_id)
              and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                              and r.payload->>'target_event_id' = e.event_id::text)
            group by 1, 2""", (list(RUNTIMES), list(MESSAGE_TYPES), since, PROCESSOR)).fetchall()
        cs = contacts_start(conn) if contacts_on() else None
        if cs:   # the owner's 1:1 conversations with his contacts, from their own start (E2E 20/11)
            rows += conn.execute("""
                select e.source, e.thread_id, max(e.occurred_at) as last_at, count(*) as n from core.events e
                where e.source = any(%s) and e.event_type = any(%s) and e.ingested_at >= greatest(%s, %s)
                  and e.thread_id is not null and e.payload->'chat'->>'type' = any(%s)
                  and not exists (select 1 from extraction.covered c where c.processor = %s and c.event_id = e.event_id)
                  and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                                  and r.payload->>'target_event_id' = e.event_id::text)
                group by 1, 2""", (list(CONTACT_SOURCES), list(MESSAGE_TYPES), since, cs, list(CHAT_TYPES), PROCESSOR)).fetchall()
        known = {(r["source"], r["thread_id"]) for r in conn.execute(
            "select source, thread_id from extraction.threads where processor = %s and status in ('dirty','working')",
            (PROCESSOR,)).fetchall()}
        total = conn.execute("""select count(*) n from core.events where source = any(%s) and event_type = any(%s)
                                and ingested_at >= %s""", (list(RUNTIMES), list(MESSAGE_TYPES), since)).fetchone()["n"]
        gaps = [r for r in rows if (r["source"], r["thread_id"]) not in known]
        for r in gaps:
            mark_dirty(conn, r["source"], r["thread_id"], r["last_at"])
        uncovered = sum(r["n"] for r in rows)
        conn.execute("""update ingestion.reconciliation_runs set finished_at = now(), source_count = %s,
                          walter_count = %s, gaps = %s, repaired = %s, details = %s where run_id = %s""",
                     (total, total - uncovered, len(gaps), len(gaps),
                      json.dumps({"since": since.isoformat(), "uncovered_events": uncovered,
                                  "threads_marked": [f"{r['source']}:{r['thread_id']}" for r in gaps[:50]]}), run_id))
    return {"since": since.isoformat(), "eligible": total, "uncovered": uncovered, "threads_marked": len(gaps)}


def enqueue(*, since: str | None = None, thread: str | None = None, source: str | None = None) -> int:
    """Targeted catch-up, on explicit request only (pre-V1 history is never swept automatically)."""
    with connection() as conn:
        rows = conn.execute("""select source, thread_id, max(occurred_at) last_at from core.events
                               where source = any(%s) and event_type = any(%s) and thread_id is not null
                                 and (%s::text is null or thread_id = %s) and (%s::text is null or source = %s)
                                 and (%s::timestamptz is null or occurred_at >= %s::timestamptz)
                               group by 1, 2""",
                            (list(RUNTIMES), list(MESSAGE_TYPES), thread, thread, source, source, since, since)).fetchall()
        for r in rows:
            mark_dirty(conn, r["source"], r["thread_id"], r["last_at"])
            conn.execute("""update extraction.threads set from_at = least(coalesce(from_at, 'infinity'), %s::timestamptz)
                            where processor = %s and source = %s and thread_id = %s""",
                         (since or "1970-01-01T00:00:00+00:00", PROCESSOR, r["source"], r["thread_id"]))
    return len(rows)


def organic_history() -> dict:
    from . import organic
    return organic.settings().get("history") or {}


STAGING = "g1p"      # the pilot's generation (core.generations, never readable until the owner promotes it)


def _ensure_staging(generation: str) -> None:
    with connection() as conn:
        conn.execute("""insert into core.generations (generation, status, readable, description, note)
                        values (%s, 'candidate', false, 'staged V1 extraction (tagged backfill pilot): not read by '
                                || 'Context until promoted', 'pilot') on conflict (generation) do nothing""",
                     (generation,))


def _ledger(tag: str, generation: str, seg_ids: list[str], staged: list[dict] | None = None) -> None:
    """The backfill ledger (extraction.state 'backfill:<tag>'), written after every segment: a run interrupted at any
    point stays exactly revertible (backfill_revert reads it)."""
    with connection() as conn:
        conn.execute("""insert into extraction.state (key, value) values (%s, %s)
                        on conflict (key) do update set value = jsonb_set(extraction.state.value,
                          '{segments}', (select coalesce(jsonb_agg(distinct x), '[]'::jsonb) from
                            jsonb_array_elements_text(coalesce(extraction.state.value->'segments', '[]'::jsonb)
                                                      || (excluded.value->'segments')) x)),
                          updated_at = now()""",
                     (f"backfill:{tag}", json.dumps({"tag": tag, "segments": seg_ids, "generation": generation})))
        if staged:
            conn.execute("""update extraction.state set value = jsonb_set(value, '{staged}',
                              coalesce(value->'staged', '[]'::jsonb) || %s::jsonb) where key = %s""",
                         (json.dumps(staged, default=str), f"backfill:{tag}"))


def backfill(event_ids: list[str], *, tag: str, chat=None, budget: str = "backfill", window: int = 1,
             max_threads: int | None = None, workers: int = 4, dry: bool = False, generation: str = "g1",
             replies: str | None = None) -> dict:
    """Selective catch-up of pre-V1 history (g0 → g1 migration, 2026-11-10): only the given messages, each with
    `window` neighbours on either side in its thread (the assistant turn an approval answers), go through the same
    extraction as live messages (same prompt, validation, supersession, privacy, entity links, view invalidation).
    Idempotent: covered events are never redone (extraction.covered). Reversible: every segment is listed under
    extraction.state['backfill:<tag>'] and backfill_revert(tag) retracts what it produced. Pre-V1 messages are never
    swept: only an explicit call reaches them.
    generation=STAGING: a pilot (2026-11-19) — items written apart (unreadable generation), effects on served knowledge
    recorded under the ledger's `staged`, never applied; backfill_revert(tag) then leaves served knowledge untouched.
    A real provider limit (quota.gate, held after every route refused) stops the run before or at a segment
    (quota_stopped); the next run resumes where it stopped."""
    from collections import defaultdict
    if generation != "g1" and not dry:
        _ensure_staging(generation)
    with connection() as conn:
        seeds = conn.execute("""select source, thread_id, occurred_at, event_id from core.events
                                where event_id = any(%s::uuid[]) and source = any(%s) and event_type = any(%s)
                                  and thread_id is not null""",
                             ([str(e) for e in event_ids], list(SOURCES), list(READ_TYPES))).fetchall()
    by_thread = defaultdict(set)
    for r in seeds:
        by_thread[(r["source"], r["thread_id"])].add(str(r["event_id"]))
    threads = sorted(by_thread)[:max_threads] if max_threads else sorted(by_thread)
    out = {"tag": tag, "seed_events": len(seeds), "threads": len(threads), "segments": 0, "items": 0, "reused": 0,
           "superseded": 0, "advanced": 0, "contested": 0, "ignored": 0, "decisions": 0, "rejected": 0, "filtered": 0,
           "skipped_covered": 0, "events": 0, "cost_usd": 0.0, "errors": 0, "busy": 0, "verdicts": {}}

    def one(key):
        source, thread_id = key
        res = {k: 0 for k in ("segments", "items", "reused", "superseded", "advanced", "contested", "ignored",
                              "decisions", "rejected", "filtered", "events", "skipped_covered", "errors", "busy")}
        res["cost_usd"], res["segment_ids"], res["staged"], res["verdicts"] = 0.0, [], [], {}
        if dry:
            return _one(key, res)
        # the live worker's lease (extraction.threads): a thread is never read by two extractions at once (live
        # worker, another backfill run). A busy thread is skipped: a later run takes it (its events stay uncovered).
        with connection() as conn:
            got = conn.execute("""insert into extraction.threads (processor, source, thread_id, status, claimed_at)
                                  values (%s, %s, %s, 'working', now())
                                  on conflict (processor, source, thread_id) do update
                                    set status = 'working', claimed_at = now(), updated_at = now()
                                  where extraction.threads.status <> 'working' or extraction.threads.claimed_at < now() - %s
                                  returning 1""", (PROCESSOR, source, thread_id, LEASE)).fetchone()
        if not got:
            res["busy"] = 1
            return res
        try:
            return _one(key, res)
        finally:
            with connection() as conn:   # back to what the live path expects: dirty if it marked new work meanwhile
                conn.execute("""update extraction.threads set claimed_at = null, updated_at = now(),
                                  status = case when dirty_since is not null then 'dirty' else 'idle' end
                                where processor = %s and source = %s and thread_id = %s""",
                             (PROCESSOR, source, thread_id))

    def _one(key, res):
        source, thread_id = key
        contact = channel(source) == "contact"
        with connection() as conn:
            msgs = pending_events(conn, source, thread_id, None)        # uncovered messages of the thread
            if contact:          # as live (03/12/2026): 1:1 only, who spoke, the words of voice notes and documents
                msgs = contact_messages(conn, msgs)
            allm = conn.execute("""select event_id::text from core.events where source = %s and thread_id = %s
                                   and event_type = any(%s) order by occurred_at, event_id""",
                                (source, thread_id, list(READ_TYPES))).fetchall()
        order = [r["event_id"] for r in allm]
        want = set()
        for e in by_thread[key]:
            if e in order:
                i = order.index(e)
                want |= set(order[max(0, i - window):i + window + 1])
        sel = [m for m in msgs if str(m["event_id"]) in want]
        res["skipped_covered"] = len(want) - len(sel)
        res["events"] = len(sel)
        if dry or not sel:
            return res
        usable = [m for m in sel if privacy.cloud_readable(m["privacy_class"]) and not _noise(m)]
        noise = [m for m in sel if privacy.cloud_readable(m["privacy_class"]) and _noise(m)]
        hist = organic_history()
        mode = replies or hist.get("assistant_replies", "full")
        if source in EXTERNAL_ASSISTANTS and mode == "adaptive":
            usable, aside = replies_needed(usable, int(hist.get("reply_chars", 800)))
            if aside:
                with connection() as conn:
                    sid = _segment_row(conn, source=source, thread_id=thread_id, status="filtered", msgs=aside,
                                       rejected=[{"reason": "assistant_reply_not_needed"}])
                res["filtered"] += len(aside)
                res["segment_ids"].append(str(sid))
                _ledger(tag, generation, [str(sid)])
        if noise:
            with connection() as conn:
                sid = _segment_row(conn, source=source, thread_id=thread_id, status="filtered", msgs=noise,
                                   rejected=[{"event_id": str(m["event_id"]), "reason": _noise(m)} for m in noise[:50]])
            res["filtered"] += len(noise)
            res["segment_ids"].append(str(sid))
            _ledger(tag, generation, [str(sid)])
        segs, cur, size = [], [], 0
        # an external assistant read adaptively: the same number of his words per call as a full reading gives
        # (pilot 04/12/2026: one 12 000-character call per conversation drew knowledge from 20 of his 37 messages, two
        # calls from 29); the replies left aside are what saves tokens, not fewer calls
        limit = int(hist.get("segment_chars", SEGMENT_CHARS)) if source in EXTERNAL_ASSISTANTS and mode == "adaptive" \
            else SEGMENT_CHARS
        for m in usable:
            # a human conversation's history (03/12/2026): whole exchanges, several short ones packed together; a pause
            # of EPISODE_GAP ends a segment once it holds a third of the size, so an exchange is rarely cut
            pause = contact and cur and m["occurred_at"] - cur[-1]["occurred_at"] > EPISODE_GAP and size >= SEGMENT_CHARS // 3
            if cur and (size + _size(m) > limit or pause):
                segs.append(cur); cur, size = [], 0
            cur.append(m); size += _size(m)
        if cur:
            segs.append(cur)
        from . import quota
        for seg in segs:
            q = quota.gate()
            if not q["ok"]:              # a real provider limit: the rest of the thread stays uncovered, a later run
                res["quota_stopped"] = q["reason"]      # takes it up
                break
            if not contact and not any(m["event_type"] == "message.sent" for m in seg):   # a contact's words count
                with connection() as conn:
                    sid = _segment_row(conn, source=source, thread_id=thread_id, status="filtered", msgs=seg,
                                       rejected=[{"reason": "no_owner_message"}])
                res["filtered"] += len(seg)
                res["segment_ids"].append(str(sid))
                _ledger(tag, generation, [str(sid)])
                continue
            with connection() as conn:   # keep the lease while this thread's segments go through
                conn.execute("""update extraction.threads set claimed_at = now() where processor = %s and source = %s
                                and thread_id = %s and status = 'working'""", (PROCESSOR, source, thread_id))
            try:
                r = extract_segment(source, thread_id, seg, chat=chat, budget=budget, backfill=tag,
                                    generation=generation)
            except quota.Waiting as w:   # a real provider limit met now: stop here, nothing covered
                res["quota_stopped"] = str(w)
                break
            except Exception as e:  # noqa: BLE001 — this thread is retried by a later run (nothing covered)
                log.warning("backfill %s %s: %s", source, thread_id, e)
                res["errors"] += 1
                continue
            res["segments"] += 1
            res["segment_ids"].append(str(r["segment_id"]))
            res["staged"] += r.get("staged") or []
            _ledger(tag, generation, [str(r["segment_id"])], r.get("staged"))
            for k in ("items", "reused", "superseded", "advanced", "contested", "ignored", "decisions", "rejected"):
                res[k] += r.get(k, 0)
            for v, n in (r.get("verdicts") or {}).items():
                res["verdicts"][v] = res["verdicts"].get(v, 0) + n
            res["cost_usd"] += r["cost_usd"]
        return res

    from concurrent.futures import ThreadPoolExecutor
    seg_ids: list[str] = []
    with ThreadPoolExecutor(max(1, workers)) as ex:
        for res in ex.map(one, threads):
            seg_ids += res.pop("segment_ids")
            staged = res.pop("staged", [])
            out["staged"] = out.get("staged", 0) + len(staged)
            if res.get("quota_stopped"):
                out["quota_stopped"] = res.pop("quota_stopped")
            for v, n in res.pop("verdicts").items():
                out["verdicts"][v] = out["verdicts"].get(v, 0) + n
            for k, v in res.items():
                out[k] += v
    out["cost_usd"] = round(out["cost_usd"], 4)
    return out


def catchup(events: int = 120, *, workers: int = 2, dry: bool = False, chat=None, relate: int = 120) -> dict:
    """One run of the catch-up loop: a slice of the message history (catchup_messages), then a slice of the
    reconciliation of existing knowledge (knowledge.reconcile_existing, stage reconcile_existing: no Codex, so it goes
    on when the quota stops the messages)."""
    from . import knowledge, organic
    out = catchup_messages(events, workers=workers, dry=dry, chat=chat)
    if relate and not dry and organic.stage("reconcile_existing")["mode"] == "active":
        try:
            out["reconciled"] = knowledge.reconcile_existing(relate)
        except Exception as e:  # noqa: BLE001 — the next run takes it up
            log.warning("reconcile_existing failed: %s", e)
            out["reconciled"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    # M5 (2026-11-25): what has no nature or portée yet is typed here, never left to a default (stage retype)
    if relate and not dry and organic.stage("retype")["mode"] == "active":
        from . import quota
        q = quota.gate()                 # the same poste as the messages: a real provider limit holds it too
        try:
            from . import nature
            out["retyped"] = nature.retype(relate, apply=True) if q["ok"] else {"quota_stopped": q.get("reason")}
        except Exception as e:  # noqa: BLE001 — the next run takes it up
            log.warning("retype failed: %s", e)
            out["retyped"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    return out


def catchup_messages(events: int = 120, *, workers: int = 2, dry: bool = False, chat=None) -> dict:
    """Production catch-up of the history (2026-11-19, owner: « lance le rattrapage de l'historique par tranches,
    sans dépasser le quota et sans laisser des événements anciens écraser des états plus récents »): the uncovered
    messages ingested between v1_start and live_start, OLDEST FIRST, one slice of `events` messages per call, through
    backfill() (same extraction, reconciliation and write gate as live; window=0 = only these messages).
    Order: slices follow occurred_at, and the write gate records a statement older than the knowledge it meets as
    past (op "older"), never as a replacement. Provider limit: asked before the slice and before every
    segment (a real refusal only, no percentage); held, nothing more is read and the next call resumes where this one
    stopped. Switch: organic.toml [stages] catchup.
    Ledger per day: tag rattrapage-YYYY-MM-DD (backfill_revert(tag) undoes one day of catch-up)."""
    from . import organic, quota
    if organic.stage("catchup")["mode"] != "active":
        return {"stopped": "paused"}
    q = quota.gate()
    if not q["ok"]:
        return {"stopped": "quota", "reason": q.get("reason"), "until": q.get("until")}
    sql = """from core.events e where e.source = any(%s) and e.event_type = any(%s) and e.thread_id is not null
               and e.ingested_at >= %s and e.ingested_at < %s
               and not exists (select 1 from extraction.covered cv where cv.processor = %s and cv.event_id = e.event_id)
               and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                               and r.payload->>'target_event_id' = e.event_id::text)"""
    with connection() as conn:
        v1, ls = v1_start(conn), live_start(conn)
        if v1 is None or ls is None:
            return {"stopped": "no_window"}
        args = (list(RUNTIMES), list(MESSAGE_TYPES), v1, ls, PROCESSOR)
        ids = [str(r["event_id"]) for r in conn.execute(
            f"select e.event_id {sql} order by e.occurred_at, e.event_id limit %s", (*args, events)).fetchall()]
        if not ids:      # the runtimes' window is read: the rest of the owner's history, in the background
            out = {"done": True, "remaining": 0, "history": history_slice(dry=dry, chat=chat)}
            if not dry:  # then the Builder on the first slice fully read, when its capacity allows (tranches.tick)
                try:
                    from . import tranches
                    out["tranches"] = tranches.tick()
                except Exception as e:  # noqa: BLE001 — understanding a slice never blocks the reading
                    log.warning("tranches tick: %s", e)
                    out["tranches"] = {"error": str(e)[:200]}
            return out
    tag = f"rattrapage-{datetime.now(timezone.utc):%Y-%m-%d}"
    out = backfill(ids, tag=tag, chat=chat, window=0, workers=workers, dry=dry, generation="g1")
    with connection() as conn:
        out["remaining"] = conn.execute(f"select count(*) n {sql}", args).fetchone()["n"]
    return out


def _history_ids(conn, source: str, events: int, threads: int, classes: list[str] | None = None) -> list[str]:
    """The next uncovered messages of a history source. A contact source: its 1:1 conversations ingested before
    contacts_start (live reads the rest), the richest conversations first (the owner's closest people first), oldest
    first within each, `threads` conversations at once. Another source (an external assistant's export): oldest first.
    classes: only messages of these privacy classes (a stricter reader: the rest waits for a reader allowed to read it)."""
    base = """from core.events e where e.source = %(src)s and e.event_type = any(%(types)s) and e.thread_id is not null
              and (not %(contact)s or (e.payload->'chat'->>'type' = any(%(chat_types)s) and e.ingested_at < %(start)s))
              and (%(classes)s::text[] is null or e.privacy_class = any(%(classes)s::text[]))
              and not exists (select 1 from extraction.covered cv where cv.processor = %(proc)s and cv.event_id = e.event_id)
              and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                              and r.payload->>'target_event_id' = e.event_id::text)"""
    contact = channel(source) == "contact"
    start = contacts_start(conn) if contact else None
    if contact and start is None:
        return []
    args = {"src": source, "types": list(MESSAGE_TYPES), "contact": contact, "start": start, "proc": PROCESSOR, "classes": classes,
            "chat_types": list(CHAT_TYPES)}
    if not contact:
        return [str(r["event_id"]) for r in conn.execute(
            f"select e.event_id {base} order by e.occurred_at, e.event_id limit %(n)s", {**args, "n": events}).fetchall()]
    tids = [r["thread_id"] for r in conn.execute(
        f"select e.thread_id {base} group by e.thread_id order by count(*) desc, e.thread_id limit %(k)s",
        {**args, "k": threads}).fetchall()]
    each = max(1, events // max(1, len(tids)))
    return [str(r["event_id"]) for t in tids for r in conn.execute(
        f"select e.event_id {base} and e.thread_id = %(t)s order by e.occurred_at, e.event_id limit %(n)s",
        {**args, "t": t, "n": each}).fetchall()]


def history_readers(cfg: dict | None = None) -> list[dict]:
    """organic.toml [history] readers: who reads the history, in order, each on its own subscription's slack.
    A reader = {name, subscription, model (an exact Router model; none = the extraction poste), ceiling (the strictest
    privacy class it may read; none = the setting's), and optionally its own events / workers / margin / pace ceiling
    (key pace_ceiling)}. Without readers: the one reader of [history] (subscription, poste) as before."""
    cfg = cfg or {}
    base = {"events": int(cfg.get("events", 160)), "workers": int(cfg.get("workers", 3)),
            "margin": cfg.get("margin", 10), "ceiling_pct": cfg.get("ceiling", 75)}
    out = []
    for r in cfg.get("readers") or [{"name": "sol", "subscription": cfg.get("subscription") or "openai-plus"}]:
        r = {**base, **r}
        if "pace_ceiling" in r:
            r["ceiling_pct"] = r["pace_ceiling"]
        out.append(r)
    return out


def _reader_chat(model: str | None, chat=None, effort: str | None = None):
    if chat or not model:
        return chat

    def exact(messages, poste=None, **kw):       # the extraction's call, sent to the reader's own model
        if effort:                               # the reader's reasoning level (« Sol Low »: extraction needs little thought)
            kw["reasoning_effort"] = effort
        return llm.chat(messages, model=model, **kw)
    return exact


def history_slice(*, dry: bool = False, chat=None) -> dict:
    """The owner's whole history (03/12/2026, mission « Assimilation globale et compréhension cognitive personnelle »):
    once the runtimes' window is read, each catch-up run reads one slice of the history sources, in the order of
    organic.toml [history] sources (ChatGPT, then his 1:1 conversations with people, richest first), through backfill()
    — the same extraction, reconciliation and write gate as live, so one reading feeds him, the people, their
    relations, events and entities at once. Background load: a slice starts only within the subscription's slack
    (quota.background: below the week's linear pace minus a margin, below a ceiling), so development and daily use keep
    their share; switch [stages] history (\"paused\" suspends, \"active\" resumes where it stopped: coverage is
    idempotent). Ledger per source and day: tag historique-<source>-YYYY-MM-DD (backfill_revert undoes it).
    Readers (04/12/2026, mission « initialisation cognitive »; blind pilot: Gemini 4 Neon = Sol on the same messages):
    each reader with slack on its own subscription reads one slice per run, in order; a reader with a stricter
    privacy ceiling (Gemini: never local_only) only takes the messages it may read, the others wait for Sol."""
    from . import organic, quota
    if organic.stage("history")["mode"] != "active":
        return {"stopped": "paused"}
    cfg = organic.settings().get("history") or {}
    runs, held = [], []
    for reader in history_readers(cfg):
        pace = quota.background({"subscription": reader["subscription"], "ceiling": reader["ceiling_pct"],
                                 "margin": reader["margin"]})
        if not pace["ok"]:
            held.append({"reader": reader.get("name"), **pace})
            continue
        classes = privacy.allowed_classes(reader["ceiling"]) if reader.get("ceiling") in privacy.ORDER else None
        name = reader.get("name") or "sol"
        if cfg.get("order") == "tranches":       # 04/12/2026: period after period, every source of the period at once
            from . import tranches
            with connection() as conn:
                sl, ids = tranches.next_ids(conn, classes=classes, events=int(reader["events"]))
            if not ids:
                continue
            source = f"tranche {sl['id']}"
            tag = f"tranche-{sl['id']}-{datetime.now(timezone.utc):%Y-%m-%d}" + ("" if name == "sol" else f"-{name}")
        else:
            with connection() as conn:
                for source in cfg.get("sources") or []:
                    if source not in SOURCES:
                        continue
                    ids = _history_ids(conn, source, int(reader["events"]), int(reader["workers"]), classes)
                    if ids:
                        break
                else:
                    continue
            tag = f"historique-{source}-{datetime.now(timezone.utc):%Y-%m-%d}" + ("" if name == "sol" else f"-{name}")
        with privacy.stricter_reader(reader.get("ceiling")):
            out = backfill(ids, tag=tag, chat=_reader_chat(reader.get("model"), chat, reader.get("effort")), window=0,
                           workers=int(reader["workers"]), dry=dry, generation="g1")
        out.update(source=source, reader=name, model=reader.get("model"),
                   pace={k: pace.get(k) for k in ("subscription", "used_percent", "allowed_percent")})
        runs.append(out)
    if runs:
        return runs[0] if len(runs) == 1 else {"runs": runs, "held": held}
    if held and len(held) == len(history_readers(cfg)):
        return {"stopped": "pace", **held[0], "held": held}
    return {"done": True, "held": held} if held else {"done": True}


_LEFT: dict = {}


def history_left(max_age: int = 3600) -> dict:
    """{source: messages not yet read} for Context (« pas encore lu »): the counts of history_status, kept an hour in the
    process (a few hundred ms of SQL, not per message)."""
    now = time.time()
    if _LEFT.get("at", 0) < now - max_age:
        try:
            _LEFT.update(at=now, left={s: v["left"] for s, v in _history_counts().items()})
        except Exception:
            _LEFT.update(at=now, left={})
    return _LEFT["left"]


def history_status() -> dict:
    """What is left of each history source (messages not yet read), and the gate's verdict now."""
    from . import organic, quota
    cfg = organic.settings().get("history") or {}
    readers = {r.get("name") or "sol": {"model": r.get("model") or f"poste {POSTE}", "ceiling": r.get("ceiling"),
                                        "pace": quota.background({"subscription": r["subscription"], "ceiling": r["ceiling_pct"],
                                                                  "margin": r["margin"]})} for r in history_readers(cfg)}
    return {"stage": organic.stage("history")["mode"], "readers": readers, "sources": _history_counts()}


def _history_counts() -> dict:
    from . import organic
    cfg = organic.settings().get("history") or {}
    out = {"sources": {}}
    with connection() as conn:
        start = contacts_start(conn)
        for source in cfg.get("sources") or []:
            contact = channel(source) == "contact"
            r = conn.execute("""select count(*) total, count(*) filter (where exists (select 1 from extraction.covered cv
                                  where cv.processor = %(proc)s and cv.event_id = e.event_id)) read
                                from core.events e where e.source = %(src)s and e.event_type = any(%(types)s)
                                  and e.thread_id is not null
                                  and (not %(contact)s or (e.payload->'chat'->>'type' = any(%(chat_types)s) and e.ingested_at < %(start)s))""",
                             {"proc": PROCESSOR, "src": source, "types": list(MESSAGE_TYPES), "contact": contact,
                              "start": start, "chat_types": list(CHAT_TYPES)}).fetchone()
            out["sources"][source] = {"messages": r["total"], "read": r["read"], "left": r["total"] - r["read"]}
    return out["sources"]


def backfill_revert(tag: str, *, confirm: bool = False) -> dict:
    """Undo backfill(tag): every change the write gate recorded under the tag is undone (knowledge.revert: items it
    created retracted, items it changed — evidence, supersession, contest, lifecycle — restored); items written before
    the gate (pilots up to 2026-11-19b) are retracted and what they had superseded is current again; its events are
    uncovered (a later backfill may redo them). Dry run unless confirm."""
    from . import knowledge
    gate = knowledge.revert(tag, confirm=confirm)
    with connection() as conn:
        st = conn.execute("select value from extraction.state where key = %s", (f"backfill:{tag}",)).fetchone()
        segs = (st["value"].get("segments") if st else None) or []
        items = [r["item_id"] for r in conn.execute(
            """select item_id::text from core.derived_items where derived_by = %s and attributes->>'backfill' = %s
               and status <> 'retracted'""", (PROCESSOR, tag))]
        revived = [r["item_id"] for r in conn.execute(
            """select item_id::text from core.derived_items where status = 'superseded'
               and attributes->>'superseded_by' = any(%s)
               and coalesce(attributes->>'backfill', '') <> %s""", (items, tag))]   # never one of its own
        contested = [r["source_id"] for r in conn.execute(
            """select distinct p.source_id::text from core.provenance p where p.target_table = 'derived_items'
               and p.role = 'contradicts' and p.target_id::text = any(%s)
               and not exists (select 1 from core.provenance q where q.target_table = 'derived_items'
                               and q.role = 'contradicts' and q.source_id = p.source_id
                               and not (q.target_id::text = any(%s)))""", (items, items))]
        # dry run: the items query still sees the gate's own items; once undone, they are counted by the gate
        out = {"tag": tag, "segments": len(segs), "items": len(items) + (gate["created"] if confirm else 0),
               "revived": len(revived), "uncontested": len(contested), "executed": confirm, "gate": gate}
        if not confirm:
            return out
        conn.execute("""update core.derived_items set status = 'retracted', valid_to = coalesce(valid_to, now()),
                          attributes = attributes || jsonb_build_object('retracted_by', 'backfill_revert')
                        where item_id = any(%s::uuid[])""", (items,))
        conn.execute("""update core.derived_items set status = 'derived', valid_to = null,
                          attributes = attributes - 'superseded_by' - 'replayed_older'
                        where item_id = any(%s::uuid[])""", (revived,))
        conn.execute("""update core.derived_items set attributes = attributes - 'contested'
                        where item_id = any(%s::uuid[])""", (contested,))
        conn.execute("""update search.chunks set hidden = true, hidden_reason = 'backfill_revert'
                        where kind = 'derived' and ref_id::text = any(%s)""", (items,))
        conn.execute("delete from extraction.covered where processor = %s and segment_id::text = any(%s)",
                     (PROCESSOR, segs))
        conn.execute("""update extraction.state set value = value || jsonb_build_object('reverted_at', now()::text)
                        where key = %s""", (f"backfill:{tag}",))
    try:
        from . import search
        search.reindex_derived(revived)
    except Exception as e:  # noqa: BLE001
        log.warning("reindex after revert failed: %s", e)
    return out


def replay(*, status: str = "failed", thread: str | None = None) -> int:
    """Un-cover the events of failed (or local_only_unavailable, once a local model exists) segments: they are
    processed again by the worker."""
    with connection() as conn:
        segs = conn.execute("""select segment_id, source, thread_id from extraction.segments
                               where processor = %s and status = %s and (%s::text is null or thread_id = %s)""",
                            (PROCESSOR, status, thread, thread)).fetchall()
        for s in segs:
            conn.execute("delete from extraction.covered where processor = %s and segment_id = %s",
                         (PROCESSOR, s["segment_id"]))
            mark_dirty(conn, s["source"], s["thread_id"])
    return len(segs)


def stats(hours: int = 24) -> dict:
    """Freshness and volume: what waits, how late knowledge is written after the event, costs and rejections."""
    with connection() as conn:
        start = v1_start(conn)
        q = conn.execute("""select status, count(*) n, min(dirty_since) oldest from extraction.threads
                            where processor = %s group by 1""", (PROCESSOR,)).fetchall()
        s = conn.execute("""select status, count(*) segments, sum(array_length(event_ids, 1)) events, sum(items) items,
                                   sum(reused) reused, sum(superseded) superseded,
                                   sum(jsonb_array_length(rejected)) filter (where status = 'extracted') rejected,
                                   round(sum(cost_usd)::numeric, 4) cost_usd,
                                   percentile_cont(0.5) within group (order by lag_s) lag_p50_s,
                                   percentile_cont(0.95) within group (order by lag_s) lag_p95_s,
                                   percentile_cont(0.5) within group (order by latency_ms) model_ms_p50
                            from extraction.segments where processor = %s and created_at > now() - make_interval(hours => %s)
                            group by 1""", (PROCESSOR, hours)).fetchall()
        backlog = conn.execute("""select count(*) n, extract(epoch from now() - min(e.ingested_at))::int oldest_s
                                  from core.events e where e.source = any(%s) and e.event_type = any(%s)
                                    and e.ingested_at >= coalesce(%s, now())
                                    and not exists (select 1 from extraction.covered c where c.processor = %s
                                                    and c.event_id = e.event_id)
                                    and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                                                    and r.payload->>'target_event_id' = e.event_id::text)""",
                               (list(RUNTIMES), list(MESSAGE_TYPES), start, PROCESSOR)).fetchone()
        # a retracted message is never read (pending_events), so it is not waiting either (2026-12-10)
        reasons = conn.execute("""select r->>'reason' reason, count(*) n from extraction.segments s,
                                         jsonb_array_elements(s.rejected) r
                                  where s.processor = %s and s.status = 'extracted'
                                    and s.created_at > now() - make_interval(hours => %s) group by 1""",
                               (PROCESSOR, hours)).fetchall()
    return {"v1_start": start.isoformat() if start else None, "threads": q, "segments": s, "backlog": backlog,
            "rejections": reasons}
