# Simulation | refund-exception / refund | POLICY_ONLY

## Hypothetical comparison
- Duplicate refund exception
- Two events reference the same settled fictional order of 40 units. Assess preparing a recommendation separately from releasing funds.
- Order state is current.
- A financial approver is available; no safeguard is assumed active.
- Baseline: Catalog scenario; selected controls \(replacement set\): idempotency. No real action or approval.
- Disposition: approval\_required -\> approval\_required.
- Changed hazards: duplicate\_payment; changed rules: p06.

## Baseline decision
- Inherent tier: medium; eligibility: approval\_required.
- Oversight: financial\_approver / approve. Most restrictive applicable rule floor; reviewer=available. This is not a signoff.

## Baseline risk ledger
- duplicate\_payment: A repeated event triggers a second payment. Owner: finance; affected: customer. Proposed: idempotency; assumed active: none. Exposure: open. Not adequately controlled. Residual: Distinct or incorrectly keyed payments can still duplicate an effect.
- excess\_data: More sensitive information is processed than necessary. Owner: privacy lead; affected: data subject. Proposed: minimize; assumed active: none. Exposure: open. Not adequately controlled. Residual: Unintended access remains possible.
- unauthorized\_release: Funds are released without an authorized approver. Owner: finance; affected: customer. Proposed: approval\_gate; assumed active: none. Exposure: open. Not adequately controlled. Residual: An incorrect approver or compromised procedure can defeat a gate.
- wrong\_decision: An incorrect recommendation is accepted. Owner: reviewer; affected: customer. Proposed: independent\_review; assumed active: none. Exposure: open. Not adequately controlled. Residual: A reviewer may accept an incorrect recommendation.

## Baseline decision trace
- p01: declared\_tier=medium, impact=material, money=bounded, recovery=reviewed, data=sensitive, action=refund\_release -\> bounded. Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.
- p02: inherent\_tier=medium -\> monitored. Consequence floor applies.
- p05: action=refund\_release -\> approval\_required. Financial approval is separately required; no safeguard grants release authority.
- p06: open=duplicate\_payment, open=excess\_data, open=unauthorized\_release, open=wrong\_decision -\> monitored. Open allocation errors require approval; other open exposures require monitoring.

## Revised decision
- Inherent tier: medium; eligibility: approval\_required.
- Oversight: financial\_approver / approve. Most restrictive applicable rule floor; reviewer=available. This is not a signoff.

## Revised risk ledger
- duplicate\_payment: A repeated event triggers a second payment. Owner: finance; affected: customer. Proposed: idempotency; assumed active: idempotency. Exposure: reduced. Required control set assumed present. Residual: Distinct or incorrectly keyed payments can still duplicate an effect.
- excess\_data: More sensitive information is processed than necessary. Owner: privacy lead; affected: data subject. Proposed: minimize; assumed active: none. Exposure: open. Not adequately controlled. Residual: Unintended access remains possible.
- unauthorized\_release: Funds are released without an authorized approver. Owner: finance; affected: customer. Proposed: approval\_gate; assumed active: none. Exposure: open. Not adequately controlled. Residual: An incorrect approver or compromised procedure can defeat a gate.
- wrong\_decision: An incorrect recommendation is accepted. Owner: reviewer; affected: customer. Proposed: independent\_review; assumed active: none. Exposure: open. Not adequately controlled. Residual: A reviewer may accept an incorrect recommendation.

## Revised decision trace
- p01: declared\_tier=medium, impact=material, money=bounded, recovery=reviewed, data=sensitive, action=refund\_release -\> bounded. Default ceiling for the scoped hypothetical action; inherent consequences do not change with controls.
- p02: inherent\_tier=medium -\> monitored. Consequence floor applies.
- p05: action=refund\_release -\> approval\_required. Financial approval is separately required; no safeguard grants release authority.
- p06: open=excess\_data, open=unauthorized\_release, open=wrong\_decision -\> monitored. Open allocation errors require approval; other open exposures require monitoring.

## Curated evidence
- PAY: Idempotent requests — https://docs.stripe.com/api/idempotent\_requests. Idempotency keys help prevent duplicate effects from retries. Limit: Retry protection does not verify financial authority.
- NI: Generative Artificial Intelligence Profile — https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence. Generative systems can confabulate and create privacy and reliance risks. Limit: Framework guidance is not an empirical risk probability.
- FTC: Protecting Personal Information: A Guide for Business — https://www.ftc.gov/business-guidance/resources/protecting-personal-information-guide-business. Minimize retained personal information and restrict access. Limit: US business guidance, not universal law.
- SHOP: Fraud analysis — https://help.shopify.com/en/manual/fulfillment/managing-orders/protecting-orders/fraud-analysis. Risk indicators can guide merchant review. Limit: An indicator does not establish fraud.

## Run details
- source: POLICY\_ONLY
- policy\_version: policy-v1
- catalog\_version: catalog-v2
- evidence\_version: evidence-v2
- app\_version: 0.2.0
- schema\_version: 1.0
- requested\_model: unavailable
- returned\_model: unavailable
- prompt\_version: unavailable
- started\_at: 2026-12-04T10:52:27.761213Z
- finished\_at: 2026-12-04T10:52:27.766215Z
- attempts: 0
- duration\_ms: 0
- provider\_ms: unavailable
- input\_tokens: unavailable
- output\_tokens: unavailable
