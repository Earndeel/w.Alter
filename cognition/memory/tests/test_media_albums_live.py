"""A new image is read in the album of its conversation (08/12/2026: the live path raised on every image since 07/12)."""
from datetime import datetime, timedelta, timezone

from walter_memory import media_albums

NOW = datetime.now(timezone.utc)


def img(i, minutes_before):
    return {"id": f"o{i}", "source": "beeper", "thread_id": "t", "occurred_at": NOW - timedelta(minutes=minutes_before)}


def test_a_new_image_is_read_with_the_images_of_its_burst_and_not_with_older_or_later_ones(monkeypatch):
    me = img(0, 0)
    others = [img(1, 5), img(2, 30), img(3, -10), img(4, 60 * 24)]      # in the burst, in the burst, after it, a day before
    monkeypatch.setattr(media_albums, "_rows", lambda conn, object_ids=None, thread=None: [me] if object_ids else [me, *others])
    monkeypatch.setattr(media_albums, "_close", lambda conn: {})
    monkeypatch.setattr(media_albums, "triage", lambda r, close: ("normal", ""))
    seen = []
    monkeypatch.setattr(media_albums, "read_album", lambda album: seen.append([x["id"] for x in album]) or {"derived": len(album)})
    r = media_albums.derive_live("o0")
    assert r["status"] == "derived" and seen == [["o2", "o1", "o0"]]        # oldest first, the new image last


def test_an_archive_is_listed_on_the_vm_without_a_model(tmp_path):
    import zipfile
    from walter_memory import media
    p = tmp_path / "a.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("photos/IMG_1.jpg", b"x" * 2000)
        z.writestr("photos/IMG_2.jpg", b"x" * 3000)
        z.writestr("notes.txt", "bonjour")
        z.writestr("__MACOSX/._notes.txt", "")
    t = media.archive_inventory(p, 20000)
    assert t.startswith("Archive ZIP : 3 fichiers") and "2 .jpg" in t and "photos/IMG_2.jpg" in t and "__MACOSX" not in t
    short = media.archive_inventory(p, 120)
    assert "autres fichiers" in short                      # a cut is said, never silent
