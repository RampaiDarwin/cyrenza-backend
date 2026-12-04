# Cyrenza Platform Lifecycle

Status: historical record; superseded. Do not implement the lifecycle below.

The canonical authority is [the product constitution](cyrenza_product_constitution.md).
The old shared-workspace model below is retained only to explain historical
records. It does not authorize creation, switching, membership, automatic
access grants, or movement of data.

The current lifecycle is:

1. Cyrenza provisions a firm and invites its nominated owner using the firm's
   configured identity arrangement. The governed firm-knowledge store is
   internal, not a shared workspace that employees enter.
2. The firm grants its professionals access. Each professional signs in to one
   account; private storage is provisioned automatically, without a personal
   workspace setup or switching experience.
3. A professional gives the Assistant an instruction, with authorized material
   when relevant. Ordinary answers, tables and documents are saved and usable
   without acceptance or transaction-approval steps.
4. Existing Deals provide durable commercial context. Colleagues receive only
   deliberately shared Deal evidence and results under explicit permissions;
   private conversations and unrelated Vault files are not implicitly included.
5. Suspension or departure revokes access and credentials. Shared authorship,
   historical decisions and required firm records remain subject to the actual
   retention policy, with deliberate reassignment where required.
6. Changes to official firm guidance, access, external sends and destructive
   operations retain their specific authorization boundaries. These are not
   mandatory production stages.

## Historical lifecycle (not current product instructions)

## 1. Firm, user, and workspace constitution

Cyrenza is a firm product. A person has one Cyrenza identity and belongs to
exactly one firm. A firm may contain many workspaces.

Every active firm user has:

- one personal workspace owned by that user; and
- zero or more deliberate memberships in shared workspaces belonging to the
  same firm.

A personal workspace is a single-user working boundary. Other ordinary firm
members cannot enter it. Firm administrators retain governed administrative,
security, retention, and compliance authority because the workspace and its
contents remain firm data.

A shared workspace is a collaboration boundary. Joining the firm does not
grant access to every shared workspace. A workspace administrator must add an
active member of the same firm and assign an explicit workspace role.

Cyrenza never supports:

- one person carrying the same Cyrenza identity across several firms;
- a workspace containing users from different firms;
- onboarding a new user into every shared workspace automatically;
- moving work between personal and shared workspaces implicitly; or
- allowing context, memory, evidence, or Firm Intelligence to cross a firm
  boundary.

## 2. Ownership and scope

| State | Authoritative scope | Switching workspaces | Promotion |
|---|---|---|---|
| Identity, profile, preferences | User inside one firm | Follows the user | Not applicable |
| Conversations | One workspace and one user | Does not follow | May produce explicitly saved material |
| Working material | One workspace | Does not follow | May be saved to Vault or continued as Deal work |
| Deals and Professional Work | One workspace | Does not follow | May create governed Firm Intelligence |
| Vault files and folders | One workspace | Does not follow | May be linked to Deals in that workspace |
| Workspace memory | One user in one workspace | Does not follow | Never silently becomes firm knowledge |
| Firm Standards | Firm-wide, governed visibility | Available where authorized | Created only through Standard governance |
| Deal Precedent | Firm-wide, governed visibility | Available where authorized | Created only from accepted work and decisions |
| Performance Learning | Firm-wide, governed visibility | Available where authorized | Created only from admitted outcomes |

The source Deal, document, conversation, or work product remains in its
originating workspace after a Firm Intelligence record is promoted. Promotion
creates a governed institutional record with provenance; it does not broaden
access to the underlying workspace automatically.

## 3. Context and memory

Cyrenza must keep five kinds of context distinct:

1. **Turn context** — the current instruction and streamed response.
2. **Conversation context** — prior messages and working material in the same
   conversation.
3. **Workspace context** — authorized Deals, Vault evidence, and work in the
   selected workspace.
4. **User preferences** — stable presentation and interaction preferences that
   follow the user across the firm's workspaces.
5. **Firm Intelligence** — deliberately governed Standards, Precedent, and
   Performance Learning available according to firm authority.

Switching workspace must clear turn and conversation context, cancel or detach
active workspace-bound streams, invalidate workspace data caches, and open the
new workspace without carrying Deal, Vault, or working-material references.

Professional corrections remain attached to the work they corrected. They do
not become user preference or firm policy. Observed Deal behaviour becomes Firm
Intelligence only through deliberate promotion and the applicable authority.

## 4. Firm onboarding

1. Cyrenza provisions one firm tenant and its identity-provider Organization.
2. Cyrenza creates the first owner as a pending firm identity.
3. Cyrenza creates the initial shared firm workspace.
4. The owner accepts the invitation and the identity is activated.
5. Cyrenza creates the owner's personal workspace exactly once.
6. Cyrenza grants the owner authority over the initial shared workspace.
7. The firm configures identity, security, retention, connectors, roles,
   Standards, and workspace structure.

## 5. User onboarding

1. A firm administrator invites an email to the firm.
2. The invitee authenticates and the provider identity is bound to that firm.
3. Cyrenza rejects the activation if the identity already belongs to another
   firm.
4. Cyrenza creates the user's personal workspace exactly once.
5. The user begins in the personal workspace unless an explicit shared
   workspace membership already exists.
6. Workspace administrators grant only the shared access the user requires.

Accepting an invitation never erases or replaces another workspace. The user
simply gains another workspace inside the same firm.

## 6. Workspace lifecycle

Shared workspace creation must establish a named owner and one explicit owner
membership. Personal workspaces are system-managed and cannot be converted to
shared workspaces or assigned collaborators.

Workspace membership changes must be durable and audited:

- add member;
- change role;
- remove member;
- transfer workspace ownership; and
- suspend or restore access.

Archival is the normal end state for a workspace. It prevents new work while
preserving records, evidence, decisions, and audit history. Permanent deletion
is a separately authorized retention operation and must fail closed while
governed records or live Vault evidence remain.

## 7. User departure

Suspending or removing a user must:

- revoke sessions and connector credentials;
- stop access to every personal and shared workspace;
- preserve shared-work authorship, approvals, decisions, and audit history;
- preserve the personal workspace under the firm's retention policy;
- require explicit reassignment of owned shared workspaces and active work;
- prevent new work or decisions under the departed identity; and
- never move firm data into another user account automatically.

## 8. Platform maturity

A newly provisioned firm begins with identity, one owner, one personal
workspace, and one shared workspace. Cyrenza matures with the firm through
real use:

1. documents and source systems enter Vault;
2. bounded assignments create governed Professional Work;
3. accepted work and decisions establish Deal Precedent;
4. approved methods become Firm Standards;
5. subsequent outcomes become Performance Learning; and
6. the assistant can use that institutional record without confusing it with
   source facts, assumptions, calculations, or professional judgment.

Growth means better authorized context and more reliable production—not more
navigation, dashboards, or workflow configuration.
