"""Bounded single-event-loop state; reservation and admission never await."""

import secrets
from collections import deque
from dataclasses import dataclass, field
from time import monotonic_ns
from uuid import UUID, uuid4

from ..contracts import AssessmentError, DecisionRecord, SimulationRecord

SECOND_NS = 1_000_000_000
RATE_WINDOW_NS = 60 * SECOND_NS
RETENTION_NS = 1800 * SECOND_NS

type Record = DecisionRecord | SimulationRecord


def rid(record: Record) -> UUID:
    return record.record_id if isinstance(record, DecisionRecord) else record.comparison_id


ERRORS = {
    400: ("BAD_REQUEST", "Invalid request."),
    403: ("FORBIDDEN", "Session or request verification failed. Reopen the page and try again."),
    404: ("NOT_FOUND", "Record or page unavailable in this session."),
    408: ("READ_TIMEOUT", "Reading the request timed out."),
    409: ("CONFLICT", "This request is already running or the request key was reused."),
    410: ("GONE", "This result is no longer in the session."),
    413: ("TOO_LARGE", "Request exceeds the local size limit."),
    415: ("MEDIA_TYPE", "Unsupported content type."),
    422: ("INPUT", "Choose a valid scenario, scope, mode and compatible controls."),
    429: ("BUSY", "Local capacity reached. Wait before trying again."),
    500: ("INTERNAL", "Unexpected application error."),
}


class Problem(Exception):
    def __init__(self, status: int, detail: AssessmentError | None = None):
        self.status = status
        if detail is None:
            code, msg = ERRORS.get(status, ERRORS[400])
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
        if len(self.records) >= 12:
            del self.records[next(iter(self.records))]
        self.records[rid(record)] = record


def limit(queue: deque[int], cap: int) -> None:
    now = monotonic_ns()
    while queue and now - queue[0] >= RATE_WINDOW_NS:
        queue.popleft()
    if len(queue) >= cap:
        raise Problem(429)
    queue.append(now)


class Store:
    def __init__(self) -> None:
        self.sessions: dict[str, Session] = {}
        self.health: deque[int] = deque()
        self.live: deque[int] = deque()
        self.live_active = False
        self.requests = 0

    def session(self, key: str | None, create: bool) -> tuple[str, Session]:
        now = monotonic_ns()
        for k, s in list(self.sessions.items()):
            if not s.active and now - s.last_ns >= RETENTION_NS:
                del self.sessions[k]
        if key is None or key not in self.sessions:
            if not create:
                raise Problem(403)
            if len(self.sessions) >= 16:
                idle = [k for k, s in self.sessions.items() if not s.active]
                if not idle:
                    raise Problem(429)
                del self.sessions[min(idle, key=lambda k: self.sessions[k].last_ns)]
            key = secrets.token_urlsafe(32)
            self.sessions[key] = Session()
        s = self.sessions[key]
        s.last_ns = now
        for replay_key, entry in list(s.keys.items()):
            if now - entry.created_ns >= RETENTION_NS and (entry.result or entry.error):
                del s.keys[replay_key]
        return key, s
