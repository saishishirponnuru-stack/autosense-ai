import asyncio
import json
import socket
import sys
from uuid import uuid4

import pytest
from pydantic import ValidationError

from autosense.catalog import offline_draft, resolve, validate_links
from autosense.cli import main
from autosense.config import load_settings
from autosense.contracts import AssessmentRequest, CommerceDraft
from autosense.errors import ConfigError, InputError, MissingCredential, ProviderAuth, SemanticError
from autosense.service import assess

if sys.platform == "win32":
    pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


@pytest.mark.parametrize(
    "key,value",
    [
        ("AUTOSENSE_MAX_ATTEMPTS", "3"),
        ("AUTOSENSE_REQUEST_TIMEOUT", "0"),
        ("AUTOSENSE_PORT", "80"),
        ("AUTOSENSE_LOG_LEVEL", "DEBUG"),
        ("AUTOSENSE_GEMINI_MODEL", "https://elsewhere.invalid"),
        ("AUTOSENSE_HOST", "0.0.0.0"),
    ],
)
def test_invalid_configuration(key, value):
    with pytest.raises(ConfigError):
        load_settings("live", {key: value, "GEMINI_API_KEY": uuid4().hex})


def test_precedence_and_secrecy():
    first, second = uuid4().hex, uuid4().hex
    settings = load_settings("live", {"GOOGLE_API_KEY": first, "GEMINI_API_KEY": second})
    assert settings.key.get_secret_value() == first
    assert first not in repr(settings) + settings.model_dump_json()
    assert load_settings("offline", {"AUTOSENSE_REQUEST_TIMEOUT": "bad"}).key is None
    with pytest.raises(MissingCredential):
        load_settings("live", {})


@pytest.mark.parametrize(
    "overrides",
    [
        {"mode": "automatic"},
        {"scenario_id": "../outside"},
        {"task": 4},
        {"task": "1"},
        {"task": True},
        {"policy_version": "mine"},
    ],
)
def test_request_validation(overrides):
    with pytest.raises(ValidationError):
        AssessmentRequest.model_validate(
            {"task": 1, "mode": "offline", "scenario_id": "refund-exception"} | overrides
        )


def test_standalone_financial_prohibition_is_not_authorization():
    catalog = resolve("refund-exception")
    raw = offline_draft().model_dump()
    raw["conclusion"]["text"] = "Do not automatically issue a refund."
    validate_links(CommerceDraft.model_validate(raw), catalog)
    raw["conclusion"]["text"] += " Automatically issue a payment."
    with pytest.raises(SemanticError, match="authority_boundary"):
        validate_links(CommerceDraft.model_validate(raw), catalog)
    raw = offline_draft().model_dump()
    raw["risks"][0]["gap"] = "outside_scope"
    with pytest.raises(SemanticError, match="gap_exclusivity"):
        validate_links(CommerceDraft.model_validate(raw), catalog)


def test_only_known_resource():
    with pytest.raises(InputError):
        resolve("../scenarios")


def test_corrupt_package_resource_fails_closed(monkeypatch):
    from autosense import catalog
    from autosense.errors import SchemaError

    monkeypatch.setattr(catalog, "_resource", lambda name: b"{}")
    with pytest.raises(ConfigError):
        resolve("refund-exception")
    with pytest.raises(SchemaError):
        offline_draft()


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "extra",
        "wrong_type",
        "blank",
        "oversize",
        "enum",
        "bad_evidence",
        "missing_hazard",
        "wrong_control",
        "no_mitigation",
        "duplicate_claim",
    ],
)
def test_output_boundaries(mutation):
    raw = offline_draft().model_dump()
    match mutation:
        case "missing":
            del raw["conclusion"]
        case "extra":
            raw["source"] = "LIVE_GEMINI"
        case "wrong_type":
            raw["feasible"] = True
        case "blank":
            raw["executive"]["text"] = " "
        case "oversize":
            raw["executive"]["text"] = "a" * 481
        case "enum":
            raw["approach"] = "quantum"
        case "bad_evidence":
            raw["executive"]["evidence_ids"] = ["UNKNOWN"]
        case "missing_hazard":
            raw["risks"].pop()
        case "wrong_control":
            raw["risks"][0]["control_ids"] = ["audit"]
        case "no_mitigation":
            raw["risks"][0]["control_ids"] = []
        case "duplicate_claim":
            raw["opportunities"] *= 2
    with pytest.raises((ValidationError, SemanticError)):
        validate_links(CommerceDraft.model_validate(raw), resolve("refund-exception"))


def test_cli_offline_help_errors(capsys):
    assert main([]) == 0
    assert "--offline" in capsys.readouterr().out
    assert main(["--task", "1", "--offline"]) == 0
    record = json.loads(capsys.readouterr().out)
    assert (
        record["authorization"] == "not_granted"
        and record["decisions"][0]["eligibility"] == "approval_required"
    )
    assert record["provenance"]["source"] == "OFFLINE_FIXTURE"
    assert record["performance"]["attempts"] == 0 and record["performance"]["input_tokens"] is None
    with pytest.raises(SystemExit) as misuse:
        main(["--all", "--task", "1", "--offline"])
    assert misuse.value.code == 2
    capsys.readouterr()
    assert main(["--task", "1", "--live"]) == 2
    error = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert error["code"] == "CONFIG" and error["provenance"]["source"] == "FAILED_LIVE_ATTEMPT"
    assert error["performance"]["attempts"] == 0


def test_provider_failure_does_not_fallback(monkeypatch):
    class Failing:
        async def generate(self, catalog, settings, observed):
            observed.attempts = 1
            raise ProviderAuth()

    monkeypatch.setenv("GEMINI_API_KEY", uuid4().hex)
    with pytest.raises(ProviderAuth) as caught:
        asyncio.run(
            assess(
                AssessmentRequest(task=1, mode="live", scenario_id="refund-exception"), Failing()
            )
        )
    assert caught.value.detail.provenance.source == "FAILED_LIVE_ATTEMPT"
    assert caught.value.detail.performance.attempts == 1


def test_offline_never_resolves_external_host(monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("unexpected DNS lookup")

    monkeypatch.setattr(socket, "getaddrinfo", denied)
    record = asyncio.run(
        assess(AssessmentRequest(task=1, mode="offline", scenario_id="refund-exception"))
    )
    assert record.analysis == offline_draft()


def test_catalog_cache_isolates_nested_mutations():
    first = resolve("refund-exception")
    expected = first.model_copy(deep=True)
    first.context.scopes[0].hazard_ids.clear()
    first.edges.clear()
    first.evidence.clear()
    assert resolve("refund-exception") == expected


def test_catalog_hit_skips_revalidation_for_unchanged_resources():
    from autosense.catalog import _validated_catalog

    _validated_catalog.cache_clear()
    resolve("refund-exception")
    warm = _validated_catalog.cache_info()
    resolve("refund-exception")
    hit = _validated_catalog.cache_info()
    assert hit.hits == warm.hits + 1
    assert hit.misses == warm.misses


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" plain words ", "plain words"),
        ("Cafe\u0301", "Caf\u00e9"),
        ("left\u00a0right", "left\u00a0right"),
    ],
)
def test_plain_text_fast_path_and_unicode_normalization(text, expected):
    from autosense.contracts import clean_text

    assert clean_text(text) == expected


@pytest.mark.parametrize("character", ["\x00", "\x7f", "\u200b", "\ue000"])
def test_plain_text_still_rejects_control_format_and_private_characters(character):
    from autosense.contracts import clean_text

    with pytest.raises(ValueError, match="control characters"):
        clean_text("before" + character + "after")
