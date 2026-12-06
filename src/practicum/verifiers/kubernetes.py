"""Kubernetes manifest parsing and independent constraint checks."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from ..models import CheckResult
from ..yamlutil import load_yaml_all
from .dockerfile import image_uses_latest

_WORKLOAD_KINDS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob"}
_MISSING = object()


def load_manifest_documents(text: str) -> tuple[list[Any], str | None]:
    try:
        documents = [document for document in load_yaml_all(text) if document is not None]
        return documents, None
    except ValueError as exc:
        return [], str(exc)


def pod_spec(document: Mapping[str, Any]) -> Mapping[str, Any] | None:
    kind = document.get("kind")
    if kind == "Pod":
        spec = document.get("spec")
    elif kind == "CronJob":
        spec = (((document.get("spec") or {}).get("jobTemplate") or {}).get("spec") or {}).get("template", {}).get("spec")
    elif kind in _WORKLOAD_KINDS:
        spec = ((document.get("spec") or {}).get("template") or {}).get("spec")
    else:
        return None
    return spec if isinstance(spec, Mapping) else None


def pod_labels(document: Mapping[str, Any]) -> Mapping[str, Any]:
    if document.get("kind") == "Pod":
        metadata = document.get("metadata") or {}
    elif document.get("kind") == "CronJob":
        metadata = (((document.get("spec") or {}).get("jobTemplate") or {}).get("spec") or {}).get("template", {}).get("metadata", {})
    else:
        metadata = ((document.get("spec") or {}).get("template") or {}).get("metadata", {})
    labels = metadata.get("labels", {}) if isinstance(metadata, Mapping) else {}
    return labels if isinstance(labels, Mapping) else {}


def workload_documents(documents: Iterable[Any]) -> list[Mapping[str, Any]]:
    return [doc for doc in documents if isinstance(doc, Mapping) and doc.get("kind") in _WORKLOAD_KINDS]


def all_containers(document: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    spec = pod_spec(document)
    if spec is None:
        return []
    result: list[tuple[str, Mapping[str, Any]]] = []
    for field in ("containers", "initContainers"):
        containers = spec.get(field, [])
        if isinstance(containers, list):
            result.extend((field, item) for item in containers if isinstance(item, Mapping))
    return result


def get_path(value: Any, path: list[Any]) -> Any:
    current = value
    for segment in path:
        if isinstance(current, Mapping):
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


def manifest_structural_checks(text: str, rel: str) -> tuple[list[CheckResult], list[Any]]:
    """Validate apiVersion/kind/metadata and basic workload container shape."""

    documents, parse_error = load_manifest_documents(text)
    checks: list[CheckResult] = []
    parse_passed = parse_error is None
    checks.append(
        CheckResult(
            "structure.kubernetes.yaml_parse",
            parse_passed,
            "Kubernetes YAML stream parsed" if parse_passed else f"Kubernetes YAML did not parse: {parse_error}",
            evidence={"file": rel},
        )
    )
    if not parse_passed:
        return checks, []

    nonempty = bool(documents)
    checks.append(
        CheckResult(
            "structure.kubernetes.at_least_one_document",
            nonempty,
            "manifest contains at least one document" if nonempty else "manifest contains no documents",
            evidence={"file": rel},
        )
    )

    field_errors: list[str] = []
    for index, document in enumerate(documents):
        label = f"document {index}"
        if not isinstance(document, Mapping):
            field_errors.append(f"{label} is not a mapping")
            continue
        kind = document.get("kind", "<missing>")
        label = f"{kind} document {index}"
        if not isinstance(document.get("apiVersion"), str) or not document.get("apiVersion"):
            field_errors.append(f"{label} is missing apiVersion")
        if not isinstance(document.get("kind"), str) or not document.get("kind"):
            field_errors.append(f"{label} is missing kind")
        metadata = document.get("metadata")
        if not isinstance(metadata, Mapping) or not isinstance(metadata.get("name"), str) or not metadata.get("name"):
            field_errors.append(f"{label} is missing metadata.name")
    checks.append(
        CheckResult(
            "structure.kubernetes.required_object_fields",
            not field_errors,
            "all objects have apiVersion, kind, and metadata.name" if not field_errors else "; ".join(field_errors),
            evidence={"file": rel, "errors": field_errors},
        )
    )

    container_errors: list[str] = []
    workloads = workload_documents(documents)
    for document in workloads:
        name = (document.get("metadata") or {}).get("name", "<unnamed>")
        containers = all_containers(document)
        if not containers:
            container_errors.append(f"{document.get('kind')} {name!r} has no containers")
            continue
        for field, container in containers:
            container_name = container.get("name", "<unnamed>")
            if not isinstance(container.get("name"), str) or not container.get("name"):
                container_errors.append(f"{document.get('kind')} {name!r} has a {field} entry without name")
            if not isinstance(container.get("image"), str) or not container.get("image"):
                container_errors.append(f"container {container_name!r} in {name!r} is missing image")
    checks.append(
        CheckResult(
            "structure.kubernetes.workload_container_shape",
            not container_errors,
            "workload containers have name and image" if not container_errors else "; ".join(container_errors),
            evidence={"file": rel, "errors": container_errors},
        )
    )
    return checks, documents


def _strict_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, Mapping):
        return set(left) == set(right) and all(_strict_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def _documents_of_kind(documents: list[Any], kind: str | None) -> list[Mapping[str, Any]]:
    return [
        document
        for document in documents
        if isinstance(document, Mapping) and (kind is None or document.get("kind") == kind)
    ]


def evaluate_kubernetes_expectation(expectation: Mapping[str, Any], documents: list[Any]) -> CheckResult:
    """Evaluate a Kubernetes-specific machine-readable expectation."""

    check_id = str(expectation["id"])
    check_type = expectation["type"]

    if check_type == "k8s_value":
        kind = expectation.get("kind")
        if kind is not None and not isinstance(kind, str):
            raise ValueError(f"expectation {check_id!r} kind must be a string")
        path = expectation.get("path")
        if not isinstance(path, list) or not path:
            raise ValueError(f"expectation {check_id!r} requires a non-empty path list")
        candidates = _documents_of_kind(documents, kind)
        values = [get_path(document, path) for document in candidates]
        values = [value for value in values if value is not _MISSING]
        if "equals" in expectation:
            expected = expectation["equals"]
            passed = any(_strict_equal(value, expected) for value in values)
            message_suffix = f"path {path!r} equals {expected!r}"
        elif "pattern" in expectation:
            pattern = expectation["pattern"]
            if not isinstance(pattern, str):
                raise ValueError(f"expectation {check_id!r} pattern must be a string")
            regex = re.compile(pattern)
            passed = any(isinstance(value, str) and regex.fullmatch(value) for value in values)
            message_suffix = f"path {path!r} matches {pattern!r}"
        else:
            passed = bool(values)
            message_suffix = f"path {path!r} exists"
        return CheckResult(
            check_id,
            passed,
            f"Kubernetes {message_suffix}" if passed else f"Kubernetes expectation failed: {message_suffix}",
            evidence={"kind": kind, "path": path, "observed_values": values[:5]},
        )

    if check_type == "k8s_no_latest_tag":
        offenders: list[str] = []
        for document in workload_documents(documents):
            workload_name = (document.get("metadata") or {}).get("name", "<unnamed>")
            for _field, container in all_containers(document):
                image = container.get("image", "")
                if not isinstance(image, str) or image_uses_latest(image):
                    offenders.append(f"{workload_name}/{container.get('name', '<unnamed>')}:{image}")
        passed = not offenders
        return CheckResult(
            check_id,
            passed,
            "no workload image uses implicit or explicit latest" if passed else "one or more workload images use latest or no tag",
            evidence={"offenders": offenders},
        )

    if check_type == "k8s_resources":
        offenders: list[dict[str, Any]] = []
        for document in workload_documents(documents):
            workload_name = (document.get("metadata") or {}).get("name", "<unnamed>")
            for _field, container in all_containers(document):
                resources = container.get("resources")
                missing: list[str] = []
                for section in ("requests", "limits"):
                    values = resources.get(section) if isinstance(resources, Mapping) else None
                    for resource in ("cpu", "memory"):
                        if not isinstance(values, Mapping) or resource not in values:
                            missing.append(f"{section}.{resource}")
                if missing:
                    offenders.append(
                        {
                            "workload": workload_name,
                            "container": container.get("name", "<unnamed>"),
                            "missing": missing,
                        }
                    )
        passed = not offenders
        return CheckResult(
            check_id,
            passed,
            "all containers declare cpu and memory requests/limits" if passed else "one or more containers lack complete resources",
            evidence={"offenders": offenders},
        )

    if check_type == "k8s_container_security":
        offenders: list[dict[str, Any]] = []
        for document in workload_documents(documents):
            workload_name = (document.get("metadata") or {}).get("name", "<unnamed>")
            spec = pod_spec(document) or {}
            pod_security = spec.get("securityContext", {}) if isinstance(spec, Mapping) else {}
            for _field, container in all_containers(document):
                security = container.get("securityContext")
                security = security if isinstance(security, Mapping) else {}
                problems: list[str] = []
                run_as_non_root = security.get("runAsNonRoot", pod_security.get("runAsNonRoot"))
                if run_as_non_root is not True:
                    problems.append("runAsNonRoot is not true")
                if security.get("allowPrivilegeEscalation") is not False:
                    problems.append("allowPrivilegeEscalation is not false")
                capabilities = security.get("capabilities")
                drop = capabilities.get("drop") if isinstance(capabilities, Mapping) else None
                if not isinstance(drop, list) or "ALL" not in drop:
                    problems.append("capabilities.drop does not include ALL")
                if problems:
                    offenders.append(
                        {
                            "workload": workload_name,
                            "container": container.get("name", "<unnamed>"),
                            "problems": problems,
                        }
                    )
        passed = not offenders
        return CheckResult(
            check_id,
            passed,
            "containers enforce non-root, no privilege escalation, and drop ALL capabilities" if passed else "one or more containers violate required securityContext constraints",
            evidence={"offenders": offenders},
        )

    if check_type == "k8s_service_selector_matches":
        workloads = workload_documents(documents)
        unmatched: list[dict[str, Any]] = []
        services = _documents_of_kind(documents, "Service")
        for service in services:
            name = (service.get("metadata") or {}).get("name", "<unnamed>")
            selector = (service.get("spec") or {}).get("selector")
            if not isinstance(selector, Mapping) or not selector:
                unmatched.append({"service": name, "reason": "selector is missing or empty"})
                continue
            matched = False
            for workload in workloads:
                labels = pod_labels(workload)
                if labels and all(labels.get(key) == value for key, value in selector.items()):
                    matched = True
                    break
            if not matched:
                unmatched.append({"service": name, "selector": dict(selector)})
        passed = bool(services) and not unmatched
        return CheckResult(
            check_id,
            passed,
            "every Service selector matches workload pod labels" if passed else "no Service or at least one Service selector matches no workload pod labels",
            evidence={"unmatched": unmatched, "service_count": len(services)},
        )

    raise ValueError(f"unsupported Kubernetes expectation type {check_type!r}")
