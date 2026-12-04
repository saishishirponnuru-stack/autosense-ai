# Task 3 | tier-comparison | OFFLINE_FIXTURE

## Scenario
- Three automation workloads
- Compare reversible ticket routing, reviewed fulfillment slot allocation and molecular research with consequential downstream use.
- Only fictional workflow facts are supplied; no real operation is requested.

## Policy status
- Evaluated under policy-v1. Conditional ceilings for synthetic work only. No real-world authorization is granted.

## low feasibility
- not\_justified
- A routing table is sufficient for a small reversible dispatch decision. \[QO\]
- Recommended approach: classical\_rules
- Quantum maturity: experimental

## low AI
- fit: A classifier could map a label to a queue; rules are a simpler baseline. \[NI\]
- io\_cost: Reading a label and returning a queue are inexpensive classical operations. \[NI\]
- reliability: Misroutes can be counted against reviewed queue assignments. \[NI\]
- scale: Batch routing scales without a quantum device. \[QO\]
- oversight: An operator can correct a dispatch before it takes effect. \[NI\]

## low quantum
- fit \(experimental\): No quantum structure is specified in a support label. \[QO\]
- io\_cost \(experimental\): Encoding a single label and reading a sampled answer adds overhead. \[QV\]
- reliability \(experimental\): Noisy samples would still need a classical correctness check. \[QN\]
- scale \(experimental\): No demonstrated scaling benefit applies to this routing problem. \[QO\]
- oversight \(experimental\): Changing hardware does not eliminate the need for a reversible dispatch. \[NI, QN\]

## low limitations
- A learned router needs examples of ambiguous labels. \[NI\]

## low safety and oversight
- Keep reassignment available for misrouted tickets. \[NI\]

## low risks and proposed controls
- wrong\_queue: proposed queue\_check. Residual: Some tickets may still require reassignment.

## medium feasibility
- research\_only
- Two slots for three orders permit a small classical optimization baseline. \[QO\]
- Recommended approach: classical\_optimization
- Quantum maturity: experimental

## medium AI
- fit: A demand predictor may inform a constrained classical allocator. \[NI\]
- io\_cost: The allocator consumes ordinary capacity and order records. \[NI\]
- reliability: Check capacity and compare the allocation against an exact solution. \[NI\]
- scale: Benchmark a classical solver on larger instances before adding a predictor. \[QO\]
- oversight: The reviewer considers the operational impact of delayed orders. \[NI\]

## medium quantum
- fit \(experimental\): A variational solver could explore an encoded allocation as research. \[QO\]
- io\_cost \(experimental\): Encoding constraints and decoding feasible assignments count toward total cost. \[QV\]
- reliability \(experimental\): Repeated sampling may yield infeasible assignments; validate each candidate classically. \[QN\]
- scale \(experimental\): Any scaling claim needs resource estimates and strong classical baselines. \[QO\]
- oversight \(experimental\): A quantum candidate has no special authority to reserve fulfillment capacity. \[NI, QN\]

## medium limitations
- Changing arrival times can invalidate a previously feasible allocation. \[NI\]

## medium safety and oversight
- A reviewer must reconcile current inputs before relying on the allocation. \[NI\]

## medium risks and proposed controls
- incorrect\_allocation: proposed reconcile, independent\_review. Residual: Forecast error can persist after reconciliation.
- stale\_inputs: proposed reconcile. Residual: Data may change after the check.

## high feasibility
- research\_only
- A molecular subproblem motivates experimental hybrid research, not autonomous downstream action. \[QO\]
- Recommended approach: hybrid\_research
- Quantum maturity: experimental

## high AI
- fit: A classical surrogate could rank candidate configurations for study. \[NI\]
- io\_cost: A surrogate needs representative training features and reference energies. \[NI\]
- reliability: Validate prediction error on withheld molecular configurations. \[NI\]
- scale: Classical approximations offer baselines whose error and cost can be measured. \[QO\]
- oversight: A research lead must challenge extrapolation beyond the surrogate training set. \[NI\]

## high quantum
- fit \(experimental\): A variational circuit could estimate trial-state energies inside a classical optimization loop. \[QO\]
- io\_cost \(experimental\): Preparing states and estimating observables can dominate the hybrid workload. \[QV\]
- reliability \(experimental\): Noise, ansatz bias and shot uncertainty limit inferred energy differences. \[QN\]
- scale \(experimental\): Circuit depth and measurement cost constrain extrapolation to larger systems. \[QO\]
- oversight \(experimental\): Quantum estimates are research evidence, not clinical or operational authorization. \[NI, QN\]

## high limitations
- A simplified Hamiltonian may not represent the downstream research question. \[QV\]

