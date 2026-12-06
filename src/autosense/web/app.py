"""Loopback-only SSR and JSON adapters; one in-memory store per application."""

import asyncio
import json
import logging
import secrets
import sys
from http import HTTPStatus
from importlib.metadata import version
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from ..catalog import DEFAULTS, TASKS, resolve
from ..config import load_settings
from ..contracts import (
    AXES,
    AssessmentError,
    AssessmentRequest,
    DecisionRecord,
    SimulationRecord,
    SimulationRequest,
    Task,
)
from ..errors import AutoSenseError
from ..policy import VERSION
from ..prompts import VERSIONS
from ..reports import BOUNDARY, render, render_comparison, sections
from ..service import assess, simulate
from .session import Problem, Record, Replay, Session, Store, limit, rid

ROOT = Path(__file__).parent
API = "/api/v1"
MAX_ACTIVE_REQUESTS = 16
MAX_REPLAYS_PER_SESSION = 128
LIVE_STARTS_PER_MINUTE = 6
READS_PER_MINUTE = 240
WRITES_PER_MINUTE = 60
HEALTH_READS_PER_MINUTE = 120
MAX_BODY_BYTES = 8192
log = logging.getLogger(__name__)
BODY_TIMEOUT_SECONDS = 5.0
LABELS = {1: "Commerce", 2: "Healthcare", 3: "Quantum"}
SOURCE = {
    "LIVE_GEMINI": "Live Gemini",
    "OFFLINE_FIXTURE": "Offline example",
    "TEST_DOUBLE": "Test double",
    "POLICY_ONLY": "Policy-only simulation",
    "FAILED_LIVE_ATTEMPT": "Live assessment failed",
}
STATUS = {
    "INPUT": HTTPStatus.UNPROCESSABLE_ENTITY,
    "CONFIG": HTTPStatus.SERVICE_UNAVAILABLE,
    "PROVIDER_QUOTA": HTTPStatus.TOO_MANY_REQUESTS,
    "PROVIDER_RATE": HTTPStatus.TOO_MANY_REQUESTS,
    "PROVIDER_TIMEOUT": HTTPStatus.GATEWAY_TIMEOUT,
    "PROVIDER_UNAVAILABLE": HTTPStatus.SERVICE_UNAVAILABLE,
    "POLICY": HTTPStatus.INTERNAL_SERVER_ERROR,
    "INTERNAL": HTTPStatus.INTERNAL_SERVER_ERROR,
}
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
}
APP_VERSION = version("autosense-ai")


def passive(s: Session) -> dict[str, object]:
    try:
        model: str | None = load_settings("live").model
        configured = True
    except AutoSenseError:
        model = None
        configured = False
    observation = s.observations if configured and s.observations.get("model") == model else {}
    return {
        "configured": configured,
        "model": model,
        "state": "untested",
        "last_success_at": None,
        "last_error_code": None,
        "last_duration_ms": None,
        **observation,
        "versions": {
            "app_version": APP_VERSION,
            "schema_version": "1.0",
            "policy_version": VERSION,
            "catalog_version": "catalog-v2",
            "evidence_version": "evidence-v2",
        },
        "modes": ["offline", "live"] if configured else ["offline"],
    }


def _single_header(req: Request, name: str) -> str | None:
    """Fail closed on ambiguous credentials/keys instead of choosing the first value."""
    values = req.headers.getlist(name)
    return values[0] if len(values) == 1 else None


def safe_uuid(value: object) -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY) from None


