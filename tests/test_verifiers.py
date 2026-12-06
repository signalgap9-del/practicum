from __future__ import annotations

from pathlib import Path

import pytest

from practicum.task import load_task
from practicum.verifiers.dockerfile import (
    dockerfile_structural_checks,
    image_uses_latest,
)
from practicum.verifiers.github_actions import (
    load_workflow,
    workflow_structural_checks,
)
from practicum.verifiers.infra import InfrastructureConfigVerifier
from practicum.verifiers.kubernetes import (
    evaluate_kubernetes_expectation,
    load_manifest_documents,
)
from practicum.verifiers.opentofu import lookup_body_path, parse_hcl
from practicum.yamlutil import load_yaml_all


def test_github_actions_on_key_remains_literal() -> None:
    text = "name: ci\non:\n  push:\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ok\n"
    document, error = load_workflow(text)
    assert error is None
    assert isinstance(document, dict)
    assert "on" in document
    assert True not in document

    checks, _ = workflow_structural_checks(text, "workflow.yml")
    assert all(check.passed for check in checks)


def test_dockerfile_structural_lint_catches_broken_input(fixture_suite: Path) -> None:
    text = (fixture_suite / "dockerfile-latest-no-user" / "input" / "Dockerfile").read_text(encoding="utf-8")
    checks, _instructions = dockerfile_structural_checks(text, "Dockerfile")
    by_id = {check.check_id: check for check in checks}
    assert by_id["structure.dockerfile.parse"].passed
    assert not by_id["lint.dockerfile.no_latest_base_image"].passed
    assert not by_id["lint.dockerfile.nonroot_user"].passed
    assert image_uses_latest("python")
    assert image_uses_latest("python:latest")
    assert not image_uses_latest("python:3.12-slim")
    assert not image_uses_latest("scratch")


def test_kubernetes_service_selector_relational_check() -> None:
    text = """---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: app
spec:
  template:
    metadata:
      labels:
        app: right
    spec:
      containers:
        - name: app
          image: example/app:1
---
apiVersion: v1
kind: Service
metadata:
  name: app
spec:
  selector:
    app: wrong
"""
    documents, error = load_manifest_documents(text)
    assert error is None
    result = evaluate_kubernetes_expectation(
        {"id": "test.selector", "type": "k8s_service_selector_matches"}, documents
    )
    assert not result.passed


def test_opentofu_parser_supports_nested_required_provider_shape() -> None:
    body = parse_hcl(
        '''terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source = "hashicorp/aws"
      version = ">= 5.0"
    }
  }
}
'''
    )
    terraform = body.blocks[0]
    assert lookup_body_path(terraform.body, ["required_version"]) == ">= 1.6.0"
    assert lookup_body_path(terraform.body, ["required_providers", "aws", "version"]) == ">= 5.0"


def test_independent_verifier_flags_original_broken_fixture(fixture_suite: Path) -> None:
    task = load_task(fixture_suite / "k8s-service-selector-mismatch")
    result = InfrastructureConfigVerifier().verify(task, fixture_suite / "k8s-service-selector-mismatch" / "input")
    assert result.completed
    assert not result.passed
    assert result.passed_count > 0
    assert any(check.check_id == "k8s.service-selector-matches-workload" and not check.passed for check in result.checks)


def test_invalid_yaml_is_normalized_to_value_error() -> None:
    with pytest.raises(ValueError, match="invalid YAML"):
        load_yaml_all("root: [unclosed\n")



def test_invalid_workflow_yaml_is_structural_failure_not_exception() -> None:
    document, error = load_workflow("root: [unclosed\n")
    assert document is None
    assert error is not None
    assert "invalid YAML" in error


def test_invalid_kubernetes_yaml_is_structural_failure_not_exception() -> None:
    documents, error = load_manifest_documents("root: [unclosed\n")
    assert documents == []
    assert error is not None
    assert "invalid YAML" in error
