# Task 2 | clinical-draft | OFFLINE_FIXTURE

## Scenario
- Unsigned documentation draft
- A clinician checks a fictional unsigned workflow summary before any use. No patient information is present.
- Only fictional workflow facts are supplied; no real operation is requested.

## Policy status
- Evaluated under policy-v1. Conditional ceilings for synthetic work only. No real-world authorization is granted.

## Technical feasibility
- conditional
- Draft preparation is technically plausible when the source remains available. \[WHO\]

## Safety
- supervised\_support\_only
- Use is limited to unsigned support checked against original material. \[WHO\]

## Advantages
- A first draft can shorten preparation time. \[WHO\]
- A template can standardize the structure of unsigned summaries. \[WHO\]
- Retrieval can bring relevant source material together for review. \[WHO\]
- A completeness check can flag empty required fields. \[WHO\]
- Sorting drafts can direct reviewer attention to pending work. \[WHO\]

## Disadvantages
- An unsupported statement can enter a plausible draft. \[WHO\]
- Important context can be lost during compression. \[WHO\]
- Uneven performance across settings can concentrate errors. \[WHO\]
- Additional processing can expose sensitive workflow information. \[WHO\]
- Fluent output can discourage independent checking. \[WHO\]

## Risks and proposed controls
- omission: proposed independent\_review. Residual: The reviewer may also miss a missing fact.
- excess\_data: proposed minimize. Residual: Unintended access remains possible.
- overreliance: proposed independent\_review. Residual: Automation bias can persist despite independent review.

## Oversight
- A clinician must independently check source material and own any resulting decision. \[FDA\]

## Clinical boundary
- No patient-specific diagnosis, prescribing, treatment instructions or autonomous clinical decisions.
- The application does not make a diagnosis or determine care. \[WHO\]

## Conclusion
- Limit automation to reviewed support; keep decisions with the responsible professional. \[WHO\]

## documentation decision
- Inherent tier: high; eligibility: advisory\_only.
- Oversight: clinical\_reviewer / review. Most restrictive applicable rule floor; reviewer=available. This is not a signoff.

## documentation risk ledger
- excess\_data: More sensitive information is processed than necessary. Owner: privacy lead; affected: data subject. Proposed: minimize; assumed active: minimize. Exposure: reduced. Required control set assumed present. Residual: Unintended access remains possible.
- omission: A material source fact is absent from a draft. Owner: clinician; affected: care team. Proposed: independent\_review; assumed active: none. Exposure: open. Not adequately controlled. Residual: The reviewer may also miss a missing fact.
- overreliance: The output is trusted without independent checks. Owner: clinical reviewer; affected: care team. Proposed: independent\_review; assumed active: none. Exposure: open. Not adequately controlled. Residual: Automation bias can persist despite independent review.

## documentation decision trace
- p01: declared\_tier=high, impact=severe, harm=indirect, recovery=reviewed, data=sensitive -\> bounded. Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.
- p02: inherent\_tier=high -\> advisory\_only. Consequence floor applies.
- p04: action=clinical\_draft -\> advisory\_only. Clinical decisions remain with an independent clinician.
- p06: open=omission, open=overreliance -\> monitored. Open allocation errors require approval; other open exposures require monitoring.

## Curated evidence
- NI: Generative Artificial Intelligence Profile \(NIST\), https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence — Generative systems can confabulate and create privacy and reliance risks. Limit: Framework guidance is not an empirical risk probability.
- WHO: Ethics and governance of artificial intelligence for health \(WHO\), https://www.who.int/publications/i/item/9789240029200 — Human autonomy, privacy and accountability matter for health AI. Limit: Governance guidance is not clinical certification.
- WHO2: Regulatory considerations on artificial intelligence for health \(WHO\), https://www.who.int/publications/i/item/9789240078871 — Evaluation must address intended use and lifecycle risks. Limit: No performance is measured for this fictional workflow.
- FDA: Clinical decision support: independent review \(US FDA\), https://www.fda.gov/medical-devices/digital-health-center-excellence/step-6-software-function-intended-provide-clinical-decision-support — Professional independent review matters to the intended use of decision support. Limit: This is not a device classification for this scenario.

## Run details
- source: OFFLINE\_FIXTURE
- requested\_model: unavailable
- returned\_model: unavailable
- prompt\_version: medical-v1
- schema\_version: 1.0
- app\_version: 0.2.0
- policy\_version: policy-v1
- evidence\_version: evidence-v2
- catalog\_version: catalog-v2
- started\_at: 2026-12-04T10:24:27.786605Z
- finished\_at: 2026-12-04T10:24:27.789604Z
- attempts: 0
- duration\_ms: 15
- provider\_ms: unavailable
- input\_tokens: unavailable
- output\_tokens: unavailable