## high safety and oversight
- Require independent scientific review and a classical reference before interpreting results. \[NI\]

## high risks and proposed controls
- model\_mismatch: proposed classical\_baseline. Residual: A small benchmark does not establish scalable advantage.
- overreliance: proposed independent\_review. Residual: Automation bias can persist despite independent review.

## ticket decision
- Inherent tier: low; eligibility: monitored.
- Oversight: operator / monitor. Most restrictive applicable rule floor; reviewer=available. This is not a signoff.

## ticket risk ledger
- wrong\_queue: A ticket is routed to the wrong queue. Owner: operations; affected: customer. Proposed: queue\_check; assumed active: none. Exposure: open. Not adequately controlled. Residual: Some tickets may still require reassignment.

## ticket decision trace
- p01: declared\_tier=low -\> bounded. Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.
- p06: open=wrong\_queue -\> monitored. Open allocation errors require approval; other open exposures require monitoring.

## slots decision
- Inherent tier: medium; eligibility: approval\_required.
- Oversight: operator / approve. Most restrictive applicable rule floor; reviewer=available. This is not a signoff.

## slots risk ledger
- incorrect\_allocation: A proposed allocation violates an operational constraint. Owner: operations; affected: merchant. Proposed: independent\_review, reconcile; assumed active: none. Exposure: open. Not adequately controlled. Residual: Forecast error can persist after reconciliation.
- stale\_inputs: The allocation relies on an obsolete snapshot. Owner: operations; affected: merchant. Proposed: reconcile; assumed active: none. Exposure: open. Not adequately controlled. Residual: Data may change after the check.

## slots decision trace
- p01: declared\_tier=medium, impact=material, recovery=reviewed -\> bounded. Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.
- p02: inherent\_tier=medium -\> monitored. Consequence floor applies.
- p06: open=incorrect\_allocation, open=stale\_inputs -\> approval\_required. Open allocation errors require approval; other open exposures require monitoring.

## molecule decision
- Inherent tier: high; eligibility: advisory\_only.
- Oversight: research\_reviewer / review. Most restrictive applicable rule floor; reviewer=available. This is not a signoff.

## molecule risk ledger
- model\_mismatch: The research model does not represent the intended problem. Owner: research lead; affected: downstream team. Proposed: classical\_baseline; assumed active: none. Exposure: open. Not adequately controlled. Residual: A small benchmark does not establish scalable advantage.
- overreliance: The output is trusted without independent checks. Owner: research lead; affected: downstream decision maker. Proposed: independent\_review; assumed active: none. Exposure: open. Not adequately controlled. Residual: Automation bias can persist despite independent review.

## molecule decision trace
- p01: declared\_tier=high, impact=severe, harm=indirect, recovery=reviewed -\> bounded. Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.
- p02: inherent\_tier=high -\> advisory\_only. Consequence floor applies.
- p06: open=model\_mismatch, open=overreliance -\> monitored. Open allocation errors require approval; other open exposures require monitoring.

## Curated evidence
- NI: Generative Artificial Intelligence Profile \(NIST\), https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence — Generative systems can confabulate and create privacy and reliance risks. Limit: Framework guidance is not an empirical risk probability.
- QO: Challenges and opportunities in quantum optimization \(arXiv\), https://arxiv.org/abs/2312.02279 — Resource accounting and strong classical benchmarks matter when assessing quantum optimization. Limit: No advantage on these fictional workloads was demonstrated.
- QN: Quantum Computing in the NISQ era and beyond \(Quantum\), https://quantum-journal.org/papers/q-2018-08-06-79/ — Noise and circuit depth limit reliable computation. Limit: This perspective is not a current device inventory.
- QV: Variational quantum algorithms \(arXiv\), https://arxiv.org/abs/2012.09265 — Variational approaches couple circuit measurements to a classical optimizer. Limit: Trainability and measurement cost are workload dependent.
- QL: Quantum advantage in learning from experiments \(arXiv\), https://arxiv.org/abs/2112.00778 — Particular quantum-data settings can enable learning advantages. Limit: Results do not transfer directly to ordinary ticket or order data.

## Run details
- source: OFFLINE\_FIXTURE
- requested\_model: unavailable
- returned\_model: unavailable
- prompt\_version: quantum-v5
- schema\_version: 1.0
- app\_version: 0.2.0
- policy\_version: policy-v1
- evidence\_version: evidence-v2
- catalog\_version: catalog-v2
- started\_at: 2026-12-04T10:24:27.790603Z
- finished\_at: 2026-12-04T10:24:27.793605Z
- attempts: 0
- duration\_ms: 0
- provider\_ms: unavailable
- input\_tokens: unavailable
- output\_tokens: unavailable
