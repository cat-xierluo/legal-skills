#!/usr/bin/env python3
"""Validate a legal-skill-evaluation package with only the Python standard library."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import sys
import zipfile
import zlib
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from evaluation_run_ledger import RunLedger, RunLedgerError, canonical_hash


CONSTRAINT_COVERAGE = "EVAL-REPORT-COVERAGE"
CONSTRAINT_BINDING = "EVAL-EVIDENCE-BINDING"
CONSTRAINT_CLOSURE = "EVAL-CLOSURE"
CONSTRAINT_IDS = [CONSTRAINT_COVERAGE, CONSTRAINT_BINDING, CONSTRAINT_CLOSURE]
CASE_TYPES = {"familiar", "peer-unfamiliar", "missing-context"}
CURRENT_SCHEMA = "1.5"
DIMENSION_IDS = {f"DIM-{index}" for index in range(1, 7)}
TASTE_IDS = {f"TASTE-{index}" for index in range(1, 9)}
REGRESSION_CHECKS = ("fail_to_pass", "pass_to_pass")
UNSCORED_STATUSES = ("not-applicable", "not-verified")
DELIVERY_STAGE_STATUSES = ("met", "partial", "not-met", "not-verified")
RECOMMENDATIONS = {"enter-workflow", "revise-and-retest", "blocked", "adopt-with-notes"}
WORKFLOW_RECOMMENDATIONS = {"enter-workflow", "adopt-with-notes"}
FORMAL_MARKERS = {
    "HARNESS_REVIEW_VERIFIED",
    "INSTRUCTION_STABILITY_VERIFIED",
    "DOMAIN_VERIFIED",
}
EVIDENCE_MARKERS = FORMAL_MARKERS | {"NOT_VERIFIED"}
CANDIDATE_HASH_SCOPES = {"full-directory", "git-tracked"}
CASE_BINDINGS = {"current-candidate", "historical-unbound"}
FINDING_DISPOSITIONS = {"false-positive", "not-applicable", "out-of-scope"}
STATUS_BY_FIELD = {
    "harness_status": {"HARNESS_REVIEW_VERIFIED", "NOT_VERIFIED"},
    "instruction_stability_status": {
        "INSTRUCTION_STABILITY_VERIFIED",
        "NOT_VERIFIED",
    },
    "domain_status": {"DOMAIN_VERIFIED", "NOT_VERIFIED"},
}
IGNORED_PARTS = {".git", "__pycache__", ".DS_Store"}
# Opaque receipt identifiers such as "receipt:zip-sha256" are traced outside the evidence root.
RECEIPT_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")
MANIFEST_ENTRY_FIELDS = {"path", "sha256"}
# Before parked findings allow limited adoption, a usage condition must state an affirmative review
# requirement. Anything that only mentions review, leaves the decision open, or waives review fails closed.
REVIEW_REQUIRED = re.compile(
    r"(?:须|必须|必需|需要|需|应当|应该|应|一律)[^。；，,]{0,10}(?:复核|人工)"
    r"|(?:每次|每份|每项|所有|任何|一律|均|都|须|需|应|必须|要)[^。；，,]{0,6}(?:经|经过|通过)[^。；，,]{0,6}(?:复核|人工)"
    r"|(?:复核|人工)[^。；，,]{0,8}(?:后|方可|才能|合格|通过|前提|条件)"
    r"|(?:复核|人工)[^。；，,]{0,6}(?:不得|不能|不可|严禁|禁止|勿)"
    r"|\b(?:must|shall|required to|needs? to be|has to be)\b[^.;；。]{0,24}\breview"
    r"|\breview(?:ed|al)?\s+by\b"
    r"|\breview(?:ed|al)?\b[^.;；。]{0,16}\bapproved by\b"
    r"|\bsubject to\b[^.;；。]{0,24}\breview"
    r"|\brequire[sd]?\b[^.;；。]{0,16}\breview"
    r"|\breview\b[^.;；。]{0,16}\b(?:required|mandatory)\b",
    re.IGNORECASE,
)
# A statement that review already happened describes the past, not a requirement for future outputs.
REVIEW_COMPLETED = re.compile(
    r"(?:已经|业经|曾|均已|此前|已)[^。；，,]{0,3}(?:复核|人工)"
    r"|\b(?:already|previously|was|were|has been|have been|had been)\b[^.;；。]{0,12}\breviewed\b",
    re.IGNORECASE,
)
# A prohibition attached to the review term makes review a precondition even when a negation precedes it.
REVIEW_GATE = re.compile(r"(?:复核|人工)[^。；，,]{0,6}(?:不得|不能|不可|严禁|禁止|勿)")
# Wording that leaves whether to review to somebody's decision, the situation, or an uncertain modality.
REVIEW_OPTIONAL = re.compile(
    r"是否|与否|视情况|酌情|自行决定|由[^。；，,]{0,10}决定|取决于|按情况|视[^。；，,]{0,4}而定|不强求|非强制|建议|可考虑|随意|任意"
    r"|\b(?:might|could|may|maybe|perhaps|possibly|probably|likely|appears?|seems?|should|would|discretion|optional|optionally"
    r"|if needed|as needed|where appropriate|when necessary|may be|can be)\b",
    re.IGNORECASE,
)
# A negation or waiver around the review term, unless the gate above turns it into a precondition.
NEGATED_REVIEW = re.compile(
    r"(?:不|未|没|无|非|免)[^。；，,]{0,2}(?:复核|人工)"
    r"|无需|无须|不必|不需|没有|免除|免复核|不要求|非必需|不经|未经|没经|可不|略过|跳过"
    r"|(?:复核|人工)[^。；，,]{0,8}(?:可选|可省|省略|非必需|不必要|不需要|不必|不是必须|非必须|可免|可跳过|可略)"
    r"|\b(?:no|not|without|never|skip|skips|skipped|skipping|waive|waived|waiver|exempt|exempted|exemption|dispense|dispensed|dispensing|unreviewed)\b[^.;；。]{0,24}\breview"
    r"|\breview\b[^.;；。]{0,24}\b(?:not|never|optional|unnecessary|unneeded|waived|skipped|exempt|exemption|discretion)\b",
    re.IGNORECASE,
)


class GateInputError(Exception):
    """Raised when the input cannot be parsed as an evaluation package."""


class ReceiptError(GateInputError):
    """A schema 1.5 run receipt that cannot support its planned deliverable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


CHECK_FIELDS = {
    "text": {"contains_all", "contains_none"},
    "json": {"equals"},
    "same_bytes": {"same_as"},
    "zip": {"members_all", "member_contains_all"},
}
CHECK_READ_LIMIT = 16 * 1024 * 1024


def emit(payload: dict[str, Any], exit_code: int) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    raise SystemExit(exit_code)


def is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    return all(char in "0123456789abcdefABCDEF" for char in value)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_evidence_path(root: Path, raw_path: Any, *, relative_only: bool = False) -> Path:
    if not nonempty_text(raw_path):
        raise GateInputError("evidence path must be a non-empty string")
    if relative_only and Path(raw_path).is_absolute():
        raise GateInputError("evidence path must be relative to the evidence root")
    root = root.resolve()
    try:
        path = (root / raw_path).resolve()
        path.relative_to(root)
    except (ValueError, RuntimeError) as exc:
        raise GateInputError(f"evidence path escapes evidence root: {raw_path}") from exc
    if not path.is_file():
        raise GateInputError(f"evidence file does not exist: {raw_path}")
    return path


