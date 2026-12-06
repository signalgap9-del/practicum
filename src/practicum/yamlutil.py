"""YAML helpers with YAML 1.2-style boolean resolution.

PyYAML's default YAML 1.1 resolver treats the unquoted key ``on`` as boolean
``True``.  That is surprising when parsing GitHub Actions workflows, where
``on`` is a required literal key.  The loader in this module recognizes only
``true`` and ``false`` spellings as booleans.  It is intentionally still the
safe loader: arbitrary Python object construction is not enabled.
"""

from __future__ import annotations

import re
from typing import Any

import yaml


class PracticumYamlLoader(yaml.SafeLoader):
    """Safe YAML loader with a narrow YAML 1.2 boolean rule."""


# Copy resolver entries before filtering.  Mutating SafeLoader's resolver table
# would affect unrelated users of PyYAML in the same process.
_resolvers: dict[Any, list[tuple[str, Any]]] = {}
for first_char, entries in yaml.SafeLoader.yaml_implicit_resolvers.items():
    filtered = [entry for entry in entries if entry[0] != "tag:yaml.org,2002:bool"]
    if filtered:
        _resolvers[first_char] = list(filtered)
PracticumYamlLoader.yaml_implicit_resolvers = _resolvers
PracticumYamlLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


def load_yaml(text: str) -> Any:
    """Load one YAML document using the safe YAML 1.2-style loader."""

    try:
        return yaml.load(text, Loader=PracticumYamlLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML document: {exc}") from exc


def load_yaml_all(text: str) -> list[Any]:
    """Load all YAML documents using the safe YAML 1.2-style loader."""

    try:
        return list(yaml.load_all(text, Loader=PracticumYamlLoader))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML stream: {exc}") from exc


def dump_yaml(document: Any) -> str:
    """Serialize one plain-YAML document deterministically enough for patches."""

    return yaml.safe_dump(
        document,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    )


def dump_yaml_all(documents: list[Any]) -> str:
    """Serialize a multi-document YAML stream."""

    return yaml.safe_dump_all(
        documents,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
        explicit_start=len(documents) > 1,
    )
