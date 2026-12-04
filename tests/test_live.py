"""Explicitly paid/networked; excluded from the default offline suite."""

import asyncio
import os

import pytest

from autosense.contracts import AssessmentRequest
from autosense.service import assess


@pytest.mark.live
@pytest.mark.enable_socket
def test_authorized_commerce(monkeypatch):
    if os.environ.get("AUTOSENSE_RUN_LIVE") != "1":
        pytest.skip("Separate live authorization required")
    monkeypatch.setenv("AUTOSENSE_MAX_ATTEMPTS", "1")
    record = asyncio.run(
        assess(AssessmentRequest(task=1, mode="live", scenario_id="refund-exception"))
    )
    assert record.provenance.source == "LIVE_GEMINI"
    assert record.performance.attempts == 1
    assert record.authorization == "not_granted" and record.provenance.policy_version == "policy-v1"
