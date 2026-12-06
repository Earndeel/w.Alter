"""05/12/2026 (Monsieur, « Optimisation de Walter Context ») — offline: the past span the message is about, lines said
twice across blocks, his intimate sphere held in every block the message does not open."""
from datetime import datetime, timezone
from types import SimpleNamespace as N

from walter_context.assembly import Pack, dedupe
from walter_context.retrieval import Block, _hold_discreet, period_of

AT = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


def test_years_written_make_the_span_when_the_plan_read_no_date():
    assert period_of(N(observations={}), "Retrace mes études entre 2014 et 2021", at=AT) == ("2014-01-01", "2022-01-01")


def test_an_amount_a_version_or_a_coming_year_is_no_span():
    for m in ("j'ai payé 2000 € hier", "W.Alter v2026", "prévu en 2027", "cette année 2026"):
        assert period_of(N(observations={}), m, at=AT) is None, m


def test_the_plan_dates_win_and_a_coming_day_reads_its_past_choice():
    p = N(observations={"dates": [{"text": "mars 2015", "date": "2015-03-01", "end": "2015-03-31"}]})
    assert period_of(p, "en mars 2015 et en 2019", at=AT) == ("2015-03-01", "2015-04-01")
    p = N(observations={"dates": [{"text": "jeudi", "date": "2026-12-10", "past": "2026-12-03"}]})
    assert period_of(p, "jeudi", at=AT) == ("2026-12-03", "2026-12-04")
    p = N(observations={"dates": [{"text": "demain", "date": "2026-12-06"}]})
    assert period_of(p, "demain", at=AT) is None


def test_a_line_said_by_an_earlier_block_is_not_said_again():
    line = "- Synthèse de la période : 44 conversations, 540 messages dont 215 de Monsieur, avec cinq personnes."
    p = dedupe(Pack(N(), [Block("session_state", 2, "## Synthèse\n" + line),
                          Block("memory", 4, "## Synthèse\n" + line + "\n    détail sous la ligne\n## Mémoire\n- court")], []))
    assert p.blocks[1].text == "## Mémoire\n- court"
    assert p.cuts == [{"block": "memory", "action": "deduped", "lines": 2, "from": p.cuts[0]["from"], "to": p.cuts[0]["to"]}]


def test_intimate_lines_are_held_in_every_other_block_unless_the_message_opens_them():
    blocks = [Block("subject:understanding", 3, "Sujet x :\n- Il aime la montagne.\n- Sa vie sentimentale est discrète."),
              Block("session_state", 2, "- Ne parle jamais de ma vie sentimentale.")]
    _hold_discreet(blocks, "Que fais-je le week-end ?")
    assert "sentimentale" not in blocks[0].text and "1 ligne(s)" in blocks[0].text and "montagne" in blocks[0].text
    assert "sentimentale" in blocks[1].text            # his consignes (Memory's own sections) stay whole
    blocks = [Block("subject:understanding", 3, "- Sa vie sentimentale est discrète.")]
    _hold_discreet(blocks, "Parle-moi de ma vie sentimentale")
    assert "sentimentale" in blocks[0].text
