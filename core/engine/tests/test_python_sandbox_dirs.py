"""What the sandbox left in its folder never makes root hand over another folder (24/12/2026)."""
import os

import pytest

from walter_engine.tools.python import give_dirs

pytestmark = pytest.mark.skipif(os.geteuid() != 0, reason="chown needs root")


def test_the_folders_are_given(tmp_path):
    top = tmp_path / "k"
    top.mkdir()
    give_dirs(top, ".snapshot", 65534, 65534)
    give_dirs(top, ".snapshot", 65534, 65534)
    assert {p.stat().st_uid for p in (top, top / ".snapshot")} == {65534}


@pytest.mark.parametrize("kind", ["link", "dangling", "file"])
def test_a_link_in_place_of_the_folder_is_replaced_never_followed(tmp_path, kind):
    top, secret = tmp_path / "k", tmp_path / "secret"
    top.mkdir(), secret.mkdir()
    if kind == "file":
        (top / ".snapshot").write_text("x")
    else:
        (top / ".snapshot").symlink_to(secret if kind == "link" else tmp_path / "nowhere")
    give_dirs(top, ".snapshot", 65534, 65534)
    assert secret.stat().st_uid == 0 and not (top / ".snapshot").is_symlink() and (top / ".snapshot").stat().st_uid == 65534
