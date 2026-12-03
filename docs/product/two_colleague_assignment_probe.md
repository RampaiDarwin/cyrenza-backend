# Two colleagues, one lender comparison

**Status:** tested product hypothesis, not a new constitution or feature directive
**Date:** 6 September 2026
**Scope:** test whether collaboration requires a visible Shared Spaces product.

## The professional job

Alex, an acquisitions associate, has three lender proposals for a matter the
firm is handling. Sarah, the financing lead in the same firm, needs to challenge
the comparison and approve the work's basis. Choosing a lender or committing
the firm is a separate decision. Neither needs a new workspace as an outcome.

This is internal collaboration. A borrower, competing lender, external adviser
or another firm would have a different disclosure boundary and is not covered
by this experiment.

## The proposed experience, in the professionals' words

1. Alex gives the Assistant the proposals: “Compare the offered proceeds and
   upfront fees. Show what those fees exclude.” A sourced table is the result.
2. Alex says: “Ask Sarah to review this comparison.” The product resolves the
   named colleague, the specific result and the evidence required for review.
   If the grant would expose new material, its scope is stated before consent.
   It does not silently share Alex's conversation, all Vault files or other Deals.
3. Sarah opens the same result. She can inspect the relevant sources and ask
   the Assistant questions. She can request a change without gaining unrelated
   production or administration permissions.
4. Alex receives the requested correction against that result, not a detached
   spreadsheet copy. The correction preserves who changed what, the reason and
   the source basis. Sarah's old open view cannot overwrite the correction.
5. Sarah reviews the changed version and deliberately accepts that exact basis.
   If it changed again, the product brings the change back for review instead
   of accepting work Sarah never inspected.
6. Both can reopen the same result. Ending Sarah's access does not delete the
   table, Alex's work or the historical record of Sarah's review.

These are proposed interactions, not claims that the Assistant currently
executes the whole flow. There is no proposed review dashboard, new inbox,
workflow builder or shared-space setup step. Delivery/discovery of the review
request still needs design; this document does not invent a destination for it.

## Executable probe

`tests/test_two_colleague_assignment.py` uses two ordinary firm identities,
three controlled document structures, one unrelated workspace document and
private conversations. It creates the table through the existing internal
Assistant implementation, uses a deterministic fixture executor for extraction,
and exercises real calculation, source validation, persistence and HTTP
authorization/review/correction contracts. No live provider, public professional
corpus or customer evidence is used. This is lifecycle proof, not an evaluation
of autonomous table planning or extraction quality.

The synthetic inputs are deliberately small:

| Proposal | Offered amount | Origination fee | Calculated upfront fee |
| --- | ---: | ---: | ---: |
| Alpha | USD 10,000,000 | 1.00% | USD 100,000 |
| Beta | USD 10,250,000 | 0.75% | USD 76,875 |
| Gamma | USD 9,800,000 | 0.50% | USD 49,000 |

The fee calculation is principal multiplied by the quoted origination-fee
rate. It is not a complete cost of debt, recommendation or financing decision.

## What the current implementation proves

- Both authorized colleagues load identical cell identities and evidence links.
- The reviewer can inspect the same table through their own Assistant context.
- Internal comments, a return for correction, revision history and subsequent
  schedule acceptance persist against the same result.
- An old cell revision is rejected rather than overwriting the correction.
- Each person's conversation remains inaccessible to the other.
- Revoking reviewer's workspace membership withholds the table while preserving
  it and the historical acceptance for the preparer. Regranting membership
  restores visibility of that same record.
- Exactly one table, one internal authority record and the original four files
  remain; no Deal or duplicate source was created.

## What fails the desired experience

**The private-to-colleague handoff is absent.** A table in Alex's personal
workspace remains inaccessible to Sarah even if Sarah is named as reviewer.
This is correct denial, not a reason to expose Alex's personal workspace. The
current product has no narrow grant that completes this handoff.

