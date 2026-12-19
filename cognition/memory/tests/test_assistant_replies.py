"""An external assistant's export read adaptively (2026-12-04): his words whole, a reply only when he points back to it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from walter_memory import extract2 as X  # noqa: E402


def m(t, text):
    return {"event_type": "message.sent" if t == "me" else "message.received", "content": text}


def test_a_reply_joins_only_when_his_next_message_points_back_to_it():
    long_reply = "Voici trois options détaillées. " * 60
    msgs = [m("me", "Je cherche un appartement à Lyon pour janvier, budget 900 euros, proche de mon travail à Part-Dieu."),
            m("ai", long_reply),
            m("me", "Le deuxième me plaît, mais je préfère un quartier calme car je travaille souvent de nuit."),
            m("ai", "Très bien, voici des quartiers calmes."),
            m("me", "Autre sujet : je pars au Japon en avril avec ma sœur pendant deux semaines pour visiter Kyoto."),
            m("ai", "Super idée de voyage !")]
    kept, aside = X.replies_needed(msgs, 800)
    assert [x["event_type"] for x in kept].count("message.sent") == 3
    replies = [x for x in kept if x["event_type"] == "message.received"]
    assert len(replies) == 1 and replies[0]["content"].endswith("(réponse coupée)") and len(replies[0]["content"]) < 900
    assert len(aside) == 2          # one not referred to, the last one with no message after it


def test_a_short_reaction_keeps_the_reply_it_reacts_to():
    kept, _ = X.replies_needed([m("me", "Propose-moi un cadeau pour ma mère."), m("ai", "Un carnet de recettes."),
                                m("me", "parfait")])
    assert len(kept) == 3
