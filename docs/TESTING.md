# Engineering checks

Install the project and the hashed development dependencies as described in the [quick start](../README.md#quick-start). Run from the repository root:

```sh
python -m pytest -q --cov
python -m pytest -q tests/web
python -m pytest -q tests/test_provider.py tests/test_provider_lifecycle.py tests/test_quantum_wire.py
python -I benchmarks/offline.py
```

The offline suite denies external sockets, clears provider credentials and redirects publication to a temporary working directory. On Windows, the event loop needs a loopback wakeup socket. Web clients dispatch directly to ASGI; tests never start a paid connectivity probe. **Only for an explicitly authorized live assessment**, configure the key privately and run `python main.py --task 1 --live`, then `python main.py --verify`. Do not use a mock or an offline receipt as evidence of a new live run.

## Web test guide and migration map

[Fixtures](../tests/web/conftest.py) give each case a fresh app and store. The owner and visitor use independent HTTPX cookie jars against that app. Async fixture context managers close the clients even on assertion failure. The `headers` fixture initializes a real browser session from the CSRF meta tag and creates a fresh idempotency key. Reuse that key only when testing replay. Request rejection checks assert the public error envelope (code, correlation ID, cache policy and no successful Location). Invalid assessments also check that no generator was awaited and the session contains no successful record. Duplicate CSRF or idempotency headers are rejected rather than choosing one value. Native async test functions run on asyncio through AnyIO's existing pytest plugin; no additional test dependency. The concurrency test holds the first request at an event and releases/joins it in teardown. The rate and retention checks advance a fake integer monotonic clock, not wall time.

The previous combined cases in `tests/test_web.py` map to these responsibilities (test names below omit the `test_` prefix):

| Former case | Current cases |
|---|---|
| workspace_apis_and_exports | [Assessments](../tests/web/test_assessments.py): public health vs session status, discovery, deep links, per-domain owned-record views and exports, original-key replay vs changed mode, selected simulation export, foreign parent, invalid record ID and scenario mismatch. |
| guardrails_and_form_binding | [Requests](../tests/web/test_requests.py): parameterized header, body and assessment rejection; form redirect and protection headers. |
| live_admission_idempotency_and_passive_diagnostics | [Sessions](../tests/web/test_sessions.py): pending_live_call_rejects_duplicates_and_replays_failure checks concurrent capacity, cached error, one invocation and redacted diagnostics. |
| bounded_session_and_record_lifetimes | Sessions: busy_session_survives_capacity_eviction_then_expires_when_idle. |
| html_autoescape_and_evicted_replay | Assessments: record_title_is_escaped_in_html and evicted_result_cannot_be_regenerated_by_replay. |
| stream_limits_and_safe_form_recovery | Requests: incomplete_stream_expires, chunked_body_limit_does_not_depend_on_declared_length, invalid studio and lab form recovery. |
| rate_and_replay_windows | Sessions: separate exact rate and replay deadline cases, including one nanosecond before expiry, fractional-clock regressions and pending replay protection. |
| body_rejects_declared_oversize_without_read_and_maps_disconnect | Requests: length_checks_precede_stream_reads checks the status **and** the number of receive calls. |
| unexpected_failure_is_traceable_without_payload | Requests: internal_failure_replays_same_redacted_id and wrong_method_advertises_allowed_method. |

## Generation, errors and ownership

[CLI](../main.py) → [shared assessment](../src/autosense/service.py) → [task prompt](../src/autosense/prompts.py) and [structured Gemini adapter](../src/autosense/gemini.py) → [local validation](../src/autosense/catalog.py) → [policy](../src/autosense/policy.py) → [reports](../src/autosense/reports.py). Policy ceilings come from the catalog and validated risk links, never from a provider's claim of authority.

Each generation owns its model, SDK clients, deadline, observation and transport permit. Each actual HTTP handoff consumes one permit. The wrapper owns a newly constructed pool; a transport explicitly injected by a caller is **borrowed** and must be closed by that caller. SDK async and sync client teardown and the fallback transport close are attempted in reverse registration order. Closing the wrapper more than once does not close the pool twice. A teardown failure alone is INTERNAL; if another failure or cancellation is already propagating, preserve it and log only the resource label and exception type.

The pinned SDK constructs multiple client configurations. We share **one hostname-verifying TLS context per generation** across those configurations and the production HTTP transport, not across users or requests. No credential-bearing model, connection pool, counters, response metadata or permits are cached between runs. TLS key logging is incompatible with generation: unset `SSLKEYLOGFILE` rather than capturing provider traffic.

Authentication, model rejection, refusal, malformed output and permanent or ambiguous quota errors do not trigger another send. Transient transport failures, timeouts and recognized throttling may retry within the configured limit and remaining deadline, respecting Retry-After. The wire boundary rejects invalid metadata and blocked prompts before SDK coercion or diagnostic logging. The adapter still validates exact generated JSON and local semantics; an error never becomes an offline success. Replay verifies consistency, not authorship or scientific truth.

## Performance protocol

[The offline benchmark](../benchmarks/offline.py) prints median elapsed milliseconds and sample counts. It uses one unmeasured warmup per operation, fresh subprocesses for CLI help, a temporary output directory, complete validated fixtures and actual on-disk publication and replay by run ID. A catalog miss clears the bounded cache; a hit still reads package bytes and returns an isolated copy. ASGI timing excludes network transport. The mock-provider case constructs the installed LangChain and Google clients, parses a synthetic HTTP response and asserts one mock handoff. Constructor timing is a **subset**, not an additional duration. The separate HTTP transport benchmark creates and closes an unconnected pool including its default TLS setup. No external model call is made.

To compare revisions, use the same installed Python, dependency lock, machine, benchmark script and similar system load. Measure a prior checkout with the same harness, not a previously published latency from a different protocol. Keep benchmark timings out of mandatory CI thresholds: certificate stores, OS scheduling, antivirus and filesystems vary. CI instead checks deterministic properties such as cache hits without revalidation, TLS context ownership, send counts and close counts. These numbers do not predict Gemini generation latency.

**Final refinement measurement:** On the same Windows CPython 3.12 host, with separate source roots and the same locked dependencies, the Attempt 3 revision and candidate were run back to back with the harness above. Cold CLI help fell from 638 to 141 ms (no validation/provider imports on the help path), catalog miss from 2.84 to 2.10 ms, and three-task verification by ID from 19.56 to 15.86 ms. The verifier decodes the nested record directly from the report bytes; manifest/file relationships, exact rendering comparison and policy replay still run. The catalog reuses the package directory locator, not file contents; printable ASCII skips a redundant per-character category lookup, while Unicode validation and normalization still apply.

Not all medians improved: medical offline assessment was 2.37 → 2.45 ms, quantum rendering 1.46 → 1.51 ms and oversized ASGI rejection 0.86 → 1.04 ms. The mock SDK path was 340 → 333 ms, not a measurement of external Gemini latency. These observations are not CI thresholds.

### Concurrent offline assessments

Run `python -I benchmarks/asgi_load.py` from the project root with the development dependencies and the intended revision installed. For correctness rather than timing, run `python -m pytest -q tests/web/test_concurrent_load.py`.

Each width starts a fresh app, ten independent cookie jars and one untimed assessment. The harness then issues 100 unique offline refund requests in equal-sized bursts, rotating across sessions and waiting for each burst to finish. Session setup is excluded. Throughput counts **all responses**, including expected BUSY rejections above the unchanged 16-request admission limit. Client latencies include JSON decoding; p95 uses nearest rank. CPU is process time for the timed bursts, not memory or server-only CPU. This is single-process HTTPX ASGI transport, not a network test or a Gemini latency estimate.

Windows CPython 3.12, three alternating runs per revision, same harness and dependencies. Each timing column is the median of the three run statistics. Before = `632dc96`; after = read the installed application version once instead of on every assessment.

| Width | Requests | Created / BUSY / unexpected | All req/s before → after | Median ms before → after | p95 ms before → after | CPU ms before → after |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 100 | 100 / 0 / 0 | 363 → 422 | 2.61 → 2.21 | 3.73 → 3.12 | 266 → 234 |
| 10 | 100 | 100 / 0 / 0 | 439 → 550 | 20.68 → 14.98 | 24.14 → 26.38 | 234 → 188 |
| 25 | 100 | 64 / 36 / 0 | 468 → 581 | 40.14 → 27.82 | 82.08 → 72.46 | 219 → 172 |
| 50 | 100 | 32 / 68 / 0 | 964 → 1212 | 11.03 → 10.47 | 49.97 → 39.15 | 109 → 78 |

Outcomes matched on every run. At width 50 most requests were rejected, so its median primarily describes rejection latency. The width-10 tail did not improve. Neither these timings nor their differences are CI thresholds.
