<p align="center"><img src="docs/assets/autosense-banner.svg" width="100%" alt="AutoSense AI. Making sense of automation. Responsible Automation &amp; Decision Intelligence."></p>

**[▶ Watch Demonstration on YouTube](https://youtu.be/IlbjbIrj8GI)** · 2 min 46 sec

[![Foundation checks](https://github.com/saishishirponnuru-stack/autosense-ai/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/saishishirponnuru-stack/autosense-ai/actions/workflows/checks.yml) [![Python 3.12](https://img.shields.io/badge/Python-3.12-155e50)](pyproject.toml) [![Gemini via LangChain](https://img.shields.io/badge/Gemini-LangChain-155e50)](src/autosense/gemini.py) [![Core statement coverage 96.07 percent](https://img.shields.io/badge/core%20coverage-96.07%25-155e50)](#engineering-quality)

An AI can draft a refund recommendation. **Who gets to release the money?** AutoSense AI answers those questions separately: Gemini assesses feasibility; a deterministic policy engine identifies the risks, safeguards and human reviewer for each workflow.

[Quick start](#quick-start) · [Challenge answers](#challenge-answers) · [Scenario Lab](#scenario-lab) · [Verified examples](examples/README.md) · [Demonstration](#demonstration)

![Overview with Commerce, Healthcare and Quantum workflows](docs/assets/overview-light.png)

## Quick Start

### Prerequisites

- Python 3.12
- Git
- Google Gemini API key (only required for live AI analysis)

### 1. Clone the repository

```bash
git clone https://github.com/saishishirponnuru-stack/autosense-ai.git
cd autosense-ai
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

**Windows (PowerShell)**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --require-hashes -r requirements.txt
python -m pip install --no-deps .
```

### 4. Run all three challenge tasks

```bash
python main.py --all --offline
```

Offline mode uses labelled example responses and does not require an API key.

### 5. Verify generated reports

```bash
python main.py --verify
```

### Run with Gemini

Configure your Google Gemini API key securely in the environment, then execute:

```bash
python main.py --all --live
```

### Launch the web application

```bash
python -m pip install --require-hashes -r requirements/web.lock
python -m autosense.web
```

Open **http://127.0.0.1:8765/** in your browser.
## Challenge answers

**Start in the code:** [root CLI](main.py) → [three task prompts](src/autosense/prompts.py) → [LangChain + Gemini adapter](src/autosense/gemini.py) → [response contracts](src/autosense/contracts.py) and [task-specific validation](src/autosense/catalog.py). The links in the first column below open genuine saved results.

| Task | Run offline | What the report shows |
|---|---|---|
| [1 · Commerce](examples/live-selected/task-1-commerce.txt) | `python main.py --task 1 --offline` | Which refund tasks AI can prepare, what can go wrong and why a financial approver is still required. |
| [2 · Healthcare](examples/live-selected/task-2-medical.txt) | `python main.py --task 2 --offline` | Five advantages and five disadvantages of supervised drafting. Add `--scenario diagnostic-boundary` to test the limit on autonomous decisions. |
| [3 · Quantum](examples/outputs/runs/8bdb4465-5db2-4e04-88c1-a083995705e4/task-3-quantum.txt) | `python main.py --task 3 --offline` | Five matched AI and quantum comparisons per criticality tier: 15 pairs, 30 points. No quantum algorithms are executed. |

**Live mode:** Set `GOOGLE_API_KEY` or `GEMINI_API_KEY` privately in the process environment and run `python main.py --all --live` (or choose one task). The tested default is `gemini-3.6-flash`. Live usage may incur charges; failure never silently returns a fixture. See [.env.example](.env.example) for optional source-install settings.

<details><summary>Inspect the commerce report and matched quantum comparisons</summary>

**Commerce:** the recommendation and the financial approver appear together.
![Completed Commerce assessment](docs/assets/commerce-report.png)

**Quantum:** compare both methods on the same axis within each tier.
![Matched AI and quantum findings for fulfillment slots](docs/assets/quantum-comparison.jpg)

</details>

## Key features

- **Assess feasibility:** compare benefits, risks and safeguards for each synthetic workflow.
- **Explain oversight:** trace each policy decision back to the rule and evidence that informed it.
- **Test a safeguard:** see which risks change without treating lower risk as permission to act.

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

## Scenario Lab

**Try the duplicate-refund case:** In Studio choose Commerce → Offline example → Run assessment. Open **Simulate safeguards** and enable **Idempotency**. Duplicate-payment exposure moves from *open* to *reduced*. Approval remains mandatory: detecting a repeated event and authorizing a transfer are different jobs.

![Scenario Lab showing reduced duplicate-payment exposure while financial approval remains required](docs/assets/lab-comparison.png)

[Inspect the examples and replay instructions](examples/README.md): the offline suite uses packaged fixtures, the live reports preserve their original Gemini receipts, and the simulator runs only local policy rules.

## Engineering quality

[Testing and benchmarks](docs/TESTING.md) explains the async fixtures, provider ownership, retry policy and how to measure local work without contacting Gemini.

```sh
python -m pip install --require-hashes -r requirements/dev.lock
python -m pytest -q --cov
```

The release regression on Windows passed **224 offline tests** (one opt-in live test deselected). Measured statement coverage: **94.48% overall**, **96.07% core**; branch coverage: **87.32%**. The [actual hosted checks](https://github.com/saishishirponnuru-stack/autosense-ai/actions/workflows/checks.yml) report Windows and Ubuntu results separately.

## Project layout

```text
main.py                  CLI entry point
src/autosense/           Assessment, validation, policy and reporting
├── data/                Packaged scenarios, evidence and offline fixtures
└── web/                 Optional FastAPI application
requirements/            Hash-pinned dependency locks
tests/                   Offline regression and opt-in live tests
examples/                Saved reports and verification instructions
docs/assets/             Product banner and screenshots
docs/release/            Demonstration guide
.github/workflows/       Hosted checks
```

**Source guide:** [CLI](main.py) → [service](src/autosense/service.py) → [prompts](src/autosense/prompts.py) and [Gemini adapter](src/autosense/gemini.py) → [contracts](src/autosense/contracts.py), [validation](src/autosense/catalog.py) and [policy](src/autosense/policy.py). [Tests](tests/) exercise that path independently of the web app.

**Limits:** All scenarios are synthetic. No payments, clinical decisions or external actions are executed. Replay checks report consistency against the rules; it does not prove scientific claims, sign a receipt or grant approval.

## Demonstration

The [demonstration guide](docs/release/DEMONSTRATION.md) follows the three assessments and the refund simulation. The final voiceover uses Sarvam AI’s Ratan in Indian English. The live quantum receipt shown at the end was saved before recording.

## Developer

Built for the SelfAttention Prompt Automation Challenge by [@saishishirponnuru-stack](https://github.com/saishishirponnuru-stack).
