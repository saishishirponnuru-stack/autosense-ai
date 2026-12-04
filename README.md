# AutoSense AI
**Making sense of automation.**

An AI can prepare a refund recommendation. That does not give it authority to release funds. AutoSense AI makes this distinction visible for the **SelfAttention Prompt Automation Challenge**: Gemini assesses feasibility, while deterministic rules evaluate risk, oversight and the permitted scope of a synthetic workflow.

## Run all three challenge tasks

**Python 3.12.x.** From the repository root, run `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a Linux shell. Using that interpreter:

```sh
python -m pip install --require-hashes -r requirements.txt
python -m pip install --no-deps .
python main.py --all --offline
python main.py --verify
```

No browser or API key is needed. **Offline** runs use labeled packaged examples, not newly generated answers. Each run creates `outputs/runs/<run-uuid>/` with a manifest and a JSON, Markdown and plain-text report for each successful task. The CLI prints the run ID. `--verify` checks the newest run; use `--verify --run-id UUID` to select one. Partial runs remain inspectable but do not verify as complete. Outside the checkout, use `python -m autosense` in place of `python main.py`. No arguments prints help without starting generation.

### Find a challenge answer

| Official question | Command and contract | What to inspect |
|---|---|---|
| Can medium-criticality e-commerce tasks be automated? What risks remain after mitigation? | `python main.py --task 1 --offline` · **CommerceDraft**, commerce-v3 | [Live answer](examples/live-selected/task-1-commerce.txt): classification and refund preparation, conditions, four hazards, proposed controls and separate financial approval. |
| Is high-criticality medical automation feasible **and safe**? Give five pros and five cons, risks and mitigations. | `python main.py --task 2 --offline` · **MedicalDraft**, medical-v1 | [Live answer](examples/live-selected/task-2-medical.txt): five advantages, five disadvantages, unsigned drafting and clinical review. Add `--scenario diagnostic-boundary` to inspect the autonomous-decision boundary. |
| Can quantum computing automate low-, medium- and high-criticality tasks? Compare it with AI. | `python main.py --task 3 --offline` · **QuantumDraft**, quantum-v5 | [Accepted live answer](examples/outputs/runs/8bdb4465-5db2-4e04-88c1-a083995705e4/task-3-quantum.txt): ticket routing, slot allocation and molecular research. Each tier has five AI and five quantum points: **15 matched pairs, 30 points**. No quantum algorithms are executed. |

The shortest code path for all three: [root entry point](main.py) → [shared service](src/autosense/service.py) → [task prompts](src/autosense/prompts.py) and [Gemini adapter](src/autosense/gemini.py) → [structured contracts](src/autosense/contracts.py), [semantic checks](src/autosense/catalog.py) and [policy](src/autosense/policy.py). [Domain and rendered-count tests](tests/test_phase3.py) check the outputs; [transport tests](tests/test_provider.py) exercise the actual adapter with controlled responses.

### Genuine live execution

Set `GOOGLE_API_KEY` or `GEMINI_API_KEY` **privately in the process environment** and run `python main.py --all --live`. To request just one task, replace `--all` with `--task 1`, `2` or `3`. The tested default is `gemini-3.6-flash`; access and charges depend on your provider account. For local source/editable installs, [.env.example](.env.example) documents optional settings. A configuration, provider or validation failure is reported, never replaced by an offline success.

## How decisions are made

```mermaid
flowchart LR
    Entry["CLI or local web app"] --> Service["Shared assessment service"]
    Catalog["Synthetic cases and curated evidence"] --> Service
    Service --> Live["Versioned prompt → LangChain → Gemini"]
    Service --> Offline["Explicit offline fixture"]
    Live --> Checks["Schema and semantic validation"]
    Offline --> Checks
    Checks --> Policy["Risk classification and policy rules"]
    Catalog --> Policy
    Lab["Scenario Lab: hypothetical controls"] --> Policy
    Policy --> Record["Scoped decision, residual risks and rule trace"]
    Record --> Reports["JSON · Markdown · text"]
    Reports --> Replay["Verify artifacts and replay policy"]
```

The [quantum wire representation](src/autosense/quantum_wire.py) asks Gemini for analytical content in named comparison slots. The application assembles their fixed axes and validates the complete local contract. The [simulator](src/autosense/simulation.py) evaluates a replacement set of safeguards against the same rules without calling Gemini or modifying the original record.

## Try the local application

```sh
python -m pip install --require-hashes -r requirements/web.lock
python -m autosense.web
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/). If it is occupied, reuse an existing AutoSense instance or set `AUTOSENSE_PORT` to an unused port before launching. The optional FastAPI/Jinja app has four destinations: Overview, Assessment Studio, Scenario Lab and Diagnostics.

![AutoSense AI overview with entry points for the three challenge workflows](docs/assets/overview-light.png)

**Try the duplicate-refund case:** In Studio choose Commerce → Offline example → Run assessment. Open **Simulate safeguards** and enable **Idempotency**. Duplicate-payment exposure moves from *open* to *reduced*. Approval remains mandatory: detecting a repeated event and authorizing a transfer are different jobs.

![Scenario Lab showing reduced duplicate-payment exposure while financial approval remains required](docs/assets/lab-comparison.png)

## Evidence, testing and limits

The [example collection](examples/README.md) contains a complete offline suite, authentic live evidence from **separate executions**, and a replayable policy-only comparison. [Recording script and submission descriptions](docs/release/DEMONSTRATION.md). See the [completed assessment view](docs/assets/commerce-report.png).

```sh
python -m pip install --require-hashes -r requirements/dev.lock
python -m pytest -q --cov
```

The Phase 6 candidate passed **157 offline tests** on Windows and Ubuntu under WSL2. Measured Windows coverage: **94.10% statements, 86.58% branches, 96.00% core statements**. The [CI definition](.github/workflows/checks.yml) targets Windows and Ubuntu; local results are not a hosted Actions result.

**Trust boundary:** Closed synthetic inputs, server-side credentials, bounded provider attempts, strict validation, scoped sessions and deterministic policy keep generated recommendations separate from authorization. No real payments, patient care or external actions are performed. References are checked against a curated registry, not independently proven for every generated claim. Verification checks consistency and replays policy; it is not a signature, a scientific benchmark or clinical approval.

**Repository map:** [src/autosense](src/autosense/) contains the generation, validation, policy and reporting code; [data](src/autosense/data/) contains packaged scenarios, evidence and fixtures; [web](src/autosense/web/) is optional. [Tests](tests/) and [hash-pinned locks](requirements/) are directly accessible. No ZIP extraction is required.
