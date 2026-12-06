from __future__ import annotations

from pathlib import Path

import pytest

from practicum.errors import PatchApplyError, PatchSafetyError, PatchSyntaxError
from practicum.patch import (
    apply_unified_diff,
    make_file_update_patch,
    make_multi_file_change_patch,
    parse_unified_diff,
)


def test_whole_file_patch_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "config.txt"
    target.write_text("alpha\nbeta\n", encoding="utf-8")
    diff = make_file_update_patch("config.txt", "alpha\nbeta\n", "alpha\ngamma\n")

    assert diff.startswith("--- a/config.txt\n")
    assert apply_unified_diff(tmp_path, diff) == ["config.txt"]
    assert target.read_text(encoding="utf-8") == "alpha\ngamma\n"


def test_patch_preserves_final_newline_state(tmp_path: Path) -> None:
    target = tmp_path / "nonewline.txt"
    target.write_text("alpha", encoding="utf-8", newline="\n")
    diff = make_file_update_patch("nonewline.txt", "alpha", "alpha\nbeta")
    assert "\\ No newline at end of file" in diff

    assert apply_unified_diff(tmp_path, diff) == ["nonewline.txt"]
    with target.open("r", encoding="utf-8", newline="") as handle:
        assert handle.read() == "alpha\nbeta"


def test_create_and_delete_file_patch(tmp_path: Path) -> None:
    create = """--- /dev/null
+++ b/new.txt
@@ -0,0 +1,2 @@
+one
+two
"""
    assert apply_unified_diff(tmp_path, create) == ["new.txt"]
    assert (tmp_path / "new.txt").read_text(encoding="utf-8") == "one\ntwo\n"

    delete = """--- a/new.txt
+++ /dev/null
@@ -1,2 +0,0 @@
-one
-two
"""
    assert apply_unified_diff(tmp_path, delete) == ["new.txt"]
    assert not (tmp_path / "new.txt").exists()


def test_generated_multi_file_change_patch_create_modify_delete_roundtrip(tmp_path: Path) -> None:
    (tmp_path / "modify.txt").write_text("old\n", encoding="utf-8")
    (tmp_path / "delete.txt").write_text("gone\n", encoding="utf-8")
    diff = make_multi_file_change_patch(
        {
            "create.txt": (None, "created\n"),
            "modify.txt": ("old\n", "new\n"),
            "delete.txt": ("gone\n", None),
        }
    )

    assert apply_unified_diff(tmp_path, diff) == ["create.txt", "delete.txt", "modify.txt"]
    assert (tmp_path / "create.txt").read_text(encoding="utf-8") == "created\n"
    assert (tmp_path / "modify.txt").read_text(encoding="utf-8") == "new\n"
    assert not (tmp_path / "delete.txt").exists()


def test_traversal_patch_is_rejected_before_write(tmp_path: Path) -> None:
    original = tmp_path / "safe.txt"
    original.write_text("safe\n", encoding="utf-8")
    malicious = """--- a/../escape.txt
+++ b/../escape.txt
@@ -0,0 +1 @@
+evil
"""
    with pytest.raises(PatchSafetyError):
        apply_unified_diff(tmp_path, malicious)
    assert original.read_text(encoding="utf-8") == "safe\n"
    assert not (tmp_path.parent / "escape.txt").exists()


def test_malformed_multifile_patch_does_not_partially_apply(tmp_path: Path) -> None:
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    first.write_text("first\n", encoding="utf-8")
    second.write_text("expected\n", encoding="utf-8")
    diff = """--- a/first.txt
+++ b/first.txt
@@ -1,1 +1,1 @@
-first
+changed
--- a/second.txt
+++ b/second.txt
@@ -1,1 +1,1 @@
-not-the-actual-content
+changed
"""
    with pytest.raises(PatchApplyError):
        apply_unified_diff(tmp_path, diff)
    assert first.read_text(encoding="utf-8") == "first\n"
    assert second.read_text(encoding="utf-8") == "expected\n"


def test_duplicate_file_entries_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("x\n", encoding="utf-8")
    duplicate = """--- a/x.txt
+++ b/x.txt
@@ -1,1 +1,1 @@
-x
+y
--- a/x.txt
+++ b/x.txt
@@ -1,1 +1,1 @@
-x
+z
"""
    with pytest.raises(PatchSyntaxError):
        apply_unified_diff(tmp_path, duplicate)


def test_binary_patch_is_rejected() -> None:
    with pytest.raises(PatchSyntaxError):
        parse_unified_diff("GIT binary patch\n")


def test_delete_patch_must_remove_all_content(tmp_path: Path) -> None:
    target = tmp_path / "x.txt"
    target.write_text("one\ntwo\n", encoding="utf-8")
    inconsistent_delete = """--- a/x.txt
+++ /dev/null
@@ -1,2 +1,1 @@
-one
 two
"""
    with pytest.raises(PatchApplyError, match="does not remove all"):
        apply_unified_diff(tmp_path, inconsistent_delete)
    assert target.read_text(encoding="utf-8") == "one\ntwo\n"



def test_windows_device_and_ads_paths_are_rejected(tmp_path: Path) -> None:
    for unsafe_name in ("NUL", "dir/con.txt", "file.txt:stream"):
        diff = f"""--- /dev/null
+++ b/{unsafe_name}
@@ -0,0 +1 @@
+evil
"""
        with pytest.raises(PatchSafetyError):
            apply_unified_diff(tmp_path, diff)
