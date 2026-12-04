"""Gemini generation grammar and exact projection onto the stricter quantum domain model."""

import json
import logging
from typing import Any

from langchain_core.messages import AIMessage
from pydantic import ValidationError

from .contracts import AXES, TIERS, Claim, Pair, QuantumDraft, RiskLink, TierDraft
from .errors import SchemaError

_FIELDS = (
    set(TIERS)
    | set(AXES)
    | set(TierDraft.model_fields)
    | set(Pair.model_fields)
    | set(Claim.model_fields)
    | set(RiskLink.model_fields)
)
_ERROR_TYPES = {
    "missing",
    "extra_forbidden",
    "value_error",
    "literal_error",
    "list_type",
    "string_type",
    "model_type",
    "too_short",
    "too_long",
    "string_too_long",
    "string_too_short",
    "string_pattern_mismatch",
}


def _lean(node: Any) -> Any:
    if isinstance(node, list):
        return [_lean(item) for item in node]
    if isinstance(node, dict):
        local_only = {"minLength", "maxLength", "pattern", "minItems", "maxItems"}
        return {k: _lean(v) for k, v in node.items() if k not in local_only}
    return node


def generation_schema(evidence_ids: list[str]) -> dict[str, Any]:
    schema: dict[str, Any] = _lean(QuantumDraft.model_json_schema())
    defs = schema["$defs"]
    defs["Maturity"]["enum"].remove("established")
    defs["EvidenceID"]["enum"] = evidence_ids
    tier = defs["TierDraft"]["properties"]
    tier["quantum_feasible"]["enum"].remove("practical_now")
    pair = defs["Pair"]
    del pair["properties"]["axis"]
    pair["required"].remove("axis")
    tier["comparisons"] = {
        "type": "object",
        "properties": {axis: {"$ref": "#/$defs/Pair"} for axis in AXES},
        "required": list(AXES),
        "additionalProperties": False,
    }
    return schema


class _DuplicateField(ValueError):
    pass


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise _DuplicateField()
    return fields


def _failure(reason: str, category: str, details: str = "") -> SchemaError:
    error = SchemaError()
    error.message = f"Quantum structured response: finish={reason}; category={category}" + (
        f"; fields={details}" if details else ""
    )
    return error


def _safe_fields(exc: ValidationError) -> str:
    paths = []
    for entry in exc.errors(include_url=False, include_context=False, include_input=False)[:8]:
        # Unknown keys are model content, even inside a Pydantic error location.
        path = ".".join(
            str(p)
            if isinstance(p, int) and 0 <= p <= 63
            else p
            if isinstance(p, str) and p in _FIELDS
            else "?"
            for p in entry["loc"]
        )
        kind = entry["type"]
        paths.append(f"{path or 'root'}:{kind if kind in _ERROR_TYPES else 'validation'}")
    return ",".join(paths)


def parse_response(result: dict[str, Any], raw: AIMessage) -> QuantumDraft:
    value = raw.response_metadata.get("finish_reason")
    reason = (
        value
        if value in ("STOP", "MAX_TOKENS", "OTHER", "FINISH_REASON_UNSPECIFIED")
        else "UNKNOWN"
    )
    if reason != "STOP":
        raise _failure(reason, "incomplete_generation")
    try:
        payload = json.loads(raw.text, object_pairs_hook=_unique)
    except _DuplicateField:
        raise _failure(reason, "duplicate_json_field") from None
    except (ValueError, RecursionError):
        raise _failure(reason, "invalid_json") from None
    if result.get("parsing_error") or not isinstance(result.get("parsed"), dict):
        raise _failure(reason, "adapter_parse") from None
    if not isinstance(payload, dict):
        raise _failure(reason, "wire_shape", "root:model_type")
    for tier in TIERS:
        row = payload.get(tier)
        if not isinstance(row, dict):
            raise _failure(reason, "wire_shape", f"{tier}:model_type")
        pairs = row.get("comparisons")
        if not isinstance(pairs, dict) or set(pairs) != set(AXES):
            raise _failure(reason, "axis_keys", f"{tier}.comparisons:axis_set")
        ordered = []
        for axis in AXES:
            pair = pairs[axis]
            if not isinstance(pair, dict) or "axis" in pair:
                raise _failure(reason, "pair_shape", f"{tier}.comparisons.{axis}:pair_shape")
            ordered.append({"axis": axis, **pair})
        row["comparisons"] = ordered
    try:
        draft = QuantumDraft.model_validate(payload)
    except ValidationError as exc:
        raise _failure(reason, "domain_validation", _safe_fields(exc)) from None
    logging.getLogger("autosense").info("event=quantum_parse finish=STOP category=valid")
    return draft
