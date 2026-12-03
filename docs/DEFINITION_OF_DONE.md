# Definition of Done

A task is Done only when all applicable conditions are satisfied.

## Advisory plan
- Material development has a current repository-backed Sigma Development Advisory Plan or equivalent approved work plan.
- The plan records relevant expert recommendations, facts/assumptions/proposals, dependencies/gates, risks, phased delivery, ordered backlog/pull plan, acceptance criteria and exact next actions.
- Material unresolved expert disagreement or evidence gaps are not silently omitted.

## Broken-product rescue
- A confirmed defect/regression is not Done while the Support Desk incident is ACTIVE, PARTIALLY REPAIRED, verification-pending or externally blocked.
- The defect was reproduced or the inability to reproduce is explicitly evidenced.
- Root cause and failed repair hypotheses are retained.
- Regression coverage is added where practical.
- Applicable exact-head build/test/security evidence passes.
- Applicable deployed preview/staging user journey has been retested by Sigma Full User Tester.
- The incident has the final state **FIXED / VERIFIED**.
- If an external gate remains, the item stays open and records the exact gated action plus safe work that can continue.

## Algorithmic engineering
- Applicable material software/technical work has a current Sigma Algorithmic Solution Report or equivalent evidence.
- The problem, constraints, invariants and measurable acceptance criteria are explicit.
- Competing candidates were considered where a meaningful design choice existed.
- The selected solution satisfies correctness and mandatory security hard gates.
- Tests/benchmarks claimed in the decision are reproducible and tied to the exact candidate.
- Relevant edge/property/fuzz/concurrency/recovery/performance evidence exists where applicable.
- An independent Solution Judge reviewed the engineering selection.
- Rejected alternatives and unresolved uncertainty are recorded rather than hidden.

## Functional
- Acceptance criteria are met.
- Primary and failure paths behave correctly.
- No required feature is represented only by a placeholder or fake success state.

## Code quality
- Build/type check passes.
- Lint/static checks pass where configured.
- Code follows existing project architecture unless an approved architecture change is documented.

## Tests
- Relevant automated tests pass.
- New logic has appropriate coverage.
- Critical flows receive integration/e2e coverage where practical.
- Manual smoke test is documented for UI/device behaviour not covered automatically.

## Security
- The applicable Sigma Cybersecurity Division control matrix is completed against the exact commit/environment.
- Authorization is enforced and hostile negative paths are tested where material.
- Tenant/organisation isolation is verified with direct cross-boundary tests where applicable.
- Database/RLS/storage isolation is verified where applicable.
- No secret or sensitive-data leakage is known; secret scanning is evidenced where supported.
- Dependencies/supply-chain and external integrations have security evidence.
- Infrastructure/container/network/edge controls are reviewed where applicable.
- API/webhook/mobile/session/replay controls are tested where applicable.
- AI/agent prompt-tool injection, authority and data-exfiltration boundaries are tested where applicable.
- Backup/restore/recovery controls are evidenced for persistent critical data.
- No BLOCKER, CRITICAL or HIGH security finding remains open unless an explicit owner/risk-owner exception is recorded where policy permits.
- No required security control is left NOT VERIFIED.
- The independent Sigma Security Gatekeeper has issued PASS or PASS WITH RECORDED NON-BLOCKING FINDINGS.

## Data
- Schema changes are migrated safely.
- Data migration and rollback/recovery implications are documented.
- Financial/audit records retain required integrity.

## Regulatory compliance and AI governance
For every material development and release:
- SOC 2 Trust Services Criteria and ISO/IEC 27001:2022 assurance are mandatory baseline controls. Evidence for inherited/shared controls must be scoped and independently reviewed; no mandatory assurance record may be waived as not applicable.
- Product compliance is evaluated against all applicable laws in its actual operating markets. Certification and attestation are separate independent external activities, not implied by a product release.
- Product/jurisdiction data and AI inventories are current, including roles and intended uses.
- Applicable UK/EU rules and sector-specific requirements have been assessed rather than guessed; EU AI Act high-risk classification is separate from internal business priority.
- Privacy/data flows, lawful bases, DPIA decisions, vendor/processor due diligence and data subject rights are documented where relevant.
- AI transparency/synthetic-media notices, children's privacy, regulated financial/health/education/legal uses and autonomous-tool controls are assessed where relevant.
- Required `compliance/PRODUCT_COMPLIANCE.json` control evidence is independently reviewed, approved and tied to the relevant release; fail-closed gate passes in the product CI after onboarding.
- No pending, unknown or prohibited assessment is presented as compliant. Release and certification claims require real evidence, legal review and any required independent audit.
- See `docs/compliance/README.md` and `scripts/compliance_gate.py`. A green structural validator is **not** a legal sign-off.

## UX
- Loading, empty, error and success states exist.
- Responsive/mobile behaviour is checked for user-facing web apps.
- Accessibility basics are not knowingly regressed.

## Operations
- Environment variable names are documented.
- Deployment notes are updated if required.
- Observability/logging is sufficient for the changed flow.

## Project control
- Issue/PR reflects actual state.
- `PROJECT_STATUS.md` is updated.
- Remaining work is explicitly recorded rather than hidden in chat or memory.


## Sigma real-user certification
For every user-facing web application or user-facing web change:
- Sigma User Tester has exercised the deployed build through a real browser.
- All applicable critical journeys and user roles are covered end-to-end.
- Responsive/mobile behaviour and applicable Chromium/Firefox/WebKit coverage are evidenced.
- Failures include reproducible evidence and GitHub issues.
- The tester provides a first-time-user usability assessment, not only technical assertions.
- No blocker or critical Sigma User Tester defect remains open.
- A partial test run is never represented as a full PASS.

See `docs/SIGMA_USER_TESTER.md`.