def candidate_files(root: Path, scope: str) -> tuple[Path, list[Path]]:
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise GateInputError(f"candidate root is not a directory: {resolved}")

    if scope not in CANDIDATE_HASH_SCOPES:
        raise GateInputError(f"unsupported candidate hash scope: {scope}")

    files: list[Path] = []
    if scope == "full-directory":
        for path in resolved.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(resolved)
            if any(part in IGNORED_PARTS for part in relative.parts):
                continue
            files.append(path)
        return resolved, files

    try:
        repo_result = subprocess.run(
            ["git", "-C", str(resolved), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise GateInputError(f"cannot inspect git-tracked scope: {exc}") from exc
    if repo_result.returncode != 0:
        raise GateInputError("git-tracked scope requires a candidate inside a Git worktree")

    repository = Path(repo_result.stdout.strip()).resolve()
    try:
        prefix = resolved.relative_to(repository)
    except ValueError as exc:
        raise GateInputError("candidate root is outside the detected Git worktree") from exc

    list_result = subprocess.run(
        ["git", "-C", str(repository), "ls-files", "-z", "--", prefix.as_posix()],
        capture_output=True,
        check=False,
    )
    if list_result.returncode != 0:
        raise GateInputError("failed to enumerate git-tracked candidate files")
    for raw_path in list_result.stdout.split(b"\0"):
        if not raw_path:
            continue
        path = repository / raw_path.decode("utf-8", errors="surrogateescape")
        try:
            path.relative_to(resolved)
        except ValueError as exc:
            raise GateInputError(f"tracked path escapes candidate root: {path}") from exc
        if not path.is_file():
            continue
        files.append(path)
    if not files:
        raise GateInputError("git-tracked candidate scope contains no files")
    return resolved, files


def candidate_snapshot(root: Path, scope: str = "full-directory") -> dict[str, Any]:
    resolved, files = candidate_files(root, scope)
    digest = hashlib.sha256()

    for path in sorted(files, key=lambda item: item.relative_to(resolved).as_posix()):
        relative = path.relative_to(resolved).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return {
        "candidate_sha256": digest.hexdigest(),
        "hash_scope": scope,
        "file_count": len(files),
    }


def _navigate(container: Any, path: list[Any]) -> tuple[Any, Any]:
    if not path:
        raise GateInputError("mutation path cannot be empty")
    current = container
    for part in path[:-1]:
        try:
            current = current[part]
        except (KeyError, IndexError, TypeError) as exc:
            raise GateInputError(f"invalid mutation path: {path}") from exc
    return current, path[-1]


def apply_mutation(package: dict[str, Any], mutation: dict[str, Any]) -> None:
    operation = mutation.get("op")
    path = mutation.get("path")
    if not isinstance(path, list):
        raise GateInputError("mutation path must be a JSON array")

    parent, key = _navigate(package, path)
    if operation == "set":
        try:
            parent[key] = mutation.get("value")
        except (KeyError, IndexError, TypeError) as exc:
            raise GateInputError(f"invalid set mutation: {path}") from exc
        return

    if operation == "remove":
        try:
            if isinstance(parent, list):
                parent.pop(key)
            else:
                parent.pop(key)
        except (KeyError, IndexError, TypeError) as exc:
            raise GateInputError(f"invalid remove mutation: {path}") from exc
        return

    if operation == "remove_by_id":
        try:
            collection = parent[key]
        except (KeyError, IndexError, TypeError) as exc:
            raise GateInputError(f"invalid remove_by_id mutation: {path}") from exc
        target_id = mutation.get("id")
        if not isinstance(collection, list):
            raise GateInputError("remove_by_id target must be a list")
        filtered = [
            item
            for item in collection
            if not isinstance(item, dict) or item.get("id") != target_id
        ]
        if len(filtered) == len(collection):
            raise GateInputError(f"remove_by_id target not found: {target_id}")
        parent[key] = filtered
        return

    raise GateInputError(f"unsupported mutation operation: {operation}")


def load_package(
    path: Path,
    seen: set[Path] | None = None,
    fixture_root: Path | None = None,
) -> dict[str, Any]:
    package, _ = _load_package_with_origin(path, set() if seen is None else seen, fixture_root)
    return package


def _load_package_with_origin(
    path: Path, visited: set[Path], fixture_root: Path | None,
    *, precise: bool = False,
) -> tuple[dict[str, Any], Path]:
    origin = path.parent.expanduser().resolve()
    resolved = path.expanduser().resolve()
    if resolved in visited:
        raise GateInputError(f"fixture cycle detected at {resolved}")
    visited.add(resolved)

    try:
        text = resolved.read_text(encoding="utf-8")
        raw = read_precise_json(text) if precise else json.loads(text)
        if not precise and isinstance(raw, dict) and raw.get("schema_version") == CURRENT_SCHEMA:
            raw = read_precise_json(text)
    except FileNotFoundError as exc:
        raise GateInputError(f"input file not found: {resolved}") from exc
    except json.JSONDecodeError as exc:
        raise GateInputError(f"invalid JSON at line {exc.lineno}: {exc.msg}") from exc

    if not isinstance(raw, dict):
        raise GateInputError("top-level JSON value must be an object")
    if "fixture_base" not in raw:
        return raw, origin

    base_value = raw.get("fixture_base")
    mutations = raw.get("mutations", [])
    if not isinstance(base_value, str) or not isinstance(mutations, list):
        raise GateInputError("fixture_base must be a string and mutations must be a list")
    base_path = resolved.parent / base_value
    if not base_path.exists() and fixture_root is not None:
        origin = fixture_root.expanduser().resolve()
        base_path = origin / base_value
    base, _ = _load_package_with_origin(base_path, visited, fixture_root, precise=precise)
    package = copy.deepcopy(base)
    for mutation in mutations:
        if not isinstance(mutation, dict):
            raise GateInputError("each mutation must be an object")
        apply_mutation(package, mutation)
    if isinstance(raw.get("fixture_metadata"), dict):
        package["_fixture_metadata"] = raw["fixture_metadata"]
    return package, origin


def add_error(
    errors: list[dict[str, str]],
    constraint_id: str,
    code: str,
    message: str,
) -> None:
    errors.append(
        {
            "constraint_id": constraint_id,
            "code": code,
            "message": message,
        }
    )


def usage_scope(
    verdict: dict[str, Any], errors: list[dict[str, str]]
) -> dict[str, list[str]]:
    raw = verdict.get("usage_scope")
    if not isinstance(raw, dict):
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-024", "verdict.usage_scope is required")
        return {"available": [], "excluded": [], "conditions": []}

    scope: dict[str, list[str]] = {}
    for key in ("available", "excluded", "conditions"):
        values = raw.get(key)
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            add_error(
                errors, CONSTRAINT_CLOSURE, "CLOSE-024",
                f"verdict.usage_scope.{key} must be an array of non-empty strings",
            )
            scope[key] = []
            continue
        scope[key] = [value.strip() for value in values]
        if len(set(scope[key])) != len(scope[key]):
            add_error(
                errors, CONSTRAINT_CLOSURE, "CLOSE-024",
                f"verdict.usage_scope.{key} must not contain duplicates",
            )
    if set(scope["available"]) & set(scope["excluded"]):
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-024", "available and excluded uses overlap")
    if verdict.get("recommendation") in ("enter-workflow", "adopt-with-notes") and not scope["available"]:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-024", "adoption requires available uses")
    if verdict.get("recommendation") == "adopt-with-notes" and not scope["conditions"]:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-024", "limited adoption requires conditions")
    if verdict.get("recommendation") == "blocked" and scope["available"]:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-024", "a blocked recommendation cannot list available uses")
    return scope


def blocked_uses(
    issues: list[tuple[str, Any]], known_uses: set[str], errors: list[dict[str, str]]
) -> set[str]:
    blocked: set[str] = set()
    for label, issue in issues:
        impact = issue.get("use_impact") if isinstance(issue, dict) else None
        if not isinstance(impact, dict):
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-025", f"{label}.use_impact is required")
            continue
        affected = impact.get("affected_uses")
        level = impact.get("level")
        reason = impact.get("reason")
        if (
            level not in ("blocking", "non-blocking")
            or not isinstance(reason, str)
            or not reason.strip()
            or not isinstance(affected, list)
            or not affected
            or not all(isinstance(use, str) and use.strip() in known_uses for use in affected)
        ):
            add_error(
                errors, CONSTRAINT_CLOSURE, "CLOSE-025",
                f"{label}.use_impact needs a valid level, reason, and uses named in usage_scope",
            )
            continue
        if level == "blocking":
            blocked.update(use.strip() for use in affected)
    return blocked


def nonempty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_release_regression(
    regression: dict[str, Any], candidate_sha: Any, errors: list[dict[str, str]], *, exact_receipts: bool = False
) -> dict[str, dict[str, str]]:
    receipts = regression.get("receipts", [])
    passed: dict[str, str] = {}
    if not isinstance(receipts, list):
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-026", "regression.receipts must be an array")
        receipts = []
    for index, receipt in enumerate(receipts):
        check = receipt.get("check") if isinstance(receipt, dict) else None
        if (
            check not in REGRESSION_CHECKS
            or (exact_receipts and check in passed)
            or receipt.get("status") != "pass"
            or regression.get(check) != "pass"
            or not nonempty_text(receipt.get("reference"))
            or not is_sha256(receipt.get("candidate_sha256"))
            or not is_sha256(candidate_sha)
            or receipt["candidate_sha256"].lower() != candidate_sha.lower()
        ):
            add_error(
                errors, CONSTRAINT_CLOSURE, "CLOSE-026",
                f"regression.receipts[{index}] must reference a passing check on this candidate",
            )
            continue
        passed[check] = receipt["reference"]

    reasons = regression.get("not_applicable_reasons", {})
    if not isinstance(reasons, dict):
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-026", "regression.not_applicable_reasons must be an object")
        reasons = {}
    expected_review: dict[str, dict[str, str]] = {}
    for check in REGRESSION_CHECKS:
        status = regression.get(check)
        if status == "pass" and check in passed:
            expected_review[check] = {"path": passed[check]}
        elif status == "not-applicable" and nonempty_text(reasons.get(check)):
            expected_review[check] = {"not_applicable_reason": reasons[check]}
        else:
            add_error(
                errors, CONSTRAINT_CLOSURE, "CLOSE-026",
                f"release approval requires {check} to pass with a candidate-bound receipt or have a reason for not-applicable",
            )
    return expected_review


def validate_unscored_assessment(
    assessment: dict[str, Any], status: str, label: str, errors: list[dict[str, str]]
) -> None:
    reason = assessment.get("not_applicable_reason")
    pending = assessment.get("pending_evidence")
    if status == "not-applicable":
        if not nonempty_text(reason) or pending is not None:
            add_error(
                errors, CONSTRAINT_COVERAGE, "COV-022",
                f"{label} marked not-applicable needs a reason and cannot list pending evidence",
            )
    elif not nonempty_text(pending) or reason is not None:
        add_error(
            errors, CONSTRAINT_COVERAGE, "COV-022",
            f"{label} marked not-verified needs pending evidence instead of a not-applicable reason",
        )


def validate_scored_assessment(
    assessment: dict[str, Any], label: str, errors: list[dict[str, str]]
) -> None:
    if any(assessment.get(field) is not None for field in ("not_applicable_reason", "pending_evidence")):
        add_error(
            errors, CONSTRAINT_COVERAGE, "COV-022",
            f"{label} has a result and cannot also list an inapplicability reason or pending evidence",
        )


def incomplete_delivery_stage(
    stage: Any, label: str, errors: list[dict[str, str]]
) -> bool:
    if (
        not isinstance(stage, dict)
        or stage.get("status") not in DELIVERY_STAGE_STATUSES
        or not all(nonempty_text(stage.get(field)) for field in ("expected", "observed", "evidence"))
    ):
        add_error(
            errors, CONSTRAINT_COVERAGE, "COV-024",
            f"{label} needs an expected deliverable, observed stage, evidence, and a valid status",
        )
        return False
    incomplete = stage["status"] != "met"
    follow_up = stage.get("follow_up")
    if (incomplete or follow_up is not None) and (
        not isinstance(follow_up, dict)
        or not all(nonempty_text(follow_up.get(field)) for field in ("owner", "action"))
    ):
        add_error(
            errors, CONSTRAINT_COVERAGE, "COV-025",
            f"{label}.follow_up needs an owner and an action for the remaining work",
        )
    return incomplete


def validate_plan(plan: Any, errors: list[dict[str, str]], *, sealed: bool = False) -> str | None:
    def report(code: str, message: str) -> None:
        add_error(errors, CONSTRAINT_COVERAGE, code, message)

    initial_errors = len(errors)
    if not isinstance(plan, dict):
        report("PLAN-001", "evaluation_plan must be an object")
        return None
    if sealed and plan.get("schema_version") != CURRENT_SCHEMA:
        report("PLAN-005", f"evaluation_plan.schema_version must be {CURRENT_SCHEMA}")
    if not all(nonempty_text(plan.get(key)) for key in ("purpose", "purpose_source")):
        report("PLAN-001", "evaluation_plan needs a purpose and its source in the candidate")
    uses = plan.get("uses")
    if not isinstance(uses, dict) or not uses:
        report("PLAN-002", "evaluation_plan.uses must be a non-empty object")
        uses = {}
    for use, spec in uses.items():
        if (
            not nonempty_text(use) or use.strip() != use
            or not isinstance(spec, dict)
            or not all(nonempty_text(spec.get(key)) for key in ("deliverable", "acceptance"))
        ):
            report("PLAN-002", f"planned use {use!r} needs a deliverable and an acceptance criterion")
    planned_cases = plan.get("cases")
    if not isinstance(planned_cases, dict) or not planned_cases:
        report("PLAN-003", "evaluation_plan.cases must be a non-empty object")
        planned_cases = {}
    for case_id, spec in planned_cases.items():
        if (
            not nonempty_text(case_id) or case_id.strip() != case_id
            or not isinstance(spec, dict) or not nonempty_text(spec.get("expected_stage"))
            or not nonempty_text(spec.get("use")) or spec["use"] not in uses
            or not is_sha256(spec.get("input_sha256"))
        ):
            report("PLAN-003", f"planned case {case_id!r} needs a planned use, expected stage, and input SHA-256")
            continue
        if not sealed:
            continue
        outputs, checks = spec.get("outputs"), spec.get("checks")
        if not isinstance(outputs, list) or not all(planned_path(path) for path in outputs) or len(set(outputs)) != len(outputs):
            report("PLAN-005", f"planned case {case_id!r} needs unique relative output paths")
            continue
        if not isinstance(checks, dict) or not all(
            nonempty_text(check_id) and check_id == check_id.strip() and valid_check(check)
            for check_id, check in checks.items()
        ) or {check["path"] for check in checks.values()} != set(outputs):
            report("PLAN-005", f"planned case {case_id!r} needs named checks covering exactly its outputs")
            continue
        reference_hashes = spec.get("reference_sha256", {})
        comparison_files = {check["same_as"] for check in checks.values() if check["kind"] == "same_bytes"}
        if not isinstance(reference_hashes, dict) or any(
            path not in comparison_files or not is_sha256(digest)
            for path, digest in reference_hashes.items()
        ):
            report("PLAN-005", f"planned case {case_id!r} needs SHA-256 values keyed by same_bytes comparison paths")
    return canonical_hash(plan) if len(errors) == initial_errors else None


def planned_path(value: Any) -> bool:
    return (
        nonempty_text(value) and value == value.strip() and "\\" not in value and "\x00" not in value
        and not any(part in ("", ".", "..") for part in value.split("/"))
        and re.match(r"^[A-Za-z]:", value) is None
    )


def string_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(nonempty_text(item) for item in value)


def strict_json_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key, value in pairs:
        if key in fields:
            raise GateInputError("JSON contains a repeated field")
        fields[key] = value
    return fields


def reject_json_constant(value: str) -> None:
    raise GateInputError(f"JSON contains the non-standard constant {value}")


def finite_json_float(source: str) -> float:
    value = float(source)
    try:
        exact = math.isfinite(value) and Decimal(source) == Decimal(str(value))
    except InvalidOperation:
        exact = False
    if not exact:
        raise GateInputError("JSON number exceeds the supported range or precision")
    return value


def read_precise_json(text: str) -> Any:
    return json.loads(
        text, object_pairs_hook=strict_json_fields,
        parse_constant=reject_json_constant, parse_float=finite_json_float,
    )


def valid_check(check: Any) -> bool:
    if not isinstance(check, dict):
        return False
    kind, path = check.get("kind"), check.get("path")
    if not isinstance(kind, str) or kind not in CHECK_FIELDS or not planned_path(path):
        return False
    fields = set(check) - {"kind", "path"}
    if not fields or not fields <= CHECK_FIELDS[kind]:
        return False
    if kind == "text":
        return all(string_list(check[field]) for field in fields)
    if kind == "json":
        expected = check["equals"]
        if not isinstance(expected, dict) or not expected:
            return False
        try:
            json.dumps(expected, allow_nan=False)
        except ValueError:
            return False
        return True
    if kind == "same_bytes":
        return planned_path(check["same_as"]) and check["same_as"] != path
    members = check.get("member_contains_all")
    return (
        ("members_all" not in fields or string_list(check["members_all"]))
        and ("member_contains_all" not in fields or (
            isinstance(members, dict) and bool(members)
            and all(nonempty_text(name) and string_list(needles) for name, needles in members.items())
        ))
    )


def read_check_text(stream: Any) -> str:
    data = stream.read(CHECK_READ_LIMIT + 1)
    if len(data) > CHECK_READ_LIMIT:
        raise GateInputError("text checked by the gate exceeds 16 MiB")
    return data.decode("utf-8")


def zip_member_text(text: str, name: str) -> str:
    if name.lower().endswith((".xml", ".rels")):
        if "<!DOCTYPE" in text:
            raise GateInputError("XML members with a document type declaration are unsupported")
        return " ".join(ET.fromstring(text).itertext())
    return text


def evaluate_check(
    check: dict[str, Any], registered: dict[str, tuple[Path, str]], *, reference_sha256: str | None = None,
) -> None:
    kind, reference = check["kind"], check["path"]
    path, digest = registered[reference]
    if kind == "same_bytes":
        comparison_sha = registered[check["same_as"]][1]
        if reference_sha256 is not None and comparison_sha != reference_sha256.lower():
            raise GateInputError("comparison file SHA-256 differs from the frozen reference or case input")
        if digest != comparison_sha:
            raise GateInputError("bytes differ from the comparison artifact")
        return
    if kind == "zip":
        members = check.get("member_contains_all", {})
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            for name in set(check.get("members_all", [])) | members.keys():
                if names.count(name) != 1 or archive.getinfo(name).is_dir():
                    raise GateInputError(f"ZIP member is missing, duplicated or a directory: {name}")
            for name, needles in members.items():
                if archive.getinfo(name).compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise GateInputError(f"unsupported compression for ZIP member: {name}")
                with archive.open(name) as stream:
                    text = zip_member_text(read_check_text(stream), name)
                if any(needle not in text for needle in needles):
                    raise GateInputError(f"ZIP member text does not match: {name}")
        return
    with path.open("rb") as stream:
        text = read_check_text(stream)
    if kind == "text":
        if (
            any(needle not in text for needle in check.get("contains_all", []))
            or any(needle in text for needle in check.get("contains_none", []))
        ):
            raise GateInputError("text does not meet the planned inclusion or exclusion check")
    else:
        data = read_precise_json(text)
        if not isinstance(data, dict) or any(
            key not in data or canonical_hash(data[key]) != canonical_hash(value)
            for key, value in check["equals"].items()
        ):
            raise GateInputError("JSON fields differ from the planned values")


def read_run_record(manifest: Path, run_id: str) -> dict:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    entries = data.get("runs") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise GateInputError("run manifest must contain a runs array")
    matches = [run for run in entries if isinstance(run, dict) and run.get("id") == run_id]
    if len(matches) != 1:
        raise GateInputError("run manifest must contain exactly one record for run_id")
    return matches[0]


def read_usage_artifact(
    item: dict[str, Any],
    case: dict[str, Any],
    plan_sha: str,
    evidence_root: Path,
    *,
    planned_case: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict]:
    run_id = item["run_id"]
    refs = case.get("run_receipts")
    if not isinstance(refs, list) or run_id not in refs:
        raise GateInputError("run_id is missing from the case's run receipts")
    manifest = resolve_evidence_path(evidence_root, item["manifest"], relative_only=True)
    artifact = resolve_evidence_path(evidence_root, item["artifact"], relative_only=True)
    if artifact == manifest:
        raise GateInputError("the run manifest cannot be used as the delivered artifact")
    run = read_run_record(manifest, run_id)
    binding = {
        "case_id": case["id"],
        "plan_sha256": plan_sha,
        "candidate_sha256": case["candidate_sha256"],
        "input_sha256": case["input_sha256"],
        "output_sha256": case["output_sha256"],
    }
    for key, value in binding.items():
        if run.get(key) != value:
            raise GateInputError(f"run receipt {key} does not match the evaluation")
    if run.get("execution_status") != "executed-pass":
        raise GateInputError("the planned use needs an executed-pass run")
    runner = run.get("runner")
    if not isinstance(runner, dict) or not all(
        nonempty_text(runner.get(key)) for key in ("id", "command")
    ):
        raise GateInputError("run receipt must identify the runner and its invocation")
    if planned_case is not None and "exit_code" not in runner:
        raise GateInputError("run receipt must record the evaluation runner exit_code")
    if "exit_code" in runner and (type(runner["exit_code"]) is not int or runner["exit_code"] != 0):
        raise GateInputError("the evaluation runner exit_code must be 0 when recorded")
    assertions = run.get("assertions")
    if not isinstance(assertions, list) or not assertions or not all(
        isinstance(check, dict)
        and nonempty_text(check.get("id"))
        and check.get("observed") == "pass"
        and nonempty_text(check.get("evidence"))
        for check in assertions
    ):
        raise GateInputError("the run needs passing acceptance assertions with evidence")
    artifacts = run.get("artifacts")
    if not isinstance(artifacts, list):
        raise GateInputError("run receipt must list its input and output artifacts")
    input_hash, output_hash = case["input_sha256"], case["output_sha256"]
    has_input = has_output = False
    verified_paths: set[Path] = set()
    registered: dict[str, tuple[Path, str]] = {}
    for entry in artifacts:
        if not isinstance(entry, dict):
            raise GateInputError("run receipt artifacts must each be an object")
        role, expected_sha = entry.get("role"), entry.get("sha256")
        if role not in ("input", "output", "supporting") or not is_sha256(expected_sha):
            raise GateInputError("receipt artifact must declare a valid role and SHA-256")
        relative = entry.get("path")
        path = resolve_evidence_path(evidence_root, relative, relative_only=True)
        if path in verified_paths:
            raise GateInputError(f"run receipt registers the same artifact twice: {relative}")
        verified_paths.add(path)
        if file_hash(path) != expected_sha:
            raise GateInputError(f"receipt artifact hash does not match file: {relative}")
        registered[relative] = (path, expected_sha)
        if role == "input" and path not in (artifact, manifest) and expected_sha == input_hash:
            has_input = True
        if role == "output" and relative == item["artifact"] and path == artifact and expected_sha == output_hash:
            has_output = True
    if not has_input or not has_output:
        raise GateInputError("the run needs the case-bound input and the selected output with matching hashes")
    result = {**item, "artifact_sha256": output_hash, "artifacts_verified": len(verified_paths)}
    if planned_case is not None:
        planned_outputs, checks = planned_case["outputs"], planned_case["checks"]
        delivered = {entry["path"] for entry in artifacts if entry["role"] == "output"}
        for planned in planned_outputs:
            if planned not in delivered:
                raise ReceiptError("BIND-044", f"planned output is not registered by the run: {planned}")
        if item["artifact"] not in planned_outputs:
            raise ReceiptError("BIND-044", "the selected artifact is not a planned output")
        recorded_ids = {assertion["id"] for assertion in assertions}
        if len(recorded_ids) != len(assertions) or checks.keys() - recorded_ids:
            raise ReceiptError("BIND-046", "the run must record each planned check once as a passing assertion")
        reference_hashes = planned_case.get("reference_sha256", {})
        for check_id, check in checks.items():
            comparison = check.get("same_as")
            reference_sha = reference_hashes.get(comparison)
            if comparison is not None and comparison not in planned_outputs and reference_sha is None:
                reference_sha = input_hash
            try:
                evaluate_check(check, registered, reference_sha256=reference_sha)
            except (GateInputError, OSError, ValueError, KeyError, RuntimeError, EOFError,
                    ET.ParseError, zipfile.BadZipFile, zlib.error) as exc:
                raise ReceiptError("BIND-045", f"planned check {check_id!r} could not be confirmed: {exc}") from exc
        result["assertions_confirmed"] = len(checks)
    return result, run


def receipt_manifest(data: Any) -> list[dict[str, str]] | None:
    """Return the candidate file list recorded by a skill-lint harness evidence receipt."""
    if not isinstance(data, dict) or not isinstance(data.get("candidate"), dict):
        return None
    files = data["candidate"].get("files")
    if files is None:
        return None
    if not isinstance(files, list) or not files:
        raise GateInputError("receipt candidate.files must be a non-empty array")
    manifest: list[dict[str, str]] = []
    for entry in files:
        if (
            not isinstance(entry, dict)
            or set(entry) != MANIFEST_ENTRY_FIELDS
            or not nonempty_text(entry["path"])
            or not is_sha256(entry["sha256"])
        ):
            raise GateInputError("receipt candidate.files entries need exactly a path and a SHA-256")
        manifest.append({"path": entry["path"], "sha256": entry["sha256"].lower()})
    return manifest


def read_receipt_manifest(path: Path) -> list[dict[str, str]] | None:
    """Read a JSON receipt; signed PDF, Markdown or log receipts carry no machine-readable manifest."""
    if path.suffix.lower() != ".json":
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GateInputError(f"JSON receipt cannot be read: {exc}") from exc
    return receipt_manifest(data)


def check_receipt_manifest(
    manifest: list[dict[str, str]],
    candidate_root: Path,
    label: str,
    errors: list[dict[str, str]],
) -> None:
    root = candidate_root.expanduser().resolve()
    for entry in manifest:
        try:
            path = resolve_evidence_path(root, entry["path"], relative_only=True)
            matches = file_hash(path) == entry["sha256"]
        except (GateInputError, OSError) as exc:
            add_error(
                errors, CONSTRAINT_BINDING, "BIND-040",
                f"{label} does not match the current candidate: {entry['path']}: {exc}",
            )
            return
        if not matches:
            add_error(
                errors, CONSTRAINT_BINDING, "BIND-040",
                f"{label} is stale: candidate file {entry['path']} differs from the recorded manifest",
            )
            return


def validate_gate_receipts(
    generic: dict[str, Any],
    evidence_root: Path | None,
    candidate_root: Path | None,
    formal_claim: bool,
    errors: list[dict[str, str]],
) -> dict[str, Any]:
    references = generic.get("evidence_receipts", [])
    if not isinstance(references, list) or not all(nonempty_text(item) for item in references):
        add_error(
            errors, CONSTRAINT_BINDING, "BIND-038",
            "generic_gate.evidence_receipts must be an array of non-empty strings",
        )
        references = []
    result: dict[str, Any] = {
        "declared": len(references), "located": [], "opaque": [], "formal_claim": formal_claim,
    }
    for index, reference in enumerate(references):
        label = f"generic_gate.evidence_receipts[{index}]"
        if RECEIPT_SCHEME.match(reference):
            result["opaque"].append(reference)
            continue
        try:
            if evidence_root is None:
                raise GateInputError("locating receipts needs --evidence-root")
            path = resolve_evidence_path(evidence_root, reference, relative_only=True)
        except GateInputError as exc:
            add_error(errors, CONSTRAINT_BINDING, "BIND-038", f"{label} cannot be located: {exc}")
            continue
        result["located"].append(reference)
        if not formal_claim:
            continue
        try:
            manifest = read_receipt_manifest(path)
        except (GateInputError, OSError) as exc:
            add_error(errors, CONSTRAINT_BINDING, "BIND-040", f"{label} is not a usable receipt: {exc}")
            continue
        if manifest is None:
            continue
        if candidate_root is None:
            add_error(
                errors, CONSTRAINT_BINDING, "BIND-040",
                f"{label} records a candidate manifest, which needs --candidate-root to recheck",
            )
            continue
        check_receipt_manifest(manifest, candidate_root, label, errors)
    if formal_claim and not result["located"]:
        add_error(
            errors, CONSTRAINT_BINDING, "BIND-039",
            "formal markers need at least one receipt file located under the evidence root",
        )
    return result


def verify_reviewed_file(
    entry: Any, references: set[str], evidence_root: Path, hashes: set[str]
) -> dict[str, str]:
    if not isinstance(entry, dict) or set(entry) != MANIFEST_ENTRY_FIELDS:
        raise GateInputError("the reviewed receipt needs a path and SHA-256")
    reference, expected_sha = entry["path"], entry["sha256"]
    if not nonempty_text(reference) or reference not in references:
        raise GateInputError("the reviewed path must match a declared receipt")
    if not is_sha256(expected_sha):
        raise GateInputError("the reviewed receipt needs a SHA-256 value")
    receipt = resolve_evidence_path(evidence_root, reference, relative_only=True)
    actual_sha = file_hash(receipt)
    if actual_sha != expected_sha.lower():
        raise GateInputError("the receipt differs from the file that the reviewer checked")
    if actual_sha in hashes:
        raise GateInputError("the same receipt cannot support more than one verification")
    hashes.add(actual_sha)
    return {"path": reference, "sha256": actual_sha}


def verify_reviewed_regression(
    reviewed: Any,
    expected: dict[str, dict[str, str]],
    evidence_root: Path,
    hashes: set[str],
    errors: list[dict[str, str]],
) -> None:
    if not isinstance(reviewed, dict) or reviewed.keys() != expected.keys():
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-026", "the formal review index must cover both release regressions")
        return
    for check, submitted in expected.items():
        try:
            entry = reviewed[check]
            if "path" in submitted:
                verify_reviewed_file(entry, {submitted["path"]}, evidence_root, hashes)
            elif entry != submitted:
                raise GateInputError("the reviewer must confirm this check's not-applicable reason")
        except (GateInputError, OSError, ValueError, RuntimeError) as exc:
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-026", f"{check}: {exc}")


def verify_formal_review(
    review_path: Path | None,
    markers: set[str],
    candidate_identity: dict[str, Any],
    candidate_root: Path | None,
    evidence_root: Path | None,
    located_receipts: list[str],
    errors: list[dict[str, str]],
    *,
    evaluation_sha: str | None,
    release_regression: dict[str, dict[str, str]] | None,
) -> dict[str, dict[str, str]]:
    try:
        if review_path is None or candidate_root is None or evidence_root is None:
            raise GateInputError("formal markers need --formal-review, --candidate-root and an evidence root")
        index = review_path.expanduser().resolve(strict=True)
        if any(index.is_relative_to(root.resolve()) for root in (candidate_root, evidence_root)):
            raise GateInputError("the formal review index must be outside the candidate and submitted evidence roots")
        if not index.is_file():
            raise GateInputError("the formal review index must be a file")
        review = json.loads(index.read_text(encoding="utf-8"))
        if (
            not isinstance(review, dict)
            or type(review.get("schema_version")) is not int
            or review["schema_version"] != 1
        ):
            raise GateInputError("the formal review index must use schema_version 1")
        if any(review.get(key) != expected for key, expected in candidate_identity.items()):
            raise GateInputError("the formal review index does not match the recomputed candidate and hash scope")
        receipts = review.get("receipts")
        if not isinstance(receipts, dict) or not receipts.keys() <= FORMAL_MARKERS:
            raise GateInputError("the formal review index needs receipts keyed by formal marker")
    except (GateInputError, OSError, ValueError, RuntimeError) as exc:
        add_error(errors, CONSTRAINT_BINDING, "BIND-041", str(exc))
        return {}

    if evaluation_sha is not None and review.get("domain_evaluation_sha256") != evaluation_sha:
        add_error(
            errors, CONSTRAINT_BINDING, "BIND-043",
            "the domain acceptance does not cover this evaluation package",
        )
        return {}
    verified: dict[str, dict[str, str]] = {}
    verified_hashes: set[str] = set()
    references = set(located_receipts)
    for marker in sorted(markers):
        try:
            verified[marker] = verify_reviewed_file(receipts.get(marker), references, evidence_root, verified_hashes)
        except (GateInputError, OSError, ValueError, RuntimeError) as exc:
            add_error(errors, CONSTRAINT_BINDING, "BIND-042", f"{marker}: {exc}")
    if release_regression is not None:
        verify_reviewed_regression(review.get("regression"), release_regression, evidence_root, verified_hashes, errors)
    return verified


def validate_planned_usage(
    plan: Any,
    cases_by_id: dict[str, dict[str, Any]],
    verdict: dict[str, Any],
    scope: dict[str, list[str]],
    evidence_root: Path | None,
    ledger: RunLedger | None,
    plan_receipt_sha: str | None,
    errors: list[dict[str, str]],
    *,
    sealed: bool = False,
) -> dict[str, Any]:
    plan_sha = validate_plan(plan, errors, sealed=sealed)
    result: dict[str, Any] = {"plan_sha256": plan_sha, "verified_uses": {}}
    if plan_sha is None:
        return result
    uses = set(scope["available"]) | set(scope["excluded"])
    if uses != plan["uses"].keys():
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-027", "usage_scope must classify every planned use")
    planned_cases = plan["cases"]
    if planned_cases.keys() != cases_by_id.keys():
        add_error(errors, CONSTRAINT_COVERAGE, "PLAN-004", "case IDs must match the evaluation plan")
    for case_id, spec in planned_cases.items():
        case = cases_by_id.get(case_id)
        if case is None:
            continue
        stage = case.get("delivery_stage")
        if (
            not isinstance(stage, dict) or stage.get("expected") != spec["expected_stage"]
            or case.get("input_sha256") != spec["input_sha256"]
        ):
            add_error(
                errors, CONSTRAINT_COVERAGE, "PLAN-004",
                f"case {case_id!r} input SHA-256 or expected stage differs from the plan",
            )
    if sealed:
        seen_evidence: dict[tuple[Any, Any, Any], str] = {}
        for case_id, spec in planned_cases.items():
            current = cases_by_id.get(case_id) or {}
            key = (current.get("input_sha256"), current.get("output_sha256"), spec.get("use"))
            if all(isinstance(part, str) and part for part in key):
                if key in seen_evidence:
                    add_error(
                        errors, CONSTRAINT_CLOSURE, "CLOSE-032",
                        f"case {case_id!r} repeats the evidence of case {seen_evidence[key]!r}",
                    )
                else:
                    seen_evidence[key] = case_id

    evidence = verdict.get("usage_evidence")
    if not isinstance(evidence, dict) or evidence.keys() != set(scope["available"]):
        add_error(
            errors, CONSTRAINT_CLOSURE, "CLOSE-028",
            "verdict.usage_evidence must cover exactly the available uses",
        )
        return result
    if evidence and evidence_root is None:
        add_error(errors, CONSTRAINT_BINDING, "BIND-036", "available uses require --evidence-root")
        return result
    for use, items in evidence.items():
        if not isinstance(items, list) or not items:
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-028", f"available use {use!r} needs evidence")
            continue
        verified = []
        seen_cases = set()
        for index, item in enumerate(items):
            label = f"verdict.usage_evidence[{use!r}][{index}]"
            if not isinstance(item, dict) or not all(
                nonempty_text(item.get(key))
                for key in ("case_id", "manifest", "run_id", "artifact", "observation")
            ):
                add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-028", f"{label} needs a case, run, artifact, and observation")
                continue
            case_id = item["case_id"]
            case = cases_by_id.get(case_id, {})
            planned = planned_cases.get(case_id, {})
            stage = case.get("delivery_stage")
            if (
                case_id in seen_cases or planned.get("use") != use
                or not isinstance(stage, dict) or stage.get("status") != "met"
                or stage.get("expected") != planned.get("expected_stage")
                or case.get("candidate_binding") != "current-candidate"
                or not all(is_sha256(case.get(key)) for key in ("candidate_sha256", "input_sha256", "output_sha256"))
            ):
                add_error(
                    errors, CONSTRAINT_CLOSURE, "CLOSE-029",
                    f"{label} needs a distinct current-candidate case that met its planned stage for this use",
                )
                continue
            seen_cases.add(case_id)
            try:
                artifact_evidence, run = read_usage_artifact(
                    item, case, plan_sha, evidence_root, planned_case=planned if sealed else None,
                )
            except ReceiptError as exc:
                add_error(errors, CONSTRAINT_BINDING, exc.code, f"{label}: {exc}")
                continue
            except (GateInputError, OSError, ValueError) as exc:
                add_error(errors, CONSTRAINT_BINDING, "BIND-036", f"{label}: {exc}")
                continue
            try:
                if ledger is None or not is_sha256(plan_receipt_sha):
                    raise RunLedgerError("available uses require a reviewer-held ledger and pinned plan receipt")
                if ledger.path.is_relative_to(evidence_root.resolve()):
                    raise RunLedgerError("the reviewer's ledger must be outside the submitted evidence root")
                order = ledger.verify(run, plan_sha, plan_receipt_sha)
            except (RunLedgerError, OSError, ValueError, sqlite3.Error) as exc:
                add_error(errors, CONSTRAINT_BINDING, "BIND-037", f"{label}: {exc}")
                continue
            verified.append({**artifact_evidence, "run_order": order})
        if len(verified) == len(items):
            result["verified_uses"][use] = verified
    return result


def requires_human_review(conditions: list[str]) -> bool:
    for condition in conditions:
        if not REVIEW_REQUIRED.search(condition):
            continue
        if REVIEW_COMPLETED.search(condition):
            continue
        if REVIEW_OPTIONAL.search(condition):
            continue
        if NEGATED_REVIEW.search(condition) and not REVIEW_GATE.search(condition):
            continue
        return True
    return False


def validate_parked_adoption(
    conditions: list[str], marker_set: set[str], errors: list[dict[str, str]]
) -> bool:
    """Let schema 1.4 park hard findings for limited adoption only under the review guardrails."""
    before = len(errors)
    if marker_set != {"NOT_VERIFIED"}:
        add_error(
            errors, CONSTRAINT_CLOSURE, "CLOSE-030",
            "limited adoption with out-of-scope hard findings must keep NOT_VERIFIED formal markers",
        )
    if not requires_human_review(conditions):
        add_error(
            errors, CONSTRAINT_CLOSURE, "CLOSE-031",
            "limited adoption with out-of-scope hard findings needs a usage condition that requires human review",
        )
    return len(errors) == before


def validate(
    package: dict[str, Any],
    candidate_root: Path | None,
    evidence_root: Path | None = None,
    ledger: RunLedger | None = None,
    plan_receipt_sha: str | None = None,
    formal_review: Path | None = None,
    *,
    require_current_schema: bool = False,
) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    schema_version = package.get("schema_version")
    strict_provenance = schema_version in ("1.1", "1.2", "1.3", "1.4", "1.5")
    scoped_usage = schema_version in ("1.2", "1.3", "1.4", "1.5")
    staged_evaluation = schema_version in ("1.3", "1.4", "1.5")
    planned_evaluation = schema_version in ("1.4", "1.5")
    sealed_receipts = schema_version == CURRENT_SCHEMA
    if schema_version not in ("1.0", "1.1", "1.2", "1.3", "1.4", "1.5"):
        add_error(
            errors,
            CONSTRAINT_COVERAGE,
            "COV-000",
            "schema_version must be 1.0, 1.1, 1.2, 1.3, 1.4, or 1.5",
        )
    plan = package.get("evaluation_plan")
    if not sealed_receipts and (
        require_current_schema or (isinstance(plan, dict) and plan.get("schema_version") == CURRENT_SCHEMA)
    ):
        add_error(errors, CONSTRAINT_COVERAGE, "COV-000", f"current evaluations require schema {CURRENT_SCHEMA}")
    mode = package.get("mode")
    if mode not in {"quick", "standard", "release"}:
        add_error(errors, CONSTRAINT_COVERAGE, "COV-001", "mode must be quick, standard, or release")

    candidate = package.get("candidate")
    generic = package.get("generic_gate")
    cases = package.get("cases")
    verdict = package.get("verdict")
    if not isinstance(candidate, dict):
        candidate = {}
        add_error(errors, CONSTRAINT_BINDING, "BIND-001", "candidate must be an object")
    if not isinstance(generic, dict):
        generic = {}
        add_error(errors, CONSTRAINT_BINDING, "BIND-002", "generic_gate must be an object")
    if not isinstance(cases, list):
        cases = []
        add_error(errors, CONSTRAINT_COVERAGE, "COV-002", "cases must be an array")
    if not isinstance(verdict, dict):
        verdict = {}
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-001", "verdict must be an object")

    candidate_sha = candidate.get("sha256")
    generic_sha = generic.get("candidate_sha256")
    candidate_scope = candidate.get("hash_scope", "full-directory")
    generic_scope = generic.get("candidate_hash_scope", candidate_scope)
    if candidate_scope not in CANDIDATE_HASH_SCOPES:
        add_error(errors, CONSTRAINT_BINDING, "BIND-010", "candidate.hash_scope is invalid")
        candidate_scope = "full-directory"
    if generic_scope not in CANDIDATE_HASH_SCOPES:
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-011",
            "generic_gate.candidate_hash_scope is invalid",
        )
    elif generic_scope != candidate_scope:
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-012",
            "candidate and generic gate hash scopes do not match",
        )
    if strict_provenance and "hash_scope" not in candidate:
        add_error(errors, CONSTRAINT_BINDING, "BIND-013", f"schema {schema_version} requires candidate.hash_scope")
    if strict_provenance and "candidate_hash_scope" not in generic:
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-014",
            f"schema {schema_version} requires generic_gate.candidate_hash_scope",
        )
    if not is_sha256(candidate_sha):
        add_error(errors, CONSTRAINT_BINDING, "BIND-003", "candidate.sha256 is not a SHA-256 value")
    if not is_sha256(generic_sha):
        add_error(errors, CONSTRAINT_BINDING, "BIND-004", "generic_gate.candidate_sha256 is not a SHA-256 value")
    if is_sha256(candidate_sha) and is_sha256(generic_sha) and candidate_sha.lower() != generic_sha.lower():
        add_error(errors, CONSTRAINT_BINDING, "BIND-005", "candidate and generic gate hashes do not match")

    recomputed_sha: str | None = None
    recomputed_file_count: int | None = None
    if candidate_root is not None:
        try:
            snapshot = candidate_snapshot(candidate_root, candidate_scope)
            recomputed_sha = snapshot["candidate_sha256"]
            recomputed_file_count = snapshot["file_count"]
        except (GateInputError, OSError) as exc:
            add_error(errors, CONSTRAINT_BINDING, "BIND-006", str(exc))
        if recomputed_sha and is_sha256(candidate_sha) and recomputed_sha.lower() != candidate_sha.lower():
            add_error(errors, CONSTRAINT_BINDING, "BIND-007", "candidate root hash does not match the package")

    case_types: list[str] = []
    case_ids: list[str] = []
    cases_by_id: dict[str, dict[str, Any]] = {}
    input_hashes: list[str] = []
    unbound_case_count = 0
    dimension_coverage_count = 0
    taste_coverage_count = 0
    bound_hash_count = int(is_sha256(candidate_sha)) + int(is_sha256(generic_sha))
    low_dimensions: list[tuple[str, dict[str, Any]]] = []
    pending_assessments: list[tuple[str, dict[str, Any]]] = []
    incomplete_stages: list[tuple[str, dict[str, Any]]] = []
    taste_failed = False
    legal_redline_count = 0

    for index, case in enumerate(cases):
        label = f"cases[{index}]"
        if not isinstance(case, dict):
            add_error(errors, CONSTRAINT_COVERAGE, "COV-003", f"{label} must be an object")
            continue
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            add_error(errors, CONSTRAINT_COVERAGE, "COV-018", f"{label}.id is required")
        else:
            case_ids.append(case_id)
            cases_by_id[case_id] = case
        case_type = case.get("type")
        if isinstance(case_type, str):
            case_types.append(case_type)
        if case_type not in CASE_TYPES:
            add_error(errors, CONSTRAINT_COVERAGE, "COV-004", f"{label}.type is invalid")

        for field in ("input_sha256", "output_sha256"):
            value = case.get(field)
            if not is_sha256(value):
                add_error(errors, CONSTRAINT_BINDING, "BIND-008", f"{label}.{field} is not a SHA-256 value")
            else:
                bound_hash_count += 1
                if field == "input_sha256":
                    input_hashes.append(value.lower())

        case_binding = case.get("candidate_binding", "current-candidate")
        if case_binding not in CASE_BINDINGS:
            add_error(
                errors,
                CONSTRAINT_BINDING,
                "BIND-015",
                f"{label}.candidate_binding is invalid",
            )
        elif case_binding == "current-candidate":
            case_candidate_sha = case.get("candidate_sha256", candidate_sha)
            if not is_sha256(case_candidate_sha):
                add_error(
                    errors,
                    CONSTRAINT_BINDING,
                    "BIND-016",
                    f"{label}.candidate_sha256 is required for current-candidate evidence",
                )
            elif is_sha256(candidate_sha) and case_candidate_sha.lower() != candidate_sha.lower():
                add_error(
                    errors,
                    CONSTRAINT_BINDING,
                    "BIND-017",
                    f"{label}.candidate_sha256 does not match the package candidate",
                )
            else:
                bound_hash_count += 1
        else:
            unbound_case_count += 1
            historical_ref = case.get("historical_candidate_ref")
            if not isinstance(historical_ref, str) or not historical_ref.strip():
                add_error(
                    errors,
                    CONSTRAINT_BINDING,
                    "BIND-018",
                    f"{label}.historical_candidate_ref is required for historical-unbound evidence",
                )
        if strict_provenance and "candidate_binding" not in case:
            add_error(
                errors,
                CONSTRAINT_BINDING,
                "BIND-019",
                f"schema {schema_version} requires {label}.candidate_binding",
            )
        if (
            strict_provenance
            and case_binding == "current-candidate"
            and "candidate_sha256" not in case
        ):
            add_error(
                errors,
                CONSTRAINT_BINDING,
                "BIND-020",
                f"schema {schema_version} requires {label}.candidate_sha256",
            )

        receipts = case.get("run_receipts")
        if mode in {"standard", "release"} and (
            not isinstance(receipts, list)
            or not receipts
            or not all(isinstance(item, str) and item.strip() for item in receipts)
        ):
            add_error(errors, CONSTRAINT_BINDING, "BIND-009", f"{label}.run_receipts must contain a receipt")

        if staged_evaluation:
            stage = case.get("delivery_stage")
            stage_label = f"{label}.delivery_stage"
            if incomplete_delivery_stage(stage, stage_label, errors):
                incomplete_stages.append((stage_label, stage))

        dimensions = case.get("dimensions")
        if not isinstance(dimensions, list):
            dimensions = []
            add_error(errors, CONSTRAINT_COVERAGE, "COV-005", f"{label}.dimensions must be an array")
        dimension_id_list = [
            item["id"] for item in dimensions
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]
        dimension_ids = set(dimension_id_list)
        if len(dimension_ids) != len(dimension_id_list):
            add_error(errors, CONSTRAINT_COVERAGE, "COV-020", f"{label} dimension IDs must be unique")
        dimension_coverage_count += len(dimension_ids & DIMENSION_IDS)
        if mode in {"standard", "release"} and dimension_ids != DIMENSION_IDS:
            add_error(errors, CONSTRAINT_COVERAGE, "COV-006", f"{label} must cover DIM-1 through DIM-6 exactly")
        for dimension_index, item in enumerate(dimensions):
            if not isinstance(item, dict):
                add_error(errors, CONSTRAINT_COVERAGE, "COV-007", f"{label} contains a non-object dimension")
                continue
            item_label = f"{label}.dimensions[{dimension_index}]"
            rating = item.get("rating")
            evidence = item.get("evidence")
            if rating is None and staged_evaluation:
                status = item.get("status")
                if "rating" not in item or status not in UNSCORED_STATUSES:
                    add_error(
                        errors, CONSTRAINT_COVERAGE, "COV-023",
                        f"{item_label} needs a rating or an explicit not-applicable or not-verified status with a null rating",
                    )
                else:
                    validate_unscored_assessment(item, status, item_label, errors)
                    if status == "not-verified":
                        pending_assessments.append((item_label, item))
            elif rating is None:
                if not nonempty_text(item.get("not_applicable_reason")):
                    add_error(errors, CONSTRAINT_COVERAGE, "COV-008", f"{label} N/A dimension needs a reason")
            elif isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
                add_error(errors, CONSTRAINT_COVERAGE, "COV-009", f"{label} dimension rating must be 1-5 or null")
            else:
                if staged_evaluation:
                    if item.get("status", "rated") != "rated":
                        add_error(
                            errors, CONSTRAINT_COVERAGE, "COV-023",
                            f"{item_label} numerical rating requires rated status",
                        )
                    else:
                        validate_scored_assessment(item, item_label, errors)
                if rating <= 2:
                    low_dimensions.append((item_label, item))
            if not isinstance(evidence, str) or not evidence.strip():
                add_error(errors, CONSTRAINT_COVERAGE, "COV-010", f"{label} dimension evidence is required")

        taste = case.get("taste")
        if not isinstance(taste, list):
            taste = []
            add_error(errors, CONSTRAINT_COVERAGE, "COV-011", f"{label}.taste must be an array")
        taste_id_list = [
            item["id"] for item in taste
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]
        taste_ids = set(taste_id_list)
        if len(taste_ids) != len(taste_id_list):
            add_error(errors, CONSTRAINT_COVERAGE, "COV-021", f"{label} taste IDs must be unique")
        taste_coverage_count += len(taste_ids & TASTE_IDS)
        if mode in {"standard", "release"} and taste_ids != TASTE_IDS:
            add_error(errors, CONSTRAINT_COVERAGE, "COV-012", f"{label} must cover TASTE-1 through TASTE-8 exactly")
        for taste_index, item in enumerate(taste):
            if not isinstance(item, dict):
                add_error(errors, CONSTRAINT_COVERAGE, "COV-013", f"{label} contains a non-object taste result")
                continue
            status = item.get("status")
            item_label = f"{label}.taste[{taste_index}]"
            if staged_evaluation and status in UNSCORED_STATUSES:
                validate_unscored_assessment(item, status, item_label, errors)
                if status == "not-verified":
                    pending_assessments.append((item_label, item))
            elif status in ("pass", "fail"):
                if status == "fail":
                    taste_failed = True
                if staged_evaluation:
                    validate_scored_assessment(item, item_label, errors)
            else:
                statuses = ("pass", "fail", *UNSCORED_STATUSES) if staged_evaluation else ("pass", "fail")
                add_error(
                    errors, CONSTRAINT_COVERAGE, "COV-014",
                    f"{item_label} status must be one of {', '.join(statuses)}",
                )
            if not isinstance(item.get("evidence"), str) or not item["evidence"].strip():
                add_error(errors, CONSTRAINT_COVERAGE, "COV-015", f"{label} taste evidence is required")

        redlines = case.get("legal_redlines", [])
        if not isinstance(redlines, list):
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-002", f"{label}.legal_redlines must be an array")
        else:
            legal_redline_count += len(redlines)

    unique_case_types = set(case_types)
    if len(set(case_ids)) != len(case_ids):
        add_error(errors, CONSTRAINT_COVERAGE, "COV-019", "case ids must be unique")
    if (
        strict_provenance
        and mode in {"standard", "release"}
        and len(set(input_hashes)) != len(input_hashes)
    ):
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-021",
            f"schema {schema_version} requires distinct input bundles for the three case types",
        )
    if mode in {"standard", "release"} and unique_case_types != CASE_TYPES:
        add_error(errors, CONSTRAINT_COVERAGE, "COV-016", "standard and release modes require all three case types")
    if mode == "quick" and not cases:
        add_error(errors, CONSTRAINT_COVERAGE, "COV-017", "quick mode requires at least one case")

    for field, allowed in STATUS_BY_FIELD.items():
        if generic.get(field) not in allowed:
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-003", f"generic_gate.{field} has an invalid status")

    generic_findings = generic.get("hard_findings", [])
    raw_findings = generic.get("raw_hard_findings", [])
    adjudications = generic.get("finding_adjudications", [])
    hard_failures = package.get("hard_failures", [])
    if not isinstance(generic_findings, list):
        generic_findings = ["invalid hard_findings value"]
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-004", "generic_gate.hard_findings must be an array")
    if not isinstance(hard_failures, list):
        hard_failures = ["invalid hard_failures value"]
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-005", "hard_failures must be an array")

    def finding_ids(items: list[Any]) -> set[str]:
        result: set[str] = set()
        for item in items:
            if isinstance(item, str) and item.strip():
                result.add(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("id"), str):
                result.add(item["id"].strip())
        return result

    if strict_provenance and "raw_hard_findings" not in generic:
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-022",
            f"schema {schema_version} requires generic_gate.raw_hard_findings",
        )
    if strict_provenance and not isinstance(raw_findings, list):
        raw_findings = []
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-022",
            f"schema {schema_version} requires generic_gate.raw_hard_findings to be an array",
        )
    if strict_provenance and "finding_adjudications" not in generic:
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-023",
            f"schema {schema_version} requires generic_gate.finding_adjudications",
        )
    if strict_provenance and not isinstance(adjudications, list):
        adjudications = []
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-023",
            f"schema {schema_version} requires generic_gate.finding_adjudications to be an array",
        )
    raw_ids = finding_ids(raw_findings) if isinstance(raw_findings, list) else set()
    if strict_provenance:
        for index, finding in enumerate(raw_findings):
            finding_id = finding.get("id") if isinstance(finding, dict) else finding
            if not isinstance(finding_id, str) or not finding_id.strip():
                add_error(
                    errors,
                    CONSTRAINT_BINDING,
                    "BIND-034",
                    f"generic_gate.raw_hard_findings[{index}] must be a non-empty ID or an object with a non-empty id",
                )
    unresolved_ids = finding_ids(generic_findings)
    adjudicated_ids: set[str] = set()
    out_of_scope_finding_count = 0
    if isinstance(adjudications, list):
        for index, adjudication in enumerate(adjudications):
            label = f"generic_gate.finding_adjudications[{index}]"
            if not isinstance(adjudication, dict):
                add_error(errors, CONSTRAINT_BINDING, "BIND-024", f"{label} must be an object")
                continue
            finding_id = adjudication.get("finding_id")
            disposition = adjudication.get("disposition")
            reason = adjudication.get("reason")
            evidence = adjudication.get("evidence")
            if not isinstance(finding_id, str) or not finding_id.strip():
                add_error(errors, CONSTRAINT_BINDING, "BIND-025", f"{label}.finding_id is required")
                continue
            if finding_id in adjudicated_ids:
                add_error(errors, CONSTRAINT_BINDING, "BIND-026", f"duplicate adjudication for {finding_id}")
            adjudicated_ids.add(finding_id)
            if disposition not in FINDING_DISPOSITIONS:
                add_error(errors, CONSTRAINT_BINDING, "BIND-027", f"{label}.disposition is invalid")
            elif disposition == "out-of-scope":
                out_of_scope_finding_count += 1
            if not isinstance(reason, str) or not reason.strip():
                add_error(errors, CONSTRAINT_BINDING, "BIND-028", f"{label}.reason is required")
            if not isinstance(evidence, str) or not evidence.strip():
                add_error(errors, CONSTRAINT_BINDING, "BIND-029", f"{label}.evidence is required")
    if strict_provenance:
        if not isinstance(raw_findings, list):
            raw_findings = []
        missing_disposition = raw_ids - unresolved_ids - adjudicated_ids
        if missing_disposition:
            add_error(
                errors,
                CONSTRAINT_BINDING,
                "BIND-030",
                "raw hard findings lack an unresolved status or adjudication: "
                + ", ".join(sorted(missing_disposition)),
            )
        if (unresolved_ids | adjudicated_ids) - raw_ids:
            add_error(
                errors,
                CONSTRAINT_BINDING,
                "BIND-031",
                "hard findings or adjudications are not present in raw_hard_findings",
            )
        if unresolved_ids & adjudicated_ids:
            add_error(
                errors,
                CONSTRAINT_BINDING,
                "BIND-032",
                "a raw finding cannot be both unresolved and adjudicated",
            )
    blocker_present = bool(generic_findings or hard_failures or legal_redline_count)

    repair_units = package.get("repair_units", [])
    if not isinstance(repair_units, list):
        repair_units = []
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-006", "repair_units must be an array")

    regression = package.get("regression", {})
    if not isinstance(regression, dict):
        regression = {}
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-007", "regression must be an object")
    valid_regression = ("pass", "fail", "not-run", "not-applicable")
    regression_results = [regression.get(check) for check in REGRESSION_CHECKS]
    if any(item not in valid_regression for item in regression_results):
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-008", "regression results use an invalid status")
    regression_open = "fail" in regression_results

    recommendation = verdict.get("recommendation")
    if recommendation not in RECOMMENDATIONS:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-009", "verdict.recommendation is invalid")
    if blocker_present and recommendation != "blocked":
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-010", "a blocker requires the blocked recommendation")
    release_regression = None
    if mode == "release" and recommendation == "enter-workflow":
        release_regression = validate_release_regression(
            regression, candidate_sha, errors, exact_receipts=planned_evaluation,
        )
    weak_output = bool(low_dimensions or taste_failed)
    open_failure = bool(weak_output or repair_units or regression_open)
    scope = None
    scope_conflict = False
    if scoped_usage:
        scope = usage_scope(verdict, errors)
        available = set(scope["available"])
        issues = low_dimensions + pending_assessments + incomplete_stages + [
            (f"repair_units[{index}]", issue) for index, issue in enumerate(repair_units)
        ]
        affected = blocked_uses(issues, available | set(scope["excluded"]), errors)
        scope_conflict = bool(available & affected)
        if recommendation == "adopt-with-notes":
            open_failure = taste_failed or regression_open or scope_conflict
    if scope_conflict or (open_failure and recommendation in WORKFLOW_RECOMMENDATIONS):
        message = (
            "open failures conflict with the recommended use"
            if scoped_usage else "open failures cannot enter the workflow"
        )
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-011", message)
    if mode == "quick" and recommendation == "enter-workflow":
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-012", "quick mode cannot recommend enter-workflow")
    if mode == "release" and unbound_case_count:
        add_error(
            errors,
            CONSTRAINT_BINDING,
            "BIND-033",
            "release mode cannot use historical-unbound case evidence",
        )
    if unbound_case_count and recommendation in WORKFLOW_RECOMMENDATIONS:
        add_error(
            errors,
            CONSTRAINT_CLOSURE,
            "CLOSE-021",
            "historical-unbound case evidence cannot support enter-workflow",
        )
    parked_guardrails_met = False
    if out_of_scope_finding_count and recommendation in WORKFLOW_RECOMMENDATIONS:
        if recommendation == "adopt-with-notes" and planned_evaluation and scope is not None:
            raw_markers = verdict.get("formal_markers")
            claimed = (
                set(raw_markers)
                if isinstance(raw_markers, list) and all(isinstance(item, str) for item in raw_markers)
                else set()
            )
            parked_guardrails_met = validate_parked_adoption(scope["conditions"], claimed, errors)
        else:
            add_error(
                errors,
                CONSTRAINT_CLOSURE,
                "CLOSE-023",
                "out-of-scope hard findings cannot support enter-workflow"
                if recommendation == "enter-workflow"
                else "out-of-scope hard findings cannot support limited adoption before schema 1.4",
            )

    markers = verdict.get("formal_markers")
    if not isinstance(markers, list) or not markers:
        markers = []
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-013", "verdict.formal_markers must be a non-empty array")
    marker_set = set(markers) if all(isinstance(item, str) for item in markers) else set()
    if len(marker_set) != len(markers) or not marker_set <= EVIDENCE_MARKERS:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-014", "formal markers are duplicated or invalid")
    if "NOT_VERIFIED" in marker_set and len(marker_set) > 1:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-015", "NOT_VERIFIED cannot be combined with formal markers")
    if mode == "quick" and marker_set != {"NOT_VERIFIED"}:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-016", "quick mode must remain NOT_VERIFIED")
    if recommendation == "enter-workflow" and "DOMAIN_VERIFIED" not in marker_set:
        add_error(
            errors,
            CONSTRAINT_CLOSURE,
            "CLOSE-017",
            "enter-workflow requires candidate-bound DOMAIN_VERIFIED evidence",
        )
    if unbound_case_count and "DOMAIN_VERIFIED" in marker_set:
        add_error(
            errors,
            CONSTRAINT_CLOSURE,
            "CLOSE-022",
            "historical-unbound case evidence cannot support DOMAIN_VERIFIED",
        )
    if mode == "release" and recommendation == "enter-workflow" and marker_set != FORMAL_MARKERS:
        add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-020", "release approval requires all three formal markers")

    status_marker_pairs = {
        "harness_status": "HARNESS_REVIEW_VERIFIED",
        "instruction_stability_status": "INSTRUCTION_STABILITY_VERIFIED",
        "domain_status": "DOMAIN_VERIFIED",
    }
    for field, marker in status_marker_pairs.items():
        if generic.get(field) == marker and marker not in marker_set:
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-018", f"{field} and formal_markers disagree")
        if marker in marker_set and generic.get(field) != marker:
            add_error(errors, CONSTRAINT_CLOSURE, "CLOSE-019", f"{marker} lacks a matching generic gate status")

    gate_receipts = None
    if planned_evaluation:
        formal_claims = marker_set & FORMAL_MARKERS
        gate_receipts = validate_gate_receipts(
            generic, evidence_root, candidate_root, bool(formal_claims), errors,
        )
        if formal_claims:
            gate_receipts["reviewed"] = (
                verify_formal_review(
                    formal_review, formal_claims,
                    {"candidate_sha256": recomputed_sha, "candidate_hash_scope": candidate_scope},
                    candidate_root, evidence_root, gate_receipts["located"], errors,
                    evaluation_sha=canonical_hash(package) if "DOMAIN_VERIFIED" in formal_claims else None,
                    release_regression=release_regression,
                )
                if not errors else {}
            )

    usage_evidence = None
    if planned_evaluation and scope is not None:
        usage_evidence = validate_planned_usage(
            plan, cases_by_id, verdict, scope, evidence_root,
            ledger, plan_receipt_sha, errors, sealed=sealed_receipts,
        )
        if errors:
            usage_evidence["verified_uses"] = {}
    if errors and gate_receipts is not None and "reviewed" in gate_receipts:
        gate_receipts["reviewed"] = {}

    closure_errors = [
        item for item in errors if item["constraint_id"] == CONSTRAINT_CLOSURE
    ]
    measurements = {
        "case_type_count": len(unique_case_types),
        "dimension_coverage_count": dimension_coverage_count,
        "taste_coverage_count": taste_coverage_count,
        "bound_hash_count": bound_hash_count,
        "unbound_case_count": unbound_case_count,
        "candidate_file_count": recomputed_file_count,
        "raw_hard_finding_count": len(raw_ids),
        "adjudicated_finding_count": len(adjudicated_ids),
        "out_of_scope_finding_count": out_of_scope_finding_count,
        "blocker_count": len(generic_findings) + len(hard_failures) + legal_redline_count,
    }
    observables = {
        CONSTRAINT_COVERAGE: {
            "required_case_types": sorted(CASE_TYPES),
            "observed_case_types": sorted(unique_case_types),
        },
        CONSTRAINT_BINDING: {
            "candidate_sha256": candidate_sha,
            "generic_candidate_sha256": generic_sha,
            "recomputed_candidate_sha256": recomputed_sha,
            "candidate_hash_scope": candidate_scope,
            "generic_candidate_hash_scope": generic_scope,
            "unbound_case_count": unbound_case_count,
            "gate_receipts": gate_receipts,
        },
        CONSTRAINT_CLOSURE: {
            "recommendation": recommendation,
            "blocker_present": blocker_present,
            "weak_output_present": weak_output,
            "regression_open": regression_open,
            "closure_consistent": not closure_errors,
            "parked_adoption_guardrails_met": parked_guardrails_met,
        },
    }
    if staged_evaluation:
        observables[CONSTRAINT_CLOSURE]["pending_assessment_count"] = len(pending_assessments)
        observables[CONSTRAINT_CLOSURE]["incomplete_stage_count"] = len(incomplete_stages)
    observables[CONSTRAINT_CLOSURE]["usage_evidence"] = usage_evidence
    if scope is not None:
        observables[CONSTRAINT_CLOSURE]["usage_scope"] = scope
        observables[CONSTRAINT_CLOSURE]["usage_scope_conflict"] = scope_conflict
        observables[CONSTRAINT_CLOSURE]["formal_markers"] = sorted(marker_set)
    return {
        "errors": errors,
        "measurements": measurements,
        "observables": observables,
    }