**Review is coupled to workspace editing.** A viewer can read the table but
cannot comment, record acceptance or ask the Assistant about it through the
chat endpoint. Promoting Sarah to editor permits these actions but also exposes
unrelated workspace-level material. That is broader than “review this result.”

**Original finding — since corrected: schedule acceptance was not bound to the inspected version.** Cell corrections
have revision checks; schedule acceptance accepts a decision and note without
a reviewed-version precondition. A leaf-result change can be accepted from a
stale review view. A strict expected-failure test records this unmet criterion.
Do not treat the positive lifecycle test as proof of immutable version-bound
professional acceptance.

**6 September follow-up:** this specific acceptance defect is now corrected.
The internal acceptance request requires the inspected material-basis digest;
the server recomputes it after taking the existing mutation lock. Acceptance
history retains the exact basis. A later result change makes the earlier
acceptance non-current without rewriting that historical basis. The former
expected failure is now a passing regression, with additional PostgreSQL proof
that acceptance waits for a concurrent correction and rejects the stale basis.
This does not implement the proposed collaboration product or settle Spaces.

**The simple Assistant handoff is not implemented.** The registered Tabular
capability can construct/inspect/change a table, but does not carry the review
invitation or human acceptance. Existing comment, correction-history and
acceptance routes are excluded from the published OpenAPI; the current frontend
Tabular client offers list/get/grid/query/export. Calling internal routes in
this probe does not make them a finished customer interaction.

## What this says about Shared Spaces

The shared **result and authorized basis** earn their place in this example.
A separate user-managed shared environment does not. The successful test uses
an already-established backend workspace boundary; it does not prove that
professionals must create or switch spaces to collaborate.

A workspace dedicated to this one assignment could narrow the present grant,
but would merely reproduce the result's boundary as another user-maintained
container. A stable team operating over many matters may benefit from reusable
membership; that is a different case and has not been tested here.

Do not delete existing workspace security or ship object-sharing indiscriminately.
The next decisions are the exact scope of a review grant, which original sources
it permits, whether the recipient may change the result, and the immutable basis
of acceptance. Then implement one complete handoff through existing Assistant
and result surfaces. Only repeated real-team evidence can establish whether a
visible Spaces feature provides additional value.

Subsequent product discussion favors inviting firm colleagues directly into a
Deal, without making them create or switch shared spaces. That is the product
direction to evaluate, not an authorization to implement result-sharing grants
or turn this probe's review choreography into new UI.

**13 September decision:** the founder has now authorized implementation of
Deal-scoped colleague invitations and removal of workspace-required
collaboration after its replacement is verified. The bounded work and security
finish conditions are in `security/platform_remediation_ledger.json` under
`current_implementation`. The earlier probe still does not prove this grant
exists. Personal settings/navigation cleanup does not complete collaboration.

**Subsequent explicit instruction:** Shared Spaces is to be removed outright,
not retained as an alternative pending Deal sharing. Its creation, management,
switching and invitation grant paths are being retired. Historical fixtures in
this probe remain only to verify old records do not lose correction, retention
or revocation safeguards. They are not an available collaboration product.

## What was not changed

No production ownership model, API, sharing grant, UI, membership or development
workspace was changed by this experiment. Fixtures exist only in isolated test
databases. Employee exit/retention, external delivery, simultaneous edits and
permissioned professional-output quality remain separate acceptance work.

## Verification record

On 6 September 2026, the collaboration probe and adjacent Assistant Tabular,
Tabular API and derived-context access tests completed with **13 passed and
1 strict expected failure**. The expected failure is the missing reviewed-version
precondition described above; it remains a product acceptance blocker, not a
successful review-safety test. The new probe itself contains four passing tests
and that one expected failure.

Reproduce with:

```bash
.venv/bin/pytest -q tests/test_two_colleague_assignment.py tests/test_assistant_tabular_instruction.py tests/test_api_cre_tabular.py tests/test_derived_context_access.py --tb=short -rx
```

Formatting, static checks and compilation of the new test file passed. These
isolated tests do not establish PostgreSQL RLS behavior, browser usability or
actual colleague adoption. No such proof is claimed here.
