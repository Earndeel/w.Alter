"""A door's marker and file paths never name a person (01/12/2026: « /user/Lucas/… » in a Telegram voice note was read as
the contact « Lucas », whose card made the memory block miss the preflight deadline)."""
from walter_memory import context


def test_door_markers_leave_the_message():
    m = "[note vocale de Telegram, transcrite ; audio : /user/Lucas/state/core/telegram/inbox/1/218-voice.oga] réponds à Elie"
    assert context.owner_words(m) == "réponds à Elie"
    assert context.owner_words("[photo reçue sur Telegram, enregistré ici : /user/Lucas/x.jpg] c'est quoi ?") == "c'est quoi ?"


def test_paths_and_urls_are_not_names():
    t = context._name_text("vois ~/Lucas/notes, /user/Lucas/a.txt, @instance/Lucas et https://x.com/Lucas puis Lucas")
    assert t.count("lucas") == 1 and t.rstrip().endswith("puis lucas")


def test_plain_words_are_kept():
    assert context._name_text("dis à Elie oui/non") == " dis à elie oui/non "
