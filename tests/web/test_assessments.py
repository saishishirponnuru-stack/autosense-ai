"""Read a workspace, generate and export offline assessments, then compare safeguards."""

from http import HTTPStatus
from uuid import uuid4

import pytest

from autosense.service import assess

from .support import (
    ASSESSMENTS,
    ASYNC_MARKS,
    COMMERCE,
    SIMULATIONS,
    assert_public_error,
    open_session,
)

pytestmark = ASYNC_MARKS


async def test_health_is_public_but_status_requires_a_session(client):
    response = await client.get("/api/v1/health")
    assert response.json()["status"] == "ok"
    assert not client.cookies
    assert (await client.get("/api/v1/status")).status_code == HTTPStatus.FORBIDDEN
    await open_session(client)
    assert (await client.get("/api/v1/status")).json()["state"] == "untested"
    assert len((await client.get("/api/v1/scenarios")).json()["scenarios"]) == 4


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/studio",
        "/studio?task=2&scenario=diagnostic-boundary",
        "/lab?scenario=tier-comparison&scope=slots",
        "/diagnostics",
    ],
)
async def test_workspace_deep_link_opens(client, path):
    assert (await client.get(path)).status_code == HTTPStatus.OK


@pytest.mark.parametrize(
    ("task", "scenario"), [(1, "refund-exception"), (2, "clinical-draft"), (3, "tier-comparison")]
)
async def test_offline_assessment_views_match_owned_record(
    client, visitor, headers, task, scenario
):
    response = await client.post(
        ASSESSMENTS,
        json={"task": task, "scenario_id": scenario, "mode": "offline"},
        headers=headers,
    )
    assert response.status_code == HTTPStatus.CREATED
    record = response.json()
    location = response.headers["location"]
    assert record["performance"]["attempts"] == 0
    assert record["provenance"]["source"] == "OFFLINE_FIXTURE"
    assert (await client.get(location)).json() == record
    await open_session(visitor)
    foreign = await visitor.get(location)
    unknown = await visitor.get(f"/api/v1/records/{uuid4()}")
    for denied in (foreign, unknown):
        assert_public_error(denied, HTTPStatus.NOT_FOUND, "NOT_FOUND")
        assert record["record_id"] not in denied.text
    assert foreign.json()["message"] == unknown.json()["message"]

    page = await client.get(location.removeprefix("/api/v1"))
    assert page.status_code == HTTPStatus.OK
    assert "decision trace" in page.text.lower()
    for extension in ("json", "txt", "md"):
        download = await client.get(location + "/export", params={"format": extension})
        assert download.status_code == HTTPStatus.OK, extension
        assert record["record_id"] in download.headers["content-disposition"]
        if extension == "json":
            assert download.json()["record"] == record
        else:
            assert b"OFFLINE_FIXTURE" in download.content


@pytest.mark.parametrize(
    ("task", "scenario"), [(1, "refund-exception"), (2, "clinical-draft"), (3, "tier-comparison")]
)
async def test_key_replays_original_assessment_but_not_changed_mode(
    client, headers, task, scenario
):
    data = {"task": task, "scenario_id": scenario, "mode": "offline"}
    original = await client.post(ASSESSMENTS, headers=headers, json=data)
    replay = await client.post(ASSESSMENTS, headers=headers, json=data)
    conflict = await client.post(ASSESSMENTS, headers=headers, json=data | {"mode": "live"})
    assert original.status_code == HTTPStatus.CREATED
    assert replay.json() == original.json()
    assert_public_error(conflict, HTTPStatus.CONFLICT, "CONFLICT")
    assert "request key was reused" in conflict.json()["message"]


@pytest.fixture
async def parent_id(client, headers):
    response = await client.post(ASSESSMENTS, headers=headers, json=COMMERCE)
    assert response.status_code == HTTPStatus.CREATED
    return response.json()["record_id"]


def refund_simulation(parent_id):
    return {
        "scenario_id": "refund-exception",
        "scope_id": "refund",
        "parent_record_id": parent_id,
        "selected_controls": ["idempotency"],
    }


async def test_export_selected_simulation(client, headers, parent_id):
    response = await client.post(
        SIMULATIONS,
        headers=headers | {"idempotency-key": str(uuid4())},
        json=refund_simulation(parent_id),
    )
    assert response.status_code == HTTPStatus.CREATED
    assert response.json()["changed_hazards"] == ["duplicate_payment"]
    comparison = response.json()
    assert comparison["provenance"]["source"] == "POLICY_ONLY"
    for decision in ("baseline", "revised"):
        assert comparison[decision]["eligibility"] == "approval_required"
        assert comparison[decision]["oversight"]["role"] == "financial_approver"
    export = response.headers["location"] + "/export"
    assert (await client.get(export, params={"format": "json"})).json()["record"] == response.json()
    assert (
        await client.get(export, params={"format": "pdf"})
    ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY


async def test_simulation_parent_must_belong_to_requesting_session(visitor, parent_id):
    response = await visitor.post(
        SIMULATIONS, headers=await open_session(visitor), json=refund_simulation(parent_id)
    )
    assert response.status_code == HTTPStatus.NOT_FOUND


async def test_lab_rejects_scenario_mismatch(client, parent_id):
    response = await client.get("/lab", params={"parent": parent_id, "scenario": "clinical-draft"})
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


async def test_record_id_must_be_uuid(client, headers):
    assert (
        await client.get("/api/v1/records/not-a-uuid")
    ).status_code == HTTPStatus.UNPROCESSABLE_ENTITY


async def test_record_title_is_escaped_in_html(client, headers, monkeypatch):
    async def assessment_with_markup(request):
        record = await assess(request)
        context = record.context.model_copy(update={"title": "<em>literal test</em>"})
        return record.model_copy(update={"context": context})

    monkeypatch.setattr("autosense.web.app.assess", assessment_with_markup)
    response = await client.post(ASSESSMENTS, headers=headers, json=COMMERCE)
    html = (await client.get(response.headers["location"].removeprefix("/api/v1"))).text
    assert "&lt;em&gt;literal test&lt;/em&gt;" in html
    assert "<em>literal test</em>" not in html


async def test_evicted_result_cannot_be_regenerated_by_replay(client, headers):
    original = await client.post(ASSESSMENTS, headers=headers, json=COMMERCE)
    for _ in range(12):
        next_result = await client.post(
            ASSESSMENTS, headers=headers | {"idempotency-key": str(uuid4())}, json=COMMERCE
        )
        assert next_result.status_code == HTTPStatus.CREATED
    assert (await client.get(original.headers["location"])).status_code == HTTPStatus.NOT_FOUND
    replay = await client.post(ASSESSMENTS, headers=headers, json=COMMERCE)
    assert replay.status_code == HTTPStatus.GONE