def unique(items: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(items)
    if len(fields) != len(items):
        raise Problem(HTTPStatus.BAD_REQUEST)
    return fields


async def payload(req: Request, api: bool) -> dict[str, Any]:
    """Bound both declared and streamed bytes before decoding any submitted fields."""
    media = req.headers.get("content-type", "").partition(";")[0].lower()
    if media != ("application/json" if api else "application/x-www-form-urlencoded"):
        raise Problem(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
    lengths = req.headers.getlist("content-length")
    if lengths:
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            raise Problem(HTTPStatus.BAD_REQUEST)
        digits = lengths[0].lstrip("0")
        if len(digits) > len(str(MAX_BODY_BYTES)) or int(digits or "0") > MAX_BODY_BYTES:
            raise Problem(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    data = bytearray()
    try:
        async with asyncio.timeout(BODY_TIMEOUT_SECONDS):
            async for chunk in req.stream():
                if len(data) + len(chunk) > MAX_BODY_BYTES:
                    raise Problem(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                data.extend(chunk)
        if api:
            obj = json.loads(data, object_pairs_hook=unique)
            if not isinstance(obj, dict):
                raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
            return obj
        pairs = parse_qs(
            data.decode(), keep_blank_values=True, strict_parsing=True, max_num_fields=24
        )
        if any(len(v) != 1 for k, v in pairs.items() if k != "selected_controls"):
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        return {k: v if k == "selected_controls" else v[0] for k, v in pairs.items()}
    except ClientDisconnect:
        raise Problem(HTTPStatus.BAD_REQUEST) from None
    except TimeoutError:
        raise Problem(HTTPStatus.REQUEST_TIMEOUT) from None
    except (ValueError, RecursionError):
        raise Problem(HTTPStatus.BAD_REQUEST) from None


def create_app(port: int = 8765) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = Store()
    host = f"127.0.0.1:{port}"
    catalogs = {sid: resolve(sid) for sid in TASKS}
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"])
    )
    env.filters["human"] = lambda value: str(value).replace("_", " ").capitalize()
    env.filters["ordered_pairs"] = lambda pairs: sorted(
        pairs, key=lambda pair: AXES.index(pair.axis)
    )
    env.globals.update(
        labels=LABELS,
        sources=SOURCE,
        defaults=DEFAULTS,
        catalogs=catalogs,
        rid=rid,
        boundary=BOUNDARY,
    )
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    def page(req: Request, name: str, **ctx: Any) -> Response:
        s: Session = req.state.session
        common = {
            "path": req.url.path,
            "csrf": s.csrf,
            "key": uuid4(),
            "status": passive(s),
            "session": s,
        }
        return Response(
            env.get_template(name + ".html").render(common | ctx), media_type="text/html"
        )

    def fail(req: Request, p: Problem) -> Response:
        if p.status == HTTPStatus.UNPROCESSABLE_ENTITY and hasattr(req.state, "form"):
            form = req.state.form
            sid = form.get("scenario_id")
            cat = catalogs.get(sid) if isinstance(sid, str) else None
            if cat is not None:
                if req.url.path == "/studio":
                    mode = "live" if form.get("mode") == "live" else "offline"
                    res = page(req, "studio", cat=cat, mode=mode, problem=p)
                    res.status_code = p.status
                    return res
                scope = next(
                    (sc for sc in cat.context.scopes if sc.scope_id == form.get("scope_id")), None
                )
                if scope is not None:
                    par = next(
                        (
                            r
                            for r in req.state.session.records.values()
                            if isinstance(r, DecisionRecord)
                            and str(r.record_id) == form.get("parent_record_id")
                            and r.context.scenario_id == sid
                        ),
                        None,
                    )
                    selected = form.get("selected_controls", [])
                    safe = [
                        c
                        for c in scope.applicable_controls
                        if isinstance(selected, list) and c in selected
                    ]
                    res = lab_page(
                        req, cat.context.scenario_id, scope.scope_id, par, problem=p, selection=safe
                    )
                    res.status_code = p.status
                    return res
        if not req.url.path.startswith("/api/") and hasattr(req.state, "session"):
            res = page(req, "error", problem=p, back=getattr(req.state, "back", "/studio"))
            res.status_code = p.status
            return res
        return JSONResponse(p.detail.model_dump(mode="json"), status_code=p.status)

    @app.middleware("http")
    async def security(req: Request, call_next: Any) -> Response:
        counted = False
        session = None
        cookie = None
        try:
            if req.headers.getlist("host") != [host]:
                raise Problem(HTTPStatus.BAD_REQUEST)
            if req.method == "POST" and req.headers.getlist("origin") != ["http://" + host]:
                raise Problem(HTTPStatus.FORBIDDEN)
            if store.requests >= MAX_ACTIVE_REQUESTS:
                raise Problem(HTTPStatus.TOO_MANY_REQUESTS)
            counted = True
            store.requests += 1
            path = req.url.path
            if path == API + "/health":
                limit(store.health, HEALTH_READS_PER_MINUTE)
            elif not path.startswith("/static/"):
                create = req.method == "GET" and (
                    path in ("/", "/studio", "/lab", "/diagnostics") or path.startswith("/records/")
                )
                cookie, session = store.session(req.cookies.get("autosense"), create)
                req.state.session = session
                session.active += 1
                limit(
                    session.writes if req.method == "POST" else session.reads,
                    WRITES_PER_MINUTE if req.method == "POST" else READS_PER_MINUTE,
                )
            res: Response = await call_next(req)
            if cookie and cookie != req.cookies.get("autosense"):
                res.set_cookie("autosense", cookie, httponly=True, samesite="strict")
        except Problem as exc:
            res = fail(req, exc)
        except Exception as exc:
            fault = Problem(HTTPStatus.INTERNAL_SERVER_ERROR)
            log.error("request failed id=%s type=%s", fault.detail.error_id, type(exc).__name__)
            res = fail(req, fault)
        finally:
            if session is not None:
                session.active -= 1
            if counted:
                store.requests -= 1
        res.headers.update(HEADERS)
        return res

    @app.exception_handler(Problem)
    async def problem(req: Request, exc: Problem) -> Response:
        return fail(req, exc)

    @app.exception_handler(RequestValidationError)
    async def invalid(req: Request, exc: RequestValidationError) -> Response:
        return fail(req, Problem(HTTPStatus.UNPROCESSABLE_ENTITY))

    @app.exception_handler(HTTPException)
    async def http_error(req: Request, exc: HTTPException) -> Response:
        res = fail(req, Problem(exc.status_code))
        if (
            exc.status_code == HTTPStatus.METHOD_NOT_ALLOWED
            and exc.headers
            and "Allow" in exc.headers
        ):
            res.headers["Allow"] = exc.headers["Allow"]
        return res

    @app.get(API + "/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "app_version": APP_VERSION}

    @app.get(API + "/status")
    async def status(req: Request) -> dict[str, object]:
        return passive(req.state.session)

    @app.get(API + "/scenarios")
    async def scenarios() -> dict[str, object]:
        return {"scenarios": [catalogs[s].context for s in sorted(catalogs)]}

    def record(req: Request, identifier: UUID) -> Record:
        obj: Record | None = req.state.session.records.get(identifier)
        if obj is None:
            raise Problem(HTTPStatus.NOT_FOUND)
        return obj

    @app.get(API + "/records/{identifier}")
    async def get_record(req: Request, identifier: UUID) -> Record:
        return record(req, identifier)

    @app.get(API + "/records/{identifier}/export")
    async def export(req: Request, identifier: UUID, format: str) -> Response:
        if format not in ("json", "md", "txt"):
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        obj = record(req, identifier)
        if isinstance(obj, DecisionRecord):
            from ..publication import STEMS

            files = render(obj)
            stem = STEMS[obj.task]
        else:
            files = render_comparison(obj)
            stem = "comparison"
        return Response(
            files[format],
            media_type={"json": "application/json", "md": "text/markdown", "txt": "text/plain"}[
                format
            ],
            headers={"Content-Disposition": f'attachment; filename="{stem}-{identifier}.{format}"'},
        )

    @app.get("/")
    async def overview(req: Request) -> Response:
        return page(req, "overview")

    @app.get("/studio")
    async def studio(
        req: Request, task: int = 1, scenario: str | None = None, mode: str = "offline"
    ) -> Response:
        if task not in (1, 2, 3) or mode not in ("offline", "live"):
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        sid = scenario or DEFAULTS[cast(Task, task)]
        if TASKS.get(sid) != task:
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        return page(req, "studio", cat=catalogs[sid], mode=mode)

    def lab_page(
        req: Request,
        sid: str,
        scope_id: str | None,
        parent: DecisionRecord | None,
        comparison: SimulationRecord | None = None,
        problem: Problem | None = None,
        selection: list[str] | None = None,
    ) -> Response:
        cat = catalogs.get(sid)
        if not cat:
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        scope = next(
            (
                s
                for s in cat.context.scopes
                if s.scope_id == (scope_id or cat.context.scopes[0].scope_id)
            ),
            None,
        )
        if not scope:
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        if comparison is None:
            baseline = SimulationRequest(
                scenario_id=sid,
                scope_id=scope.scope_id,
                parent_record_id=parent.record_id if parent else None,
                selected_controls=scope.baseline_controls,
            )
            comparison = simulate(baseline, {parent.record_id: parent} if parent else None)
        return page(
            req,
            "lab",
            cat=cat,
            scope=scope,
            parent=parent,
            comparison=comparison,
            selection=selection if selection is not None else comparison.selected_controls,
            problem=problem,
            saved=comparison.comparison_id in req.state.session.records,
        )

    @app.get("/lab")
    async def lab(
        req: Request,
        scenario: str | None = None,
        scope: str | None = None,
        parent: UUID | None = None,
    ) -> Response:
        obj = record(req, parent) if parent else None
        if obj and (
            not isinstance(obj, DecisionRecord) or scenario and scenario != obj.context.scenario_id
        ):
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
        par = obj if isinstance(obj, DecisionRecord) else None
        return lab_page(
            req, scenario or (par.context.scenario_id if par else DEFAULTS[1]), scope, par
        )

    @app.get("/records/{identifier}")
    async def detail(req: Request, identifier: UUID) -> Response:
        obj = record(req, identifier)
        if isinstance(obj, SimulationRecord):
            par = req.state.session.records.get(obj.parent_record_id)
            return lab_page(req, obj.scenario_id, obj.scope_id, par, obj)
        return page(req, "detail", r=obj, content=sections(obj))

    @app.get("/diagnostics")
    async def diagnostics(req: Request) -> Response:
        return page(req, "diagnostics", python=sys.version.split()[0], prompts=VERSIONS)

    async def parse_command(
        req: Request, simulation: bool, api: bool
    ) -> tuple[UUID, SimulationRequest | AssessmentRequest]:
        """Authenticate the write and canonicalize form/JSON inputs before reserving a key."""
        session: Session = req.state.session
        fields = await payload(req, api)
        token = _single_header(req, "x-csrf-token") if api else fields.pop("csrf", None)
        if (
            not isinstance(token, str)
            or not token.isascii()
            or not secrets.compare_digest(token, session.csrf)
        ):
            raise Problem(HTTPStatus.FORBIDDEN)
        if not api:
            req.state.form = fields
        key = safe_uuid(_single_header(req, "idempotency-key") if api else fields.pop("key", None))
        try:
            if simulation:
                if not api:
                    fields.setdefault("selected_controls", [])
                    if not fields.get("parent_record_id"):
                        fields.pop("parent_record_id", None)
                sim_request = SimulationRequest.model_validate_json(json.dumps(fields))
                if len(set(sim_request.selected_controls)) != len(sim_request.selected_controls):
                    raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
                command: SimulationRequest | AssessmentRequest = sim_request.model_copy(
                    update={"selected_controls": sorted(sim_request.selected_controls)}
                )
                req.state.back = "/lab"
                catalog = catalogs.get(sim_request.scenario_id)
                if catalog and any(
                    scope.scope_id == sim_request.scope_id for scope in catalog.context.scopes
                ):
                    req.state.back += (
                        f"?scenario={sim_request.scenario_id}&scope={sim_request.scope_id}"
                    )
                    if sim_request.parent_record_id in session.records:
                        req.state.back += f"&parent={sim_request.parent_record_id}"
            else:
                if not api and fields.get("task") in ("1", "2", "3"):
                    fields["task"] = int(fields["task"])
                command = AssessmentRequest.model_validate(fields)
                if TASKS.get(command.scenario_id) != command.task:
                    raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY)
                req.state.back = f"/studio?task={command.task}&scenario={command.scenario_id}&mode={command.mode}"
        except ValidationError:
            raise Problem(HTTPStatus.UNPROCESSABLE_ENTITY) from None
        return key, command

    async def execute(req: Request, simulation: bool, api: bool) -> Response:
        key, command = await parse_command(req, simulation, api)
        session: Session = req.state.session
        slot = ("simulation" if simulation else "assessment", key)
        sig = command.model_dump_json().encode()
        entry = session.keys.get(slot)
        if entry:
            if entry.signature != sig:
                raise Problem(HTTPStatus.CONFLICT)
            if entry.error:
                raise Problem(*entry.error)
            if entry.result is None:
                raise Problem(HTTPStatus.CONFLICT)
            obj = session.records.get(entry.result)
            if obj is None:
                raise Problem(HTTPStatus.GONE)
        else:
            if len(session.keys) >= MAX_REPLAYS_PER_SESSION:
                raise Problem(HTTPStatus.TOO_MANY_REQUESTS)
            live = isinstance(command, AssessmentRequest) and command.mode == "live"
            if live:
                if store.live_active:
                    raise Problem(HTTPStatus.TOO_MANY_REQUESTS)
                limit(store.live, LIVE_STARTS_PER_MINUTE)
                store.live_active = True
            entry = Replay(sig)
            session.keys[slot] = entry
            try:
                if isinstance(command, SimulationRequest):
                    parents = {
                        k: v for k, v in session.records.items() if isinstance(v, DecisionRecord)
                    }
                    if command.parent_record_id and command.parent_record_id not in parents:
                        raise Problem(HTTPStatus.NOT_FOUND)
                    obj = simulate(command, parents)
                else:
                    obj = await assess(command)
                    if live and obj.provenance.source == "LIVE_GEMINI":
                        old = (
                            session.observations
                            if session.observations.get("model") == obj.provenance.requested_model
                            else {}
                        )
                        session.observations = old | {
                            "model": obj.provenance.requested_model,
                            "state": "verified",
                            "last_success_at": obj.provenance.finished_at.isoformat(),
                            "last_duration_ms": obj.performance.duration_ms,
                        }
                session.save(obj)
                entry.result = rid(obj)
            except AutoSenseError as exc:
                detail = exc.detail or AssessmentError(
                    error_id=uuid4(),
                    code=exc.code,
                    message=exc.message,
                    retryable=exc.retryable,
                    task=getattr(command, "task", None),
                    provenance=None,
                    performance=None,
                )
                if live and exc.code not in ("INPUT", "CONFIG", "POLICY", "INTERNAL"):
                    model = (
                        detail.provenance.requested_model
                        if detail.provenance
                        else passive(session)["model"]
                    )
                    old = session.observations if session.observations.get("model") == model else {}
                    session.observations = old | {
                        "model": model,
                        "state": "temporarily_unavailable" if exc.retryable else "failed",
                        "last_error_code": exc.code,
                        "last_duration_ms": detail.performance.duration_ms
                        if detail.performance
                        else None,
                    }
                entry.error = (
                    STATUS.get(
                        exc.code,
                        HTTPStatus.BAD_GATEWAY if live else HTTPStatus.INTERNAL_SERVER_ERROR,
                    ),
                    detail,
                )
                raise Problem(*entry.error) from None
            except Problem as exc:
                entry.error = (exc.status, exc.detail)
                raise
            except Exception as exc:
                fault = Problem(HTTPStatus.INTERNAL_SERVER_ERROR)
                log.error(
                    "execution failed id=%s type=%s", fault.detail.error_id, type(exc).__name__
                )
                entry.error = (HTTPStatus.INTERNAL_SERVER_ERROR, fault.detail)
                raise Problem(*entry.error) from None
            finally:
                if live:
                    store.live_active = False
                if entry.result is None and entry.error is None:
                    entry.error = (
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        Problem(HTTPStatus.INTERNAL_SERVER_ERROR).detail,
                    )
        location = f"/records/{rid(obj)}"
        if api:
            return JSONResponse(
                obj.model_dump(mode="json"),
                status_code=HTTPStatus.CREATED,
                headers={"Location": API + location},
            )
        return RedirectResponse(location, status_code=HTTPStatus.SEE_OTHER)

    @app.post(API + "/assessments")
    async def create_assessment(req: Request) -> Response:
        return await execute(req, False, True)

    @app.post(API + "/simulations")
    async def create_simulation(req: Request) -> Response:
        return await execute(req, True, True)

    @app.post("/studio")
    async def submit_studio(req: Request) -> Response:
        return await execute(req, False, False)

    @app.post("/lab")
    async def submit_lab(req: Request) -> Response:
        return await execute(req, True, False)

    return app