def command_hash(args: argparse.Namespace) -> None:
    try:
        snapshot = candidate_snapshot(Path(args.candidate_root), args.scope)
    except (GateInputError, OSError) as exc:
        emit({"status": "error", "message": str(exc)}, 2)
    emit(
        {
            "status": "pass",
            "candidate_root": str(Path(args.candidate_root).expanduser().resolve()),
            **snapshot,
        },
        0,
    )


def command_check_plan(args: argparse.Namespace) -> None:
    try:
        text = Path(args.input).expanduser().read_text(encoding="utf-8")
        plan = json.loads(text)
        sealed = isinstance(plan, dict) and "schema_version" in plan
        if sealed:
            plan = read_precise_json(text)
    except (GateInputError, OSError, ValueError) as exc:
        emit({"status": "error", "message": str(exc)}, 2)
    errors: list[dict[str, str]] = []
    plan_sha = validate_plan(plan, errors, sealed=sealed)
    if errors:
        emit({"status": "fail", "errors": errors}, 3)
    result = {"status": "pass", "plan_sha256": plan_sha}
    if args.run_ledger:
        try:
            receipt = RunLedger(Path(args.run_ledger)).freeze(
                plan_sha, {case_id: case["input_sha256"] for case_id, case in plan["cases"].items()},
            )
        except (OSError, ValueError, sqlite3.Error) as exc:
            emit({"status": "error", "message": str(exc)}, 2)
        result.update(plan_receipt=receipt, plan_receipt_sha256=canonical_hash(receipt))
    emit(result, 0)


