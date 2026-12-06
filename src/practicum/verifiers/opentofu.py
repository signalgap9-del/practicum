"""Minimal OpenTofu/Terraform HCL parser and constraint checks.

This is not a replacement for ``tofu validate``.  It is a deliberately small,
offline structural parser for the simple HCL subset used by the v0.1 solver
pack: blocks, string/numeric/boolean/list/object attributes, comments, and
simple references.  Functions, conditionals, heredocs, and dynamic blocks are
rejected as unsupported input rather than silently misread.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..models import CheckResult

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_NUMBER_RE = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_MISSING = object()


@dataclass(frozen=True)
class Token:
    kind: str
    value: Any
    line: int
    column: int


@dataclass(frozen=True)
class HclBlock:
    type: str
    labels: tuple[str, ...]
    body: HclBody
    line: int


@dataclass(frozen=True)
class HclBody:
    attributes: Mapping[str, Any] = field(default_factory=dict)
    blocks: tuple[HclBlock, ...] = ()


class HclParseError(ValueError):
    pass


def lex_hcl(text: str) -> list[Token]:
    tokens: list[Token] = []
    index = 0
    line = 1
    column = 1

    def advance(count: int) -> str:
        nonlocal index, line, column
        chunk = text[index : index + count]
        for char in chunk:
            if char == "\n":
                line += 1
                column = 1
            else:
                column += 1
        index += count
        return chunk

    while index < len(text):
        char = text[index]
        if char.isspace():
            advance(1)
            continue
        if char == "#" or text.startswith("//", index):
            while index < len(text) and text[index] != "\n":
                advance(1)
            continue
        if text.startswith("/*", index):
            start_line, start_column = line, column
            advance(2)
            while index < len(text) and not text.startswith("*/", index):
                advance(1)
            if index >= len(text):
                raise HclParseError(f"unterminated block comment at {start_line}:{start_column}")
            advance(2)
            continue
        if char == '"':
            start_line, start_column = line, column
            start = index
            advance(1)
            escaped = False
            while index < len(text):
                current = text[index]
                if current == "\n":
                    raise HclParseError(f"newline in quoted string at {line}:{column}")
                if current == '"' and not escaped:
                    advance(1)
                    raw = text[start:index]
                    try:
                        value = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        raise HclParseError(f"invalid string escape at {start_line}:{start_column}") from exc
                    tokens.append(Token("STRING", value, start_line, start_column))
                    break
                if current == "\\" and not escaped:
                    escaped = True
                else:
                    escaped = False
                advance(1)
            else:
                raise HclParseError(f"unterminated string at {start_line}:{start_column}")
            continue
        if char in "{}[]=,.():":
            tokens.append(Token(char, char, line, column))
            advance(1)
            continue
        number = _NUMBER_RE.match(text, index)
        if number:
            raw = number.group(0)
            tokens.append(Token("NUMBER", float(raw) if "." in raw else int(raw), line, column))
            advance(len(raw))
            continue
        ident = _IDENT_RE.match(text, index)
        if ident:
            raw = ident.group(0)
            tokens.append(Token("IDENT", raw, line, column))
            advance(len(raw))
            continue
        raise HclParseError(f"unsupported HCL character {char!r} at {line}:{column}")

    tokens.append(Token("EOF", None, line, column))
    return tokens


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.index = 0

    def peek(self) -> Token:
        return self.tokens[self.index]

    def pop(self) -> Token:
        token = self.tokens[self.index]
        self.index += 1
        return token

    def accept(self, kind: str) -> Token | None:
        if self.peek().kind == kind:
            return self.pop()
        return None

    def expect(self, kind: str, description: str) -> Token:
        token = self.peek()
        if token.kind != kind:
            raise HclParseError(
                f"expected {description} at {token.line}:{token.column}, found {token.kind} {token.value!r}"
            )
        return self.pop()

    def parse_file(self) -> HclBody:
        body = self.parse_body(top_level=True)
        token = self.peek()
        if token.kind != "EOF":
            raise HclParseError(f"unexpected token {token.value!r} at {token.line}:{token.column}")
        return body

    def parse_body(self, *, top_level: bool = False) -> HclBody:
        attributes: dict[str, Any] = {}
        blocks: list[HclBlock] = []
        while True:
            token = self.peek()
            if token.kind == "EOF":
                if top_level:
                    break
                raise HclParseError("unterminated block: reached end of file")
            if token.kind == "}":
                if top_level:
                    raise HclParseError(f"unmatched closing brace at {token.line}:{token.column}")
                self.pop()
                break
            if token.kind != "IDENT":
                raise HclParseError(
                    f"expected attribute or block name at {token.line}:{token.column}, found {token.value!r}"
                )
            name_token = self.pop()
            name = str(name_token.value)
            if self.accept("="):
                if name in attributes:
                    raise HclParseError(f"duplicate attribute {name!r} at {name_token.line}:{name_token.column}")
                attributes[name] = self.parse_value()
                continue

            labels: list[str] = []
            while self.peek().kind == "STRING":
                labels.append(str(self.pop().value))
            if self.peek().kind != "{":
                found = self.peek()
                raise HclParseError(
                    f"expected '=' or '{{' after {name!r} at {found.line}:{found.column}"
                )
            self.pop()
            nested = self.parse_body()
            blocks.append(HclBlock(name, tuple(labels), nested, name_token.line))
        return HclBody(attributes, tuple(blocks))

    def parse_value(self) -> Any:
        token = self.pop()
        if token.kind == "STRING":
            return token.value
        if token.kind == "NUMBER":
            return token.value
        if token.kind == "IDENT":
            if token.value == "true":
                return True
            if token.value == "false":
                return False
            if token.value == "null":
                return None
            parts = [str(token.value)]
            while self.accept(".") is not None:
                parts.append(str(self.expect("IDENT", "reference identifier").value))
            if self.peek().kind == "(":
                raise HclParseError(f"function calls are unsupported at {token.line}:{token.column}")
            return ".".join(parts)
        if token.kind == "[":
            values: list[Any] = []
            while self.peek().kind != "]":
                if self.peek().kind == "EOF":
                    raise HclParseError("unterminated list")
                values.append(self.parse_value())
                self.accept(",")
            self.pop()
            return values
        if token.kind == "{":
            values: dict[str, Any] = {}
            while self.peek().kind != "}":
                if self.peek().kind == "EOF":
                    raise HclParseError("unterminated object")
                key_token = self.pop()
                if key_token.kind not in {"IDENT", "STRING"}:
                    raise HclParseError(
                        f"object keys must be identifiers or strings at {key_token.line}:{key_token.column}"
                    )
                key = str(key_token.value)
                if self.accept("=") is None and self.accept(":") is None:
                    found = self.peek()
                    raise HclParseError(f"expected '=' after object key at {found.line}:{found.column}")
                if key in values:
                    raise HclParseError(f"duplicate object key {key!r} at {key_token.line}:{key_token.column}")
                values[key] = self.parse_value()
                self.accept(",")
            self.pop()
            return values
        raise HclParseError(f"expected value at {token.line}:{token.column}, found {token.value!r}")


def parse_hcl(text: str) -> HclBody:
    return _Parser(lex_hcl(text)).parse_file()


def find_blocks(body: HclBody, block_type: str, labels: list[str] | None = None) -> list[HclBlock]:
    return [
        block
        for block in body.blocks
        if block.type == block_type and (labels is None or list(block.labels) == labels)
    ]


def lookup_body_path(value: Any, path: list[Any]) -> Any:
    current = value
    for segment in path:
        if isinstance(current, HclBody):
            if segment in current.attributes:
                current = current.attributes[segment]
                continue
            blocks = [block for block in current.blocks if block.type == segment]
            if not blocks:
                return _MISSING
            current = blocks[0].body
        elif isinstance(current, Mapping):
            if segment not in current:
                return _MISSING
            current = current[segment]
        elif isinstance(current, list):
            if isinstance(segment, bool) or not isinstance(segment, int) or not 0 <= segment < len(current):
                return _MISSING
            current = current[segment]
        else:
            return _MISSING
    return current


def tofu_structural_checks(text: str, rel: str) -> tuple[list[CheckResult], HclBody | None]:
    """Validate HCL block structure for the supported offline subset."""

    try:
        body = parse_hcl(text)
        error = None
    except HclParseError as exc:
        body = None
        error = str(exc)

    checks = [
        CheckResult(
            "structure.opentofu.hcl_parse",
            error is None,
            "OpenTofu/Terraform HCL block structure parsed" if error is None else f"HCL did not parse: {error}",
            evidence={"file": rel},
        )
    ]
    if body is None:
        return checks, None

    has_blocks = bool(body.blocks)
    checks.append(
        CheckResult(
            "structure.opentofu.has_top_level_blocks",
            has_blocks,
            "configuration contains at least one top-level block" if has_blocks else "configuration contains no top-level blocks",
            evidence={"file": rel, "top_level_blocks": [block.type for block in body.blocks]},
        )
    )
    return checks, body


def _strict_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, Mapping):
        return set(left) == set(right) and all(_strict_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def evaluate_tofu_expectation(expectation: Mapping[str, Any], body: HclBody | None) -> CheckResult:
    """Evaluate an OpenTofu-specific machine-readable expectation."""

    check_id = str(expectation["id"])
    check_type = expectation["type"]
    if body is None:
        return CheckResult(check_id, False, "cannot evaluate OpenTofu expectation because HCL did not parse")

    block_type = expectation.get("block_type")
    if not isinstance(block_type, str) or not block_type:
        raise ValueError(f"expectation {check_id!r} requires non-empty block_type")
    labels_raw = expectation.get("labels")
    if labels_raw is not None and (
        not isinstance(labels_raw, list) or not all(isinstance(item, str) for item in labels_raw)
    ):
        raise ValueError(f"expectation {check_id!r} labels must be a list of strings")
    labels = list(labels_raw) if labels_raw is not None else None
    blocks = find_blocks(body, block_type, labels)

    if check_type == "tofu_block_present":
        min_count = expectation.get("min_count", 1)
        if isinstance(min_count, bool) or not isinstance(min_count, int) or min_count < 1:
            raise ValueError(f"expectation {check_id!r} min_count must be a positive integer")
        passed = len(blocks) >= min_count
        return CheckResult(
            check_id,
            passed,
            f"required {block_type} block is present" if passed else f"required {block_type} block is missing",
            evidence={"block_type": block_type, "labels": labels, "count": len(blocks)},
        )

    if check_type == "tofu_value":
        path = expectation.get("path", [])
        if not isinstance(path, list):
            raise ValueError(f"expectation {check_id!r} path must be a list")
        values = [lookup_body_path(block.body, path) for block in blocks]
        values = [value for value in values if value is not _MISSING]
        if "equals" in expectation:
            expected = expectation["equals"]
            passed = any(_strict_equal(value, expected) for value in values)
            requirement = f"equals {expected!r}"
        elif "pattern" in expectation:
            pattern = expectation["pattern"]
            if not isinstance(pattern, str):
                raise ValueError(f"expectation {check_id!r} pattern must be a string")
            regex = re.compile(pattern)
            passed = any(isinstance(value, str) and regex.fullmatch(value) for value in values)
            requirement = f"matches {pattern!r}"
        else:
            passed = bool(values)
            requirement = "exists"
        return CheckResult(
            check_id,
            passed,
            f"OpenTofu path {path!r} {requirement}" if passed else f"OpenTofu expectation failed: path {path!r} must {requirement}",
            evidence={
                "block_type": block_type,
                "labels": labels,
                "path": path,
                "observed_values": values[:5],
            },
        )

    raise ValueError(f"unsupported OpenTofu expectation type {check_type!r}")
