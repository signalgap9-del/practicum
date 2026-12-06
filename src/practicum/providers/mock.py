"""Deterministic rule-based mock repair provider.

This provider exists so the harness, evidence format, isolation model, verifier
loop, and CLI can be exercised offline.  It is not an intelligent solver and it
is not evidence of model quality.  It implements a small set of infrastructure
repair rules using only the provider-visible goal, never the verifier oracle.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping
from typing import Any

from ..errors import ProviderError
from ..models import PatchProposal
from ..patch import make_multi_file_update_patch
from ..verifiers.dockerfile import parse_dockerfile
from ..verifiers.kubernetes import pod_spec
from ..verifiers.opentofu import HclParseError, parse_hcl
from ..yamlutil import dump_yaml, dump_yaml_all, load_yaml, load_yaml_all
from .base import SolverContext, SolverProvider


def _desired(context: SolverContext) -> Mapping[str, Any]:
    desired = context.task.goal.get("desired", {})
    if not isinstance(desired, Mapping):
        raise ProviderError("goal.desired must be a mapping")
    return desired


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _repair_github_actions_text(text: str, desired: Mapping[str, Any], actions: list[str]) -> str:
    try:
        document = load_yaml(text)
    except ValueError as exc:
        raise ProviderError(f"mock provider cannot repair unparsable workflow YAML: {exc}") from exc
    if not isinstance(document, dict):
        raise ProviderError("mock provider requires workflow YAML root to be a mapping")

    changed = False
    workflow_name = desired.get("workflow_name")
    if isinstance(workflow_name, str) and workflow_name and document.get("name") != workflow_name:
        document["name"] = workflow_name
        changed = True
        actions.append("set workflow name")

    if "on" not in document or document.get("on") is None or document.get("on") == "":
        triggers = desired.get(
            "triggers",
            {"push": {"branches": ["main"]}, "pull_request": {}},
        )
        if not isinstance(triggers, Mapping):
            raise ProviderError("desired triggers must be a mapping")
        document["on"] = copy.deepcopy(dict(triggers))
        changed = True
        actions.append("restore workflow triggers")

    desired_permissions = desired.get("permissions", {})
    if desired_permissions:
        if not isinstance(desired_permissions, Mapping):
            raise ProviderError("desired permissions must be a mapping")
        current = copy.deepcopy(_mapping(document.get("permissions")))
        updated = copy.deepcopy(current)
        for key, value in desired_permissions.items():
            if updated.get(key) != value:
                updated[key] = copy.deepcopy(value)
        if updated != current:
            document["permissions"] = updated
            changed = True
            actions.append("apply least-privilege workflow permissions")

    desired_concurrency = desired.get("concurrency")
    if desired_concurrency is not None and document.get("concurrency") != desired_concurrency:
        if not isinstance(desired_concurrency, Mapping):
            raise ProviderError("desired concurrency must be a mapping")
        document["concurrency"] = copy.deepcopy(dict(desired_concurrency))
        changed = True
        actions.append("add workflow concurrency control")

    jobs = document.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        raise ProviderError("mock provider requires a non-empty jobs mapping")

    timeout = desired.get("timeout_minutes")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 1):
        raise ProviderError("desired timeout_minutes must be a positive integer")
    environment = desired.get("environment")
    if environment is not None and not isinstance(environment, str):
        raise ProviderError("desired environment must be a string")

    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            raise ProviderError(f"job {job_id!r} must be a mapping")
        if "runs-on" not in job and "runs_on" in job:
            job["runs-on"] = job.pop("runs_on")
            changed = True
            actions.append(f"normalize runs_on key for job {job_id}")
        if timeout is not None and job.get("timeout-minutes") != timeout:
            job["timeout-minutes"] = timeout
            changed = True
            actions.append(f"set timeout for job {job_id}")
        if environment and job.get("environment") != environment:
            job["environment"] = environment
            changed = True
            actions.append(f"set deployment environment for job {job_id}")

    return dump_yaml(document) if changed else text


def _repair_github_actions(context: SolverContext, actions: list[str]) -> dict[str, tuple[str, str]]:
    desired = _desired(context)
    updates: dict[str, tuple[str, str]] = {}
    for rel, old in context.read_task_files().items():
        new = _repair_github_actions_text(old, desired, actions)
        if new != old:
            updates[rel] = (old, new)
    return updates


def _canonical_instruction_text(entries: list[list[str]]) -> str:
    lines = []
    for instruction, arguments in entries:
        lines.append((instruction + (" " + arguments if arguments else "")).rstrip())
    return "\n".join(lines) + "\n"


def _repair_dockerfile_text(text: str, desired: Mapping[str, Any], actions: list[str]) -> str:
    instructions, errors = parse_dockerfile(text)
    if errors:
        raise ProviderError("mock provider cannot repair a Dockerfile with parser errors: " + "; ".join(errors))
    if not instructions:
        raise ProviderError("mock provider requires at least one Dockerfile instruction")

    entries = [[item.instruction, item.arguments] for item in instructions]

    base_image = desired.get("base_image")
    if base_image is not None and (not isinstance(base_image, str) or not base_image.strip()):
        raise ProviderError("desired base_image must be a non-empty string")
    if isinstance(base_image, str):
        for entry in entries:
            if entry[0] == "FROM":
                parts = entry[1].split(None, 1)
                current = parts[0] if parts else ""
                suffix = " " + parts[1] if len(parts) > 1 else ""
                if current != base_image:
                    entry[1] = base_image + suffix
                    actions.append("pin base image")

    if desired.get("replace_add", True):
        for entry in entries:
            if entry[0] == "ADD":
                entry[0] = "COPY"
                actions.append("replace ADD with COPY for local files")

    port = desired.get("port")
    if port is not None:
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ProviderError("desired port must be an integer in [1, 65535]")
        expose_value = str(port)
        expose_indexes = [index for index, entry in enumerate(entries) if entry[0] == "EXPOSE"]
        if expose_indexes:
            index = expose_indexes[-1]
            if entries[index][1] != expose_value:
                entries[index][1] = expose_value
                actions.append("correct EXPOSE port")
        else:
            insert_at = next(
                (index for index, entry in enumerate(entries) if entry[0] in {"USER", "CMD", "ENTRYPOINT"}),
                len(entries),
            )
            entries.insert(insert_at, ["EXPOSE", expose_value])
            actions.append("add EXPOSE port")

    user = desired.get("user")
    if user is not None:
        if not isinstance(user, str) or not user.strip() or user in {"root", "0"}:
            raise ProviderError("desired user must be a non-root user name")
        user_indexes = [index for index, entry in enumerate(entries) if entry[0] == "USER"]
        if user_indexes:
            index = user_indexes[-1]
            if entries[index][1] != user:
                entries[index][1] = user
                actions.append("set non-root USER")
        else:
            insert_at = next(
                (index for index, entry in enumerate(entries) if entry[0] in {"CMD", "ENTRYPOINT"}),
                len(entries),
            )
            entries.insert(insert_at, ["USER", user])
            actions.append("add non-root USER")

    desired_cmd = desired.get("cmd")
    has_execution = any(entry[0] in {"CMD", "ENTRYPOINT"} for entry in entries)
    if desired_cmd is not None and not has_execution:
        if isinstance(desired_cmd, list) and all(isinstance(item, str) for item in desired_cmd):
            cmd_text = json.dumps(desired_cmd, separators=(",", ":"))
        elif isinstance(desired_cmd, str) and desired_cmd.strip():
            cmd_text = desired_cmd.strip()
        else:
            raise ProviderError("desired cmd must be a non-empty string or list of strings")
        entries.append(["CMD", cmd_text])
        actions.append("add container execution command")

    new_text = _canonical_instruction_text(entries)
    return new_text if new_text != text else text


def _repair_dockerfile(context: SolverContext, actions: list[str]) -> dict[str, tuple[str, str]]:
    desired = _desired(context)
    updates: dict[str, tuple[str, str]] = {}
    for rel, old in context.read_task_files().items():
        new = _repair_dockerfile_text(old, desired, actions)
        if new != old:
            updates[rel] = (old, new)
    return updates


def _deep_merge_missing_or_different(current: Any, desired: Any) -> tuple[Any, bool]:
    if isinstance(current, dict) and isinstance(desired, Mapping):
        changed = False
        merged = copy.deepcopy(current)
        for key, value in desired.items():
            new_value, child_changed = _deep_merge_missing_or_different(merged.get(key), value)
            if child_changed:
                merged[key] = new_value
                changed = True
        return merged, changed
    if current != desired:
        return copy.deepcopy(desired), True
    return current, False


def _repair_kubernetes_text(text: str, desired: Mapping[str, Any], actions: list[str]) -> str:
    try:
        documents = load_yaml_all(text)
    except ValueError as exc:
        raise ProviderError(f"mock provider cannot repair unparsable Kubernetes YAML: {exc}") from exc
    documents = [document for document in documents if document is not None]
    changed = False

    target_container = desired.get("container_name")
    if target_container is not None and not isinstance(target_container, str):
        raise ProviderError("desired container_name must be a string")
    desired_image = desired.get("image")
    if desired_image is not None and not isinstance(desired_image, str):
        raise ProviderError("desired image must be a string")
    desired_port = desired.get("port")
    if desired_port is not None and (
        isinstance(desired_port, bool) or not isinstance(desired_port, int) or not 1 <= desired_port <= 65535
    ):
        raise ProviderError("desired port must be an integer in [1, 65535]")

    for document in documents:
        if not isinstance(document, dict):
            continue
        kind = document.get("kind")
        spec = pod_spec(document)
        if spec is not None:
            containers = spec.get("containers", []) if isinstance(spec, dict) else []
            if not isinstance(containers, list):
                raise ProviderError("containers must be a list")
            for container in containers:
                if not isinstance(container, dict):
                    continue
                if target_container and container.get("name") != target_container:
                    continue
                if desired_image and container.get("image") != desired_image:
                    container["image"] = desired_image
                    changed = True
                    actions.append("pin container image")
                if desired_port is not None:
                    ports = container.setdefault("ports", [])
                    if not isinstance(ports, list):
                        raise ProviderError("container ports must be a list")
                    if ports and isinstance(ports[0], dict):
                        if ports[0].get("containerPort") != desired_port:
                            ports[0]["containerPort"] = desired_port
                            changed = True
                            actions.append("set container port")
                    elif not ports:
                        ports.append({"containerPort": desired_port})
                        changed = True
                        actions.append("set container port")
                if "resources" in desired:
                    merged, resource_changed = _deep_merge_missing_or_different(
                        container.get("resources", {}), desired["resources"]
                    )
                    if resource_changed:
                        container["resources"] = merged
                        changed = True
                        actions.append("set container resource requests/limits")
                if "security_context" in desired:
                    merged, security_changed = _deep_merge_missing_or_different(
                        container.get("securityContext", {}), desired["security_context"]
                    )
                    if security_changed:
                        container["securityContext"] = merged
                        changed = True
                        actions.append("set container securityContext")
            if "pod_security_context" in desired and isinstance(spec, dict):
                merged, pod_security_changed = _deep_merge_missing_or_different(
                    spec.get("securityContext", {}), desired["pod_security_context"]
                )
                if pod_security_changed:
                    spec["securityContext"] = merged
                    changed = True
                    actions.append("set pod securityContext")

        if kind == "Service" and "selector" in desired:
            selector = desired["selector"]
            if not isinstance(selector, Mapping) or not selector:
                raise ProviderError("desired selector must be a non-empty mapping")
            service_spec = document.setdefault("spec", {})
            if not isinstance(service_spec, dict):
                raise ProviderError("Service spec must be a mapping")
            if service_spec.get("selector") != dict(selector):
                service_spec["selector"] = copy.deepcopy(dict(selector))
                changed = True
                actions.append("align Service selector with workload labels")

    return dump_yaml_all(documents) if changed else text


def _repair_kubernetes(context: SolverContext, actions: list[str]) -> dict[str, tuple[str, str]]:
    desired = _desired(context)
    updates: dict[str, tuple[str, str]] = {}
    for rel, old in context.read_task_files().items():
        new = _repair_kubernetes_text(old, desired, actions)
        if new != old:
            updates[rel] = (old, new)
    return updates


def _matching_brace(text: str, open_index: int) -> int:
    depth = 0
    in_string = False
    escaped = False
    in_line_comment = False
    in_block_comment = False
    index = open_index
    while index < len(text):
        char = text[index]
        pair = text[index : index + 2]
        if in_line_comment:
            if char == "\n":
                in_line_comment = False
            index += 1
            continue
        if in_block_comment:
            if pair == "*/":
                in_block_comment = False
                index += 2
            else:
                index += 1
            continue
        if in_string:
            if char == '"' and not escaped:
                in_string = False
            elif char == "\\" and not escaped:
                escaped = True
            else:
                escaped = False
            index += 1
            continue
        if pair == "//" or char == "#":
            in_line_comment = True
            index += 2 if pair == "//" else 1
            continue
        if pair == "/*":
            in_block_comment = True
            index += 2
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise ProviderError("could not find matching closing brace while editing HCL")


def _block_span(text: str, header_pattern: str) -> tuple[int, int, int]:
    match = re.search(header_pattern, text, flags=re.MULTILINE)
    if not match:
        raise ProviderError(f"mock provider could not find HCL block matching {header_pattern!r}")
    open_index = text.find("{", match.start(), match.end() + 1)
    if open_index < 0:
        open_index = text.find("{", match.end())
    if open_index < 0:
        raise ProviderError(f"HCL block matching {header_pattern!r} has no opening brace")
    close_index = _matching_brace(text, open_index)
    return open_index, close_index, match.start()


def _insert_before_block_close(text: str, open_index: int, close_index: int, attribute_line: str) -> str:
    line_start = text.rfind("\n", 0, close_index) + 1
    closing_indent = text[line_start:close_index]
    if closing_indent.strip():
        raise ProviderError("mock provider only inserts into HCL blocks whose closing brace starts a line")
    insertion = closing_indent + "  " + attribute_line + "\n"
    return text[:line_start] + insertion + text[line_start:]


def _replace_or_insert_string_attribute(
    text: str,
    block_header_pattern: str,
    attribute: str,
    value: str,
) -> tuple[str, bool]:
    open_index, close_index, _ = _block_span(text, block_header_pattern)
    inner = text[open_index + 1 : close_index]
    attribute_re = re.compile(rf"(?m)^(?P<indent>\s*){re.escape(attribute)}\s*=\s*\"[^\"]*\"\s*$")
    match = attribute_re.search(inner)
    encoded = json.dumps(value)
    if match:
        replacement = f"{match.group('indent')}{attribute} = {encoded}"
        new_inner = inner[: match.start()] + replacement + inner[match.end() :]
        if new_inner == inner:
            return text, False
        return text[: open_index + 1] + new_inner + text[close_index:], True
    return _insert_before_block_close(text, open_index, close_index, f"{attribute} = {encoded}"), True


def _repair_tofu_text(text: str, desired: Mapping[str, Any], actions: list[str]) -> str:
    new_text = text

    required_version = desired.get("required_version")
    if required_version is not None:
        if not isinstance(required_version, str) or not required_version.strip():
            raise ProviderError("desired required_version must be a non-empty string")
        new_text, changed = _replace_or_insert_string_attribute(
            new_text, r"(?m)^terraform\s*\{\s*$", "required_version", required_version
        )
        if changed:
            actions.append("pin OpenTofu required_version")

    provider_name = desired.get("provider_name")
    provider_version = desired.get("provider_version")
    if provider_version is not None:
        if not isinstance(provider_name, str) or not provider_name:
            raise ProviderError("provider_version requires desired provider_name")
        if not isinstance(provider_version, str) or not provider_version.strip():
            raise ProviderError("desired provider_version must be a non-empty string")
        pattern = rf"(?m)^\s*{re.escape(provider_name)}\s*=\s*\{{\s*$"
        new_text, changed = _replace_or_insert_string_attribute(
            new_text, pattern, "version", provider_version
        )
        if changed:
            actions.append(f"pin provider {provider_name} version")

    admin_cidr = desired.get("admin_cidr")
    if admin_cidr is not None:
        if not isinstance(admin_cidr, str) or not re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}/\d{1,2}", admin_cidr):
            raise ProviderError("desired admin_cidr must be an IPv4 CIDR string")
        # Only rewrite an ingress block that is actually an administration
        # ingress (port 22 in this fixture family).  Egress may legitimately
        # use a broad CIDR and must not be rewritten as a side effect.
        replaced = False
        for match in list(re.finditer(r"(?m)^\s*ingress\s*\{\s*$", new_text)):
            try:
                open_index, close_index, _ = _block_span(new_text[match.start() :], r"(?m)^\s*ingress\s*\{\s*$")
            except ProviderError:
                continue
            open_index += match.start()
            close_index += match.start()
            inner = new_text[open_index + 1 : close_index]
            if not re.search(r"(?m)^\s*from_port\s*=\s*22\s*$", inner):
                continue
            cidr_re = re.compile(r"(cidr_blocks\s*=\s*\[\s*)\"0\.0\.0\.0/0\"(\s*\])")
            new_inner, count = cidr_re.subn(lambda cidr: f'{cidr.group(1)}"{admin_cidr}"{cidr.group(2)}', inner, count=1)
            if count:
                new_text = new_text[: open_index + 1] + new_inner + new_text[close_index:]
                replaced = True
                break
        if replaced:
            actions.append("restrict open administration CIDR")

    try:
        parse_hcl(new_text)
    except HclParseError as exc:
        raise ProviderError(f"mock provider generated invalid HCL and refused the proposal: {exc}") from exc
    return new_text if new_text != text else text


def _repair_tofu(context: SolverContext, actions: list[str]) -> dict[str, tuple[str, str]]:
    desired = _desired(context)
    updates: dict[str, tuple[str, str]] = {}
    for rel, old in context.read_task_files().items():
        new = _repair_tofu_text(old, desired, actions)
        if new != old:
            updates[rel] = (old, new)
    return updates


class MockRepairProvider(SolverProvider):
    """Deterministic offline provider implementing narrow fixture repair rules."""

    name = "mock-rulebased/v0.1"

    def propose(self, context: SolverContext) -> PatchProposal:
        actions: list[str] = []
        if context.task.kind == "github-actions":
            updates = _repair_github_actions(context, actions)
        elif context.task.kind == "dockerfile":
            updates = _repair_dockerfile(context, actions)
        elif context.task.kind == "kubernetes":
            updates = _repair_kubernetes(context, actions)
        elif context.task.kind == "opentofu":
            updates = _repair_tofu(context, actions)
        else:
            raise ProviderError(f"mock provider does not support task kind {context.task.kind!r}")

        diff = make_multi_file_update_patch(updates)
        if not diff:
            feedback = "; ".join(context.verifier_feedback) if context.verifier_feedback else "no verifier feedback"
            raise ProviderError(
                "mock provider has no further deterministic repair to propose "
                f"on iteration {context.iteration}; {feedback}"
            )

        # Stable, content-derived pseudo-latency/cost values are placeholders
        # for provider accounting.  They are not measurements of a real model.
        cost = round((len(diff.encode("utf-8")) / 1_000_000) * 0.0, 8)
        return PatchProposal(
            diff=diff,
            rationale="deterministic offline repair rules: " + ", ".join(dict.fromkeys(actions)),
            provider=self.name,
            model=None,
            cost_usd=cost,
            metadata={
                "deterministic": True,
                "offline": True,
                "repair_actions": list(dict.fromkeys(actions)),
                "uses_verifier_expectations": False,
                "cost_model": "zero-cost local placeholder; not provider pricing",
            },
        )
