# Read and verify the examples

These are selected synthetic records, not instructions for moving money, treating patients or running a quantum experiment. The files are ordinary UTF-8 text. Read the `.txt` first; JSON retains typed values, provenance, actual timing and token fields.

- **OFFLINE_FIXTURE:** [three-task run](outputs/runs/94d8a941-4da4-4b24-ba79-abbeb8d11a37/manifest.json). All nine reports and the original manifest. No provider sends. Prompt labels: commerce-v3, medical-v1 and quantum-v5; policy-v1. A prompt label on a fixture does **not** mean the model was invoked.
- **LIVE_GEMINI:** [Commerce](live-selected/task-1-commerce.txt) and [Healthcare](live-selected/task-2-medical.txt) are byte-for-byte text reports from integrated run `95cd5e8c-47d1-414b-9452-654c0d12e42c` (commerce-v3, medical-v1, policy-v1). Its [original source manifest](live-selected/manifest.json) also describes quantum-v3. That answer passed schema and replay but overstated workload performance. We deliberately do not present it as the accepted quantum answer. Only the two selected reports accompany this manifest here; this directory is **not** a complete replayable suite.
- **LIVE_GEMINI:** [accepted quantum-v5](outputs/runs/8bdb4465-5db2-4e04-88c1-a083995705e4/task-3-quantum.txt), from a [separately verified single-task run](outputs/runs/8bdb4465-5db2-4e04-88c1-a083995705e4/manifest.json), policy-v1. All three formats are present. All selected live answers requested and returned `gemini-3.6-flash`. They are saved evidence, not fresh calls or one combined final-version run.
- **POLICY_ONLY:** [refund comparison](simulation/refund-idempotency.txt), policy-v1. A catalog baseline against a hypothetical replacement control set. No model or prompt; zero sends. The duplicate-payment risk is reduced while the financial approver's duty remains.

## Verification without a key

With the project installed, **start at the repository root**:

```sh
cd examples
python -m autosense --verify --run-id 94d8a941-4da4-4b24-ba79-abbeb8d11a37
python -m autosense --verify --run-id 8bdb4465-5db2-4e04-88c1-a083995705e4
```

From that same directory, replay the comparison and check the selected live text against its recorded digests:

```sh
python -c "import json; from pathlib import Path; from autosense.contracts import SimulationRecord; from autosense.simulation import replay_comparison; from autosense.reports import render_comparison; p=Path('simulation/refund-idempotency.json'); r=SimulationRecord.model_validate_json(json.dumps(json.loads(p.read_bytes())['record'])); replay_comparison(r); assert all(p.with_suffix('.'+k).read_bytes()==v for k,v in render_comparison(r).items()); print('Comparison replay and all three renderings passed')"
python -c "import hashlib,json; from pathlib import Path; p=Path('live-selected'); m=json.loads((p/'manifest.json').read_bytes()); files=[(n,h) for o in m['outcomes'] if o['task'] in (1,2) for n,h in o['files'].items() if n.endswith('.txt')]; assert len(files)==2 and all(hashlib.sha256((p/n).read_bytes()).hexdigest()==h for n,h in files); print('Both selected live text digests match')"
cd ..
```

Run new assessments from the repository root, not inside this collection. Verification establishes file and policy consistency, **not cryptographic authenticity, scientific truth or professional signoff**.
