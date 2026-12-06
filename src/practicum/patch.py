"""Unified-diff generation, parsing, safety checks, and application.

The implementation intentionally supports a conservative unified-diff subset:
ordinary text file creation, modification, and deletion.  Renames, mode changes,
binary patches, and quoted exotic filenames are rejected rather than guessed.
The deterministic fixtures use LF-terminated UTF-8 text; application writes LF
line endings.  That normalization is a documented v0.1 limitation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import PatchApplyError, PatchSafetyError, PatchSyntaxError
from .safety import resolve_inside_workspace, validate_relative_path

MAX_PATCH_BYTES = 1024 * 1024
MAX_PATCH_FILES = 100
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$")
_SKIP_PREFIXES = (
    "diff --git ",
    "index ",
    "old mode ",
    "new mode ",
    "new file mode ",
    "deleted file mode ",
)


@dataclass(frozen=True)
class FileLine:
    text: str
    newline: bool = True


@dataclass(frozen=True)
class PatchLine:
    kind: str  # ' ' context, '-' removal, '+' addition
    text: str
    newline: bool = True


@dataclass(frozen=True)
class Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: tuple[PatchLine, ...]


@dataclass(frozen=True)
class FilePatch:
    old_path: str | None
    new_path: str | None
    hunks: tuple[Hunk, ...]


def split_file_lines(text: str) -> list[FileLine]:
    """Split text into logical lines while tracking only final-newline state."""

    if text == "":
        return []
    raw_lines = text.splitlines()
    ends_with_newline = text.endswith("\n")
    result: list[FileLine] = []
    for index, line in enumerate(raw_lines):
        has_newline = index < len(raw_lines) - 1 or ends_with_newline
        result.append(FileLine(line, has_newline))
    return result


def join_file_lines(lines: list[FileLine]) -> str:
    return "".join(line.text + ("\n" if line.newline else "") for line in lines)


def _header_path(raw: str) -> str | None:
    value = raw.split("\t", 1)[0].strip()
    if value == "/dev/null":
        return None
    if value.startswith('"'):
        raise PatchSyntaxError("quoted patch paths are not supported in v0.1")
    if value.startswith(("a/", "b/")):
        value = value[2:]
    return validate_relative_path(value, error_type=PatchSafetyError)


def _parse_hunk_header(line: str) -> tuple[int, int, int, int]:
    match = _HUNK_RE.fullmatch(line)
    if not match:
        raise PatchSyntaxError(f"malformed unified-diff hunk header {line!r}")
    old_start = int(match.group(1))
    old_count = int(match.group(2) or "1")
    new_start = int(match.group(3))
    new_count = int(match.group(4) or "1")
    return old_start, old_count, new_start, new_count


def parse_unified_diff(diff: str) -> list[FilePatch]:
    """Parse the supported unified-diff subset into typed file patches."""

    if not isinstance(diff, str) or not diff.strip():
        raise PatchSyntaxError("patch must be non-empty unified diff text")
    if len(diff.encode("utf-8")) > MAX_PATCH_BYTES:
        raise PatchSafetyError(f"patch exceeds the {MAX_PATCH_BYTES}-byte safety limit")
    if "Binary files " in diff or diff.startswith("GIT binary patch"):
        raise PatchSyntaxError("binary patches are not supported")

    lines = diff.splitlines()
    patches: list[FilePatch] = []
    index = 0
    while index < len(lines):
        while index < len(lines) and lines[index].startswith(_SKIP_PREFIXES):
            index += 1
        if index >= len(lines):
            break
        if not lines[index].startswith("--- "):
            raise PatchSyntaxError(f"expected file header near line {index + 1}: {lines[index]!r}")
        old_path = _header_path(lines[index][4:])
        index += 1
        if index >= len(lines) or not lines[index].startswith("+++ "):
            raise PatchSyntaxError("expected '+++' file header after '---' header")
        new_path = _header_path(lines[index][4:])
        index += 1
        if old_path is None and new_path is None:
            raise PatchSyntaxError("a file patch cannot use /dev/null for both sides")
        if old_path is not None and new_path is not None and old_path != new_path:
            raise PatchSyntaxError("rename patches are not supported in v0.1")

        hunks: list[Hunk] = []
        while index < len(lines) and lines[index].startswith("@@ "):
            old_start, old_count, new_start, new_count = _parse_hunk_header(lines[index])
            index += 1
            patch_lines: list[PatchLine] = []
            old_seen = 0
            new_seen = 0
            while old_seen < old_count or new_seen < new_count:
                if index >= len(lines):
                    raise PatchSyntaxError("unified diff ended inside a hunk")
                raw = lines[index]
                if not raw:
                    raise PatchSyntaxError("unprefixed empty line inside a hunk")
                if raw.startswith("\\ No newline at end of file"):
                    if not patch_lines:
                        raise PatchSyntaxError("no-newline marker without a preceding hunk line")
                    last = patch_lines[-1]
                    patch_lines[-1] = PatchLine(last.kind, last.text, False)
                    index += 1
                    continue
                kind = raw[0]
                if kind not in {" ", "-", "+"}:
                    raise PatchSyntaxError(f"unsupported hunk line prefix {kind!r}")
                patch_lines.append(PatchLine(kind, raw[1:], True))
                if kind in {" ", "-"}:
                    old_seen += 1
                if kind in {" ", "+"}:
                    new_seen += 1
                index += 1

            if index < len(lines) and lines[index].startswith("\\ No newline at end of file"):
                if not patch_lines:
                    raise PatchSyntaxError("no-newline marker without a preceding hunk line")
                last = patch_lines[-1]
                patch_lines[-1] = PatchLine(last.kind, last.text, False)
                index += 1

            if old_seen != old_count or new_seen != new_count:
                raise PatchSyntaxError("hunk line counts do not match its header")
            hunks.append(Hunk(old_start, old_count, new_start, new_count, tuple(patch_lines)))

        if not hunks:
            raise PatchSyntaxError("file patch contains no hunks; empty-file edge cases are unsupported")
        patches.append(FilePatch(old_path, new_path, tuple(hunks)))

    if not patches:
        raise PatchSyntaxError("unified diff contains no file patches")
    if len(patches) > MAX_PATCH_FILES:
        raise PatchSafetyError(f"patch touches more than {MAX_PATCH_FILES} files")
    return patches


def _workspace_read(root: Path, rel: str) -> list[FileLine]:
    path = resolve_inside_workspace(root, rel)
    if not path.is_file():
        raise PatchApplyError(f"patch target {rel!r} does not exist in the isolated workspace")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise PatchApplyError(f"patch target {rel!r} is not valid UTF-8 text") from exc
    return split_file_lines(text)


def _same_line(left: FileLine, right: PatchLine) -> bool:
    return left.text == right.text and left.newline == right.newline


def _apply_hunks(original: list[FileLine], hunks: tuple[Hunk, ...], rel: str) -> list[FileLine]:
    output: list[FileLine] = []
    cursor = 0
    for hunk_index, hunk in enumerate(hunks, start=1):
        # In unified diff, a zero-count start is the line after which insertion
        # occurs.  Zero therefore means insertion before the first line.
        position = hunk.old_start if hunk.old_count == 0 else hunk.old_start - 1
        if position < cursor:
            raise PatchApplyError(f"overlapping hunks in patch for {rel!r}")
        if position < 0 or position > len(original):
            raise PatchApplyError(
                f"hunk {hunk_index} for {rel!r} starts outside the original file"
            )
        output.extend(original[cursor:position])
        original_position = position
        for patch_line in hunk.lines:
            if patch_line.kind in {" ", "-"}:
                if original_position >= len(original):
                    raise PatchApplyError(
                        f"hunk {hunk_index} for {rel!r} expects a line beyond end of file"
                    )
                original_line = original[original_position]
                if not _same_line(original_line, patch_line):
                    raise PatchApplyError(
                        f"hunk {hunk_index} for {rel!r} does not match original line "
                        f"{original_position + 1}: expected {patch_line.text!r}, found {original_line.text!r}"
                    )
                if patch_line.kind == " ":
                    output.append(original_line)
                original_position += 1
            else:
                output.append(FileLine(patch_line.text, patch_line.newline))
        cursor = original_position
    output.extend(original[cursor:])
    return output


def apply_unified_diff(root: Path, diff: str) -> list[str]:
    """Apply a unified diff inside ``root`` and return affected relative paths.

    The root must already exist.  Every path is constrained to that directory;
    absolute paths, parent traversal, backslash ambiguity, and symlinks cause
    ``PatchSafetyError`` before file contents are inspected or modified.
    """

    if not root.is_dir():
        raise PatchApplyError(f"workspace {root} is not a directory")
    patches = parse_unified_diff(diff)

    # Validate and simulate every file before writing any file.  A malformed or
    # unsafe multi-file patch must not leave a half-applied candidate behind.
    plans: list[tuple[str, Path, list[FileLine], bool]] = []
    seen: set[str] = set()
    for file_patch in patches:
        rel = file_patch.new_path if file_patch.new_path is not None else file_patch.old_path
        assert rel is not None  # parse_unified_diff rejects double /dev/null
        if rel in seen:
            raise PatchSyntaxError(f"patch contains multiple file entries for {rel!r}")
        seen.add(rel)
        target = resolve_inside_workspace(root, rel)

        if file_patch.old_path is None:
            if target.exists():
                raise PatchApplyError(f"cannot create {rel!r}: file already exists")
            original: list[FileLine] = []
        else:
            original = _workspace_read(root, file_patch.old_path)

        updated = _apply_hunks(original, file_patch.hunks, rel)
        is_delete = file_patch.new_path is None
        if is_delete and updated:
            raise PatchApplyError(f"deletion patch for {rel!r} does not remove all file content")
        plans.append((rel, target, updated, is_delete))

    changed: list[str] = []
    for rel, target, updated, is_delete in plans:
        if is_delete:
            if not target.is_file():
                raise PatchApplyError(f"cannot delete {rel!r}: file does not exist")
            target.unlink()
            changed.append(rel)
            continue

        target.parent.mkdir(parents=True, exist_ok=True)
        text = join_file_lines(updated)
        try:
            target.write_text(text, encoding="utf-8", newline="\n")
        except OSError as exc:
            raise PatchApplyError(f"could not write patched file {rel!r}: {exc}") from exc
        changed.append(rel)

    return sorted(changed)


def _emit_hunk_side(prefix: str, lines: list[FileLine], output: list[str]) -> None:
    for line in lines:
        output.append(f"{prefix}{line.text}\n")
        if not line.newline:
            output.append("\\ No newline at end of file\n")


def make_file_change_patch(relative_path: str, old_text: str | None, new_text: str | None) -> str:
    """Create a zero-context whole-file patch for a create/update/delete.

    ``None`` represents an absent file.  Empty-file creation/deletion is outside
    the conservative patch subset and is rejected rather than emitted as a diff
    the parser cannot consume.
    """

    rel = validate_relative_path(relative_path)
    if old_text is None and new_text is None:
        raise ValueError("old_text and new_text cannot both be absent")
    for value, name in ((old_text, "old_text"), (new_text, "new_text")):
        if value is not None and not isinstance(value, str):
            raise TypeError(f"{name} must be a string or None")
    if old_text == new_text:
        return ""
    if (old_text is None and new_text == "") or (new_text is None and old_text == ""):
        raise ValueError("empty-file creation and deletion are unsupported")

    old_lines = split_file_lines(old_text) if old_text is not None else []
    new_lines = split_file_lines(new_text) if new_text is not None else []
    old_start = 1 if old_lines else 0
    new_start = 1 if new_lines else 0
    old_header = f"--- a/{rel}\n" if old_text is not None else "--- /dev/null\n"
    new_header = f"+++ b/{rel}\n" if new_text is not None else "+++ /dev/null\n"
    output = [
        old_header,
        new_header,
        f"@@ -{old_start},{len(old_lines)} +{new_start},{len(new_lines)} @@\n",
    ]
    if old_text is not None:
        _emit_hunk_side("-", old_lines, output)
    if new_text is not None:
        _emit_hunk_side("+", new_lines, output)
    return "".join(output)


def make_file_update_patch(relative_path: str, old_text: str, new_text: str) -> str:
    """Create a zero-context whole-file unified diff for one modified file."""

    return make_file_change_patch(relative_path, old_text, new_text)


def make_multi_file_change_patch(updates: dict[str, tuple[str | None, str | None]]) -> str:
    """Create a concatenated patch from ``{path: (old_text_or_none, new_text_or_none)}``."""

    chunks: list[str] = []
    for rel in sorted(updates):
        old_text, new_text = updates[rel]
        chunk = make_file_change_patch(rel, old_text, new_text)
        if chunk:
            chunks.append(chunk)
    return "".join(chunks)


def make_multi_file_update_patch(updates: dict[str, tuple[str, str]]) -> str:
    """Create a concatenated patch from ``{path: (old_text, new_text)}``."""

    chunks: list[str] = []
    for rel in sorted(updates):
        old_text, new_text = updates[rel]
        chunk = make_file_update_patch(rel, old_text, new_text)
        if chunk:
            chunks.append(chunk)
    return "".join(chunks)


def patch_affected_paths(diff: str) -> list[str]:
    """Return paths touched by a patch without applying it."""

    result: list[str] = []
    for file_patch in parse_unified_diff(diff):
        rel = file_patch.new_path if file_patch.new_path is not None else file_patch.old_path
        if rel is not None:
            result.append(rel)
    return sorted(set(result))