def command_record_run(args: argparse.Namespace) -> None:
    try:
        ledger = RunLedger(Path(args.run_ledger))
        if not nonempty_text(args.run_id):
            raise GateInputError("run_id is required")
        if args.command == "start-run":
            snapshot = candidate_snapshot(Path(args.candidate_root), args.scope)
            receipt = ledger.start(
                args.run_id, args.case_id, snapshot["candidate_sha256"],
                file_hash(Path(args.input).expanduser()),
            )
        else:
            run = read_run_record(Path(args.manifest).expanduser(), args.run_id)
            receipt = ledger.finish(args.run_id, run)
    except (GateInputError, RunLedgerError, OSError, ValueError, sqlite3.Error) as exc:
        emit({"status": "error", "message": str(exc)}, 2)
    emit({"status": "pass", "receipt": receipt, "receipt_sha256": canonical_hash(receipt)}, 0)


def command_check(args: argparse.Namespace) -> None:
    input_path = Path(args.input)
    fixture_root = Path(args.fixture_root) if args.fixture_root else None
    try:
        package, origin = _load_package_with_origin(
            input_path, set(), fixture_root, precise=args.require_current_schema,
        )
        result = validate(
            package,
            Path(args.candidate_root) if args.candidate_root else None,
            Path(args.evidence_root).expanduser().resolve() if args.evidence_root else origin,
            RunLedger(Path(args.run_ledger)) if args.run_ledger else None,
            args.plan_receipt_sha256,
            Path(args.formal_review) if args.formal_review else None,
            require_current_schema=args.require_current_schema,
        )
    except (GateInputError, OSError) as exc:
        emit({"status": "error", "message": str(exc)}, 2)

    failed_ids = sorted({item["constraint_id"] for item in result["errors"]})
    passed_ids = [item for item in CONSTRAINT_IDS if item not in failed_ids]
    if args.stability_protocol:
        measurements = {
            CONSTRAINT_COVERAGE: {
                "dimension-coverage-count": result["measurements"][
                    "dimension_coverage_count"
                ],
                "coverage-violation-count": sum(
                    issue["constraint_id"] == CONSTRAINT_COVERAGE for issue in result["errors"]
                ),
            },
            CONSTRAINT_BINDING: {
                "candidate-hash-match": (
                    result["observables"][CONSTRAINT_BINDING]["candidate_sha256"]
                    == result["observables"][CONSTRAINT_BINDING][
                        "generic_candidate_sha256"
                    ]
                ),
                "binding-violation-count": sum(
                    issue["constraint_id"] == CONSTRAINT_BINDING for issue in result["errors"]
                ),
            },
            CONSTRAINT_CLOSURE: {
                "closure-consistent": result["observables"][CONSTRAINT_CLOSURE][
                    "closure_consistent"
                ]
            },
        }
        artifact_sha = {"evaluation-package": file_hash(input_path.expanduser().resolve())}
        if failed_ids:
            emit(
                {
                    "failed_constraint_ids": failed_ids,
                    "artifact_sha256": artifact_sha,
                    "measurements": {
                        constraint_id: measurements[constraint_id]
                        for constraint_id in failed_ids
                    },
                },
                3,
            )
        emit(
            {
                "passed_constraint_ids": CONSTRAINT_IDS,
                "artifact_sha256": artifact_sha,
                "measurements": measurements,
                "observables": {
                    "case-types": result["observables"][CONSTRAINT_COVERAGE][
                        "observed_case_types"
                    ],
                    "candidate-binding": result["observables"][CONSTRAINT_BINDING],
                    "closure-state": result["observables"][CONSTRAINT_CLOSURE],
                },
            },
            0,
        )

    artifact_sha = canonical_hash(package)
    payload = {
        "status": "fail" if failed_ids else "pass",
        "artifact_sha256": artifact_sha,
        "passed_constraint_ids": passed_ids,
        "failed_constraint_ids": failed_ids,
        "measurements": result["measurements"],
        "observables": result["observables"],
        "errors": result["errors"],
    }
    emit(payload, 3 if failed_ids else 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Hash a candidate Skill or validate a legal evaluation package."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    hash_parser = subparsers.add_parser("hash", help="hash a candidate Skill directory")
    hash_parser.add_argument("--candidate-root", required=True)
    hash_parser.add_argument(
        "--scope",
        choices=sorted(CANDIDATE_HASH_SCOPES),
        default="full-directory",
        help="hash every non-cache file or only Git-tracked publishable files",
    )
    hash_parser.set_defaults(handler=command_hash)

    plan_parser = subparsers.add_parser("check-plan", help="check the plan before executing cases")
    plan_parser.add_argument("--input", required=True)
    plan_parser.add_argument("--run-ledger", help="create the reviewer's ledger at plan freeze")
    plan_parser.set_defaults(handler=command_check_plan)

    start_parser = subparsers.add_parser("start-run", help="record the start before executing a case")
    start_parser.add_argument("--case-id", required=True)
    start_parser.add_argument("--input", required=True)
    start_parser.add_argument("--candidate-root", required=True)
    start_parser.add_argument("--scope", choices=sorted(CANDIDATE_HASH_SCOPES), default="full-directory")
    finish_parser = subparsers.add_parser("finish-run", help="seal the run receipt after execution")
    finish_parser.add_argument("--manifest", required=True)
    for run_parser in (start_parser, finish_parser):
        run_parser.add_argument("--run-ledger", required=True)
        run_parser.add_argument("--run-id", required=True)
        run_parser.set_defaults(handler=command_record_run)

    check_parser = subparsers.add_parser("check", help="validate an evaluation package")
    check_parser.add_argument("--input", required=True)
    check_parser.add_argument("--candidate-root")
    check_parser.add_argument("--run-ledger", help="read the reviewer-held run ledger")
    check_parser.add_argument("--plan-receipt-sha256", help="plan receipt hash pinned by the reviewer before execution")
    check_parser.add_argument("--formal-review", help="reviewer-held index for the claimed formal markers")
    check_parser.add_argument("--require-current-schema", action="store_true", help="reject legacy packages in a new review")
    check_parser.add_argument("--evidence-root", help="root of case artifacts and run manifests (default: input file directory)")
    check_parser.add_argument(
        "--fixture-root",
        help="暂存 fixture 的备用基准及证据目录；显式 --evidence-root 优先",
    )
    check_parser.add_argument(
        "--stability-protocol",
        action="store_true",
        help="emit the strict skill-lint instruction-stability checker protocol",
    )
    check_parser.set_defaults(handler=command_check)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
