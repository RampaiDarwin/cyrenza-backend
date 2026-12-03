# Infrastructure configuration — quarantined target draft

**Status:** NOT DEPLOYMENT-READY. DO NOT APPLY.

The user confirmed US target geography on 7 September 2026 and explicitly
prohibited deployment. No cloud account/project, exact region, spending limit or
provider contract has been approved. The configurations in this directory are
historical drafts, not an authorized US runtime or an executable release plan.

Do not use the older regional examples to provision resources. They have not
been reconciled with the current database identities, storage/parser boundaries,
network policy, egress contracts, or release-signature requirements. Some region
names mix cloud-provider conventions. OPS-001 and OPS-002 remain open in the
[closure ledger](../../security/platform_remediation_ledger.json).

The current direction is recorded in
[deployment and operations](../../../docs/architecture/deployment_and_operations.md).
The product remains one application; a directory of regional modules does not
establish multi-region deployment, compliance or operating capability.

## Before any future infrastructure work

1. Obtain an explicit cloud account/project and exact US region.
2. Obtain permitted actions and a spending limit. US geography alone is not
   authorization to provision, plan against a live account or deploy.
3. Reconcile the root configuration with the actual runtime and validate it
   locally, including least-privilege roles and policy scans.
4. Obtain independent hosted security, recovery and provider evidence.
5. Verify the exact signed release and a new explicit deployment instruction.

The historical compliance packs under docs/compliance are quarantined. They are
not residency assurances, contractual promises, certification evidence or a
basis for infrastructure acceptance. No cost figures from the old README are
being carried forward as validated estimates.
