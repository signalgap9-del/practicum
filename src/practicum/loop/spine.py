"""Typed data spine for the post-training improvement loop.

The classes in this module are deliberately small immutable contracts.  They
are not tied to TRL, inspect_ai, vllm, or any other backend; backend adapters
consume and emit these objects (or their JSON serialization) instead.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from practicum.hashing import canonical_json, sha256_bytes

SOLVER_TRACE_SCHEMA_VERSION = "practicum.loop-solver-trace/v1alpha1"
FAILURE_RECORD_SCHEMA_VERSION = "practicum.loop-failure-record/v1alpha1"
FAILURE_COLLECTION_SCHEMA_VERSION = "practicum.loop-failure-collection/v1alpha1"
TRAINING_EXAMPLE_SCHEMA_VERSION = "practicum.loop-training-example/v1alpha1"
DATASET_SCHEMA_VERSION = "practicum.loop-dataset/v1alpha1"
EVAL_PROVENANCE_SCHEMA_VERSION = "practicum.loop-eval-provenance/v1alpha1"
LOOP_EVIDENCE_SCHEMA_VERSION = "practicum.loop-evidence/v1alpha1"
EVAL_REPORT_SCHEMA_VERSION = "practicum.loop-eval-report/v1alpha1"
CHECKPOINT_SCHEMA_VERSION = "practicum.loop-checkpoint/v1alpha1"

FAILURE_TAXONOMY = frozenset(
    {
        "provider_error",
        "patch_apply_error",
        "unsafe_patch",
        "no_candidate",
        "verifier_incomplete",
        "zero_pass_verification",
        "partial_repair",
        "other",
    }
)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def canonical_digest(value: Any) -> str:
    """Return the SHA-256 of a canonical JSON representation."""

    return sha256_bytes(canonical_json(value, pretty=False).encode("utf-8"))


def _require_nonempty_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_sha256(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 hex digest")
    return value


def _require_mapping(value: Any, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{field_name} must be a mapping")
    return value


def _unique_strings(values: tuple[str, ...], field_name: str) -> tuple[str, ...]:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} must not contain duplicates")
    for value in values:
        _require_nonempty_string(value, field_name)
    return values


@dataclass(frozen=True)
class SolverTrace:
    """One verifier-scored solver completion extracted from evidence.

    ``completion`` may be empty for a provider or patch failure that never
    produced a usable unified diff.  ``digest`` intentionally identifies the
    learning-relevant content, not the evidence bundle that carried it; the
    separate ``evidence_digest`` is the provenance link back to that bundle.
    """

    task_id: str
    prompt: str
    completion: str
    verification_passed: bool
    evidence_digest: str
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_nonempty_string(self.task_id, "trace task_id")
        _require_nonempty_string(self.prompt, "trace prompt")
        if not isinstance(self.completion, str):
            raise TypeError("trace completion must be a string")
        if not isinstance(self.verification_passed, bool):
            raise TypeError("trace verification_passed must be a bool")
        _require_sha256(self.evidence_digest, "trace evidence_digest")
        _require_mapping(self.metadata, "trace metadata")

    @property
    def digest(self) -> str:
        return canonical_digest(
            {
                "task_id": self.task_id,
                "prompt": self.prompt,
                "completion": self.completion,
                "verification_passed": self.verification_passed,
            }
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SOLVER_TRACE_SCHEMA_VERSION,
            "task_id": self.task_id,
            "prompt": self.prompt,
            "completion": self.completion,
            "verification_passed": self.verification_passed,
            "evidence_digest": self.evidence_digest,
            "digest": self.digest,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class FailureRecord:
    """A failed trace, its machine-assigned taxonomy, and optional correction."""

    failure: SolverTrace
    taxonomy: tuple[str, ...]
    correction: SolverTrace | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.failure, SolverTrace):
            raise TypeError("failure must be a SolverTrace")
        if self.failure.verification_passed:
            raise ValueError("failure trace must not be verifier-passed")
        object.__setattr__(self, "taxonomy", tuple(self.taxonomy))
        if not self.taxonomy:
            raise ValueError("failure taxonomy must contain at least one label")
        _unique_strings(self.taxonomy, "failure taxonomy")
        unknown = sorted(set(self.taxonomy) - FAILURE_TAXONOMY)
        if unknown:
            raise ValueError(f"unknown failure taxonomy labels: {', '.join(unknown)}")
        if self.correction is not None:
            if not isinstance(self.correction, SolverTrace):
                raise TypeError("correction must be a SolverTrace")
            if not self.correction.verification_passed:
                raise ValueError("correction trace must be verifier-passed")
            if self.correction.task_id != self.failure.task_id:
                raise ValueError("correction trace must belong to the same task as the failure")

    @property
    def task_id(self) -> str:
        return self.failure.task_id

    @property
    def digest(self) -> str:
        return canonical_digest(
            {
                "failure": self.failure.digest,
                "taxonomy": sorted(self.taxonomy),
                "correction": self.correction.digest if self.correction is not None else None,
            }
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": FAILURE_RECORD_SCHEMA_VERSION,
            "task_id": self.task_id,
            "taxonomy": sorted(self.taxonomy),
            "failure": self.failure.to_dict(),
            "correction": self.correction.to_dict() if self.correction is not None else None,
            "record_digest": self.digest,
        }


@dataclass(frozen=True)
class TrainingExample:
    """One post-training example.

    Positive examples are verification-filtered SFT rows.  Correction examples
    are preference rows: ``chosen`` is the verifier-passed correction and
    ``rejected`` is the earlier failed completion for the same task.
    """

    task_id: str
    kind: str
    prompt: str
    chosen: str
    rejected: str | None
    source_trace_digests: tuple[str, ...]
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_nonempty_string(self.task_id, "example task_id")
        if self.kind not in {"positive", "correction"}:
            raise ValueError("example kind must be 'positive' or 'correction'")
        _require_nonempty_string(self.prompt, "example prompt")
        _require_nonempty_string(self.chosen, "example chosen")
        if self.kind == "positive" and self.rejected is not None:
            raise ValueError("positive examples must not carry a rejected completion")
        if self.kind == "correction":
            _require_nonempty_string(self.rejected, "example rejected")
        object.__setattr__(self, "source_trace_digests", tuple(self.source_trace_digests))
        if not self.source_trace_digests:
            raise ValueError("example source_trace_digests must not be empty")
        for digest in self.source_trace_digests:
            _require_sha256(digest, "example source trace digest")
        if len(self.source_trace_digests) != len(set(self.source_trace_digests)):
            raise ValueError("example source_trace_digests must not contain duplicates")
        if self.kind == "correction" and len(self.source_trace_digests) < 2:
            raise ValueError("correction examples require failure and correction trace digests")
        _require_mapping(self.metadata, "example metadata")

    @property
    def digest(self) -> str:
        return canonical_digest(
            {
                "task_id": self.task_id,
                "kind": self.kind,
                "prompt": self.prompt,
                "chosen": self.chosen,
                "rejected": self.rejected,
                "source_trace_digests": sorted(self.source_trace_digests),
            }
        )

    @property
    def example_id(self) -> str:
        return self.digest

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": TRAINING_EXAMPLE_SCHEMA_VERSION,
            "example_id": self.example_id,
            "task_id": self.task_id,
            "kind": self.kind,
            "prompt": self.prompt,
            "chosen": self.chosen,
            "rejected": self.rejected,
            "source_trace_digests": sorted(self.source_trace_digests),
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class DatasetProvenance:
    """Provenance summary for a written post-training dataset artifact."""

    dataset_digest: str
    train_task_ids: tuple[str, ...]
    example_count: int
    positive_count: int
    correction_count: int
    duplicate_count: int
    skipped_correction_count: int
    source_trace_digests: tuple[str, ...]
    source_evidence_digests: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_sha256(self.dataset_digest, "dataset digest")
        object.__setattr__(self, "train_task_ids", tuple(sorted(self.train_task_ids)))
        object.__setattr__(self, "source_trace_digests", tuple(sorted(self.source_trace_digests)))
        object.__setattr__(self, "source_evidence_digests", tuple(sorted(self.source_evidence_digests)))
        _unique_strings(self.train_task_ids, "dataset train_task_ids")
        if not self.train_task_ids:
            raise ValueError("dataset must contain at least one train task")
        counts = (
            self.example_count,
            self.positive_count,
            self.correction_count,
            self.duplicate_count,
            self.skipped_correction_count,
        )
        if any(isinstance(count, bool) or not isinstance(count, int) or count < 0 for count in counts):
            raise ValueError("dataset provenance counts must be non-negative integers")
        if self.example_count != self.positive_count + self.correction_count:
            raise ValueError("example_count must equal positive_count plus correction_count")
        for digest in self.source_trace_digests:
            _require_sha256(digest, "source trace digest")
        for digest in self.source_evidence_digests:
            _require_sha256(digest, "source evidence digest")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": DATASET_SCHEMA_VERSION,
            "dataset_digest": self.dataset_digest,
            "train_task_ids": list(self.train_task_ids),
            "example_count": self.example_count,
            "positive_count": self.positive_count,
            "correction_count": self.correction_count,
            "duplicate_count": self.duplicate_count,
            "skipped_correction_count": self.skipped_correction_count,
            "source_trace_digests": list(self.source_trace_digests),
            "source_evidence_digests": list(self.source_evidence_digests),
        }


@dataclass(frozen=True)
class EvalProvenance:
    """Content-addressed provenance for a golden evaluation suite."""

    suite_digest: str
    task_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_sha256(self.suite_digest, "eval suite digest")
        object.__setattr__(self, "task_ids", tuple(sorted(self.task_ids)))
        _unique_strings(self.task_ids, "eval task_ids")
        if not self.task_ids:
            raise ValueError("eval suite must contain at least one task")

    @property
    def sample_count(self) -> int:
        return len(self.task_ids)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": EVAL_PROVENANCE_SCHEMA_VERSION,
            "suite_digest": self.suite_digest,
            "task_ids": list(self.task_ids),
            "sample_count": self.sample_count,
        }
