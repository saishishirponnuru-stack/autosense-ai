"""Bounded single-event-loop state; reservation and admission never await."""

import secrets
from collections import deque
from dataclasses import dataclass, field
from http import HTTPStatus
from time import monotonic_ns
from uuid import UUID, uuid4

from ..contracts import AssessmentError, DecisionRecord, SimulationRecord

SECOND_NS = 1_000_000_000
RATE_WINDOW_NS = 60 * SECOND_NS
RETENTION_NS = 1800 * SECOND_NS

MAX_SESSIONS = 16
MAX_RECORDS = 12

type Record = DecisionRecord | SimulationRecord


def rid(record: Record) -> UUID:
    return record.record_id if isinstance(record, DecisionRecord) else record.comparison_id


ERRORS: dict[int, tuple[str, str]] = {
    HTTPStatus.METHOD_NOT_ALLOWED: ("METHOD_NOT_ALLOWED", "Method not allowed for this resource."),
    HTTPStatus.BAD_REQUEST: ("BAD_REQUEST", "Invalid request."),
    HTTPStatus.FORBIDDEN: (
        "FORBIDDEN",
        "Session or request verification failed. Reopen the page and try again.",
    ),
    HTTPStatus.NOT_FOUND: ("NOT_FOUND", "Record or page unavailable in this session."),
    HTTPStatus.REQUEST_TIMEOUT: ("READ_TIMEOUT", "Reading the request timed out."),
    HTTPStatus.CONFLICT: (
        "CONFLICT",
        "This request is already running or the request key was reused.",
    ),
    HTTPStatus.GONE: ("GONE", "This result is no longer in the session."),
    HTTPStatus.REQUEST_ENTITY_TOO_LARGE: ("TOO_LARGE", "Request exceeds the local size limit."),
    HTTPStatus.UNSUPPORTED_MEDIA_TYPE: ("MEDIA_TYPE", "Unsupported content type."),
    HTTPStatus.UNPROCESSABLE_ENTITY: (
        "INPUT",
        "Choose a valid scenario, scope, mode and compatible controls.",
    ),
    HTTPStatus.TOO_MANY_REQUESTS: ("BUSY", "Local capacity reached. Wait before trying again."),
    HTTPStatus.INTERNAL_SERVER_ERROR: ("INTERNAL", "Unexpected application error."),
}


class Problem(Exception):
    def __init__(self, status: int, detail: AssessmentError | None = None):
        self.status = status
        if detail is None:
            code, msg = ERRORS.get(status, ERRORS[HTTPStatus.BAD_REQUEST])
            detail = AssessmentError(
                error_id=uuid4(),
                code=code,
                message=msg,
                retryable=False,
                task=None,
                provenance=None,
                performance=None,
            )
        self.detail = detail
        super().__init__(detail.code)


@dataclass
class Replay:
    signature: bytes
    created_ns: int = field(default_factory=lambda: monotonic_ns())
    result: UUID | None = None
    error: tuple[int, AssessmentError] | None = None


@dataclass
class Session:
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    last_ns: int = field(default_factory=lambda: monotonic_ns())
    records: dict[UUID, Record] = field(default_factory=dict)
    keys: dict[tuple[str, UUID], Replay] = field(default_factory=dict)
    reads: deque[int] = field(default_factory=deque)
    writes: deque[int] = field(default_factory=deque)
    observations: dict[str, object] = field(default_factory=dict)
    active: int = 0

    def save(self, record: Record) -> None:
        if len(self.records) >= MAX_RECORDS:
            del self.records[next(iter(self.records))]
        self.records[rid(record)] = record


def limit(queue: deque[int], cap: int) -> None:
    now = monotonic_ns()
    while queue and now - queue[0] >= RATE_WINDOW_NS:
        queue.popleft()
    if len(queue) >= cap:
        raise Problem(HTTPStatus.TOO_MANY_REQUESTS)
    queue.append(now)


class Store:
    def __init__(self) -> None:
        self.sessions: dict[str, Session] = {}
        self.health: deque[int] = deque()
        self.live: deque[int] = deque()
        self.live_active = False
        self.requests = 0

    def session(self, key: str | None, create: bool) -> tuple[str, Session]:
        """Expire idle sessions and completed replays, never evict in-flight work."""
        now = monotonic_ns()
        for k, s in list(self.sessions.items()):
            if not s.active and now - s.last_ns >= RETENTION_NS:
                del self.sessions[k]
        if key is None or key not in self.sessions:
            if not create:
                raise Problem(HTTPStatus.FORBIDDEN)
            if len(self.sessions) >= MAX_SESSIONS:
                idle = [k for k, s in self.sessions.items() if not s.active]
                if not idle:
                    raise Problem(HTTPStatus.TOO_MANY_REQUESTS)
                del self.sessions[min(idle, key=lambda k: self.sessions[k].last_ns)]
            key = secrets.token_urlsafe(32)
            self.sessions[key] = Session()
        s = self.sessions[key]
        s.last_ns = now
        for replay_key, entry in list(s.keys.items()):
            if now - entry.created_ns >= RETENTION_NS and (entry.result or entry.error):
                del s.keys[replay_key]
        return key, s
