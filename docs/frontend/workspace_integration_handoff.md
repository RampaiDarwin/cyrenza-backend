# Workspace integration correction — 5 September 2026

## Current saved-work continuity — 26 October 2026

No new FE field, endpoint, context panel or work-management control is required.
When the backend resolves a small, complete authorized table, active context and
saved-work discovery now provide the same bounded current snapshot to the model
and checker. Exact source/version receipts are checked again before prose can
be delivered. Prior conversation figures do not substitute for that read.
Large or unfinished results still require the existing Assistant inspection path;
this is not an entire database dump. Existing selected-cell/row context remains
focused and evidence-authorized. Same-turn reads/updates supersede their initial
snapshot through actual successful capability receipts, not model claims.

Keep this internal: use the existing canonical conversation/results/citations and
incomplete/error states. Do not render a new context pipeline or ask professionals
to reattach saved material. An actual read-only follow-up after an interrupted
operating response returned the corrected current work without another table,
run or document. That does not turn the interrupted prior turn into a success or
prove automatic whole-assignment recovery. The full evidence/limitations are in
the current convergence-register section and continuation verification directory.

## Native consent completion — 26 October 2026

This supersedes the 24 October dependency on Assistant-email consent. Use the
existing authenticated endpoint:

`GET /v1/connectors/outlook/oauth/authorize?purpose=native_office&response=json`

It returns the existing authorization-URL response. Native-only consent requests
Microsoft delegated `User.Read` and `offline_access`, not mail read/send. It binds
the current verified firm member and private account; there is no new account,
workspace, agent or firm settings module. If the same existing connection already
has explicit mail purposes, only the necessary previously authorized scopes are
carried forward. Fresh returned scopes, provider identity and the original
connection/purpose fingerprint must all match. Native and Assistant-mail consent
can coexist in either authorization order; enabling native must not silently
disable email or add a Send grant.

Native completion at the existing OAuth callback returns HTTP 200:

```json
{"connector_id":"owned-connection-id","provider":"outlook","address":"verified@example.com","status":"authorized"}
```

No token, verifier or OAuth state is returned. Native completion no longer
requires redirecting into Cyrenza settings. Ordinary personal mail/evidence
callbacks retain their existing redirect; company-mailbox completion retains its
separate `authorized_not_activated` receipt. The FE/host team must implement and
verify the actual dialog completion/sign-in interaction; this JSON receipt is
**not installed Office SSO**, activation, Microsoft-attested source content or
cloud-save confirmation. A Cyrenza-authenticated user is still required.

Expired pinned connections can start renewed consent without successfully
calling Graph with the expired token. Stored server-owned pins constrain that
flow; fresh callback identity/scopes still authorize it. Legacy unpinned grants
do not gain that shortcut. Generic connector PATCH cannot enable purposes or
forge identity pins; it can explicitly revoke a purpose. A harmless ordinary
config update preserves omitted server-owned receipts. Revoking native access
does not revoke an independently authorized mail purpose. Deliberate evidence-
only reconsent retains the earlier narrowing semantics: replacement credentials
do not silently keep native or mail-instruction/send authority.

The native context/write-back contracts below are unchanged. Revision 004 still
requires authorized application to an ordinary database; controlled temporary
test-schema proof is not permission to migrate it. Generated API contracts and
types include the additive purpose. No UI/UX, manifest, hosted resource or send
was created by this backend work.

## Native Outlook / Excel / Word contracts — 24 October 2026

Backend contracts exist; **embedded interfaces, Office SSO and actual host trials
do not**. Do not advertise installation or synchronized live workbooks from these
controlled tests. No Office manifest, pane, host script, provider activation or
ordinary account data was changed. Use one Assistant and its existing result,
conversation, evidence and recovery identities, not a separate agent per host.

Prerequisite: additive migration `004_native_context.py` after 003. It has only
been applied inside temporary schemas in the explicitly disposable test database;
ordinary development/demo databases have not been upgraded for this increment.
Do not let an automatic FE setup migrate or reseed them.

### Identity and association

All native endpoints below are authenticated POSTs under
`/v1/assistant/native`. They require a Cyrenza user token **and** the existing
personally owned, active Outlook connection explicitly consented for native
Office access. The backend freshly resolves its
Microsoft `/me` identity and current Cyrenza member, firm, private account,
connection purpose and consent. Email equality, object IDs, filenames, document
tags and shared threads are not access grants. Company-mailbox credentials are
not accepted here.

26 October correction: native consent is now separate from email policy/purpose,
as documented above. The installed Office SSO exchange remains unimplemented.
Do not pass a Microsoft Graph token as a Cyrenza token or pretend the pane's
signed-in Office identity is already independently attested. Capture authority
is explicitly `authenticated_client_snapshot`, not provider attestation.

1. `POST /contexts`: `NativeBindIn` has `connector_id`, `host`
   (`outlook|excel|word`), exact stable `object_id`, bounded `target_id`, and
   optional existing `conversation_id` / `result: {kind: tabular|artifact, id}`.
   Existing result access and its relationship to that conversation are checked.
   With no conversation, this creates an ordinary unbound conversation—not a
   Collection, Deal, workspace or new work owner. Rebinding the same target
   returns the same association; a conflicting copied association fails.
2. `POST /contexts/{id}/resolve`: `NativeActorIn` repeats the exact connector,
   object and target hints. Reopening reauthorizes the same work; it does not
   dispatch production or infer a browser's last Collection.

`NativeContextOut` returns conversation/result identity, revision, state
(`empty|processing|ready|failed|rejected`), exact capture reference/hash/version
and capture authority. Internal private account IDs are transport references,
not a workspace-switching UI.

### Current material and the existing Assistant

`POST /contexts/{id}/captures` takes `NativeCaptureIn`: actor hints,
`expected_revision`, `external_version` and typed `content`:

- Outlook / Word: `{kind: text, text}` for the intended body or managed section.
- Excel: `{kind: grid, values: [[...]], formulas: [[...]]}` for the exact bounded
  range. Formulas are observed strings, not executed. Omitted formulas normalize
  to empty strings. Numeric integral floats normalize to integers for read-back.

Captures use the existing quarantine, screening, processing, versioning and
authorization path. They are not model instructions. Wait for a `ready`
projection before submitting work; failed/rejected material must not be silently
omitted. Identical content with a new save/version advances the native revision
without creating replacement evidence. Limits are enforced: 100k text characters;
grid at most 1,000 rows / 100 columns / 20,000 cells, bounded cell text and safe
finite numbers; serialized capture at most 250k bytes.

Submit through existing `POST /v1/chat/completions` and its existing stream,
state, resume and cancellation contracts. Add `native_contexts` references with
`context_id`, actor hints and exact `expected_revision`. The request must use the
returned conversation; `collection_id` must be null. Server admission resolves
the screened capture, so the browser/host must not manufacture continuity by
resending every historical file. Multiple references are deduplicated and locked
in stable order; conflicting duplicates fail. No new production endpoint or
channel-specific result schema was added. Leaving the pane must not call cancel.
Existing bounded restart support is not arbitrary whole-assignment recovery.

### Controlled write-back, never arbitrary host code

1. `POST /contexts/{id}/edits` (`NativePlanIn`) supplies current native revision,
   a stable idempotency key and an authorized existing result reference. The
   backend prepares only current completed table values or retained,
   rendering-hash-checked structured document text. It returns a receipt;
   **`operation` is null**. Running, incomplete, outdated or unauthorized work
   cannot become a write. Generic document merging is not implemented.
2. Immediately re-read the actual target in the host, including unsaved values,
   formulas and version. `POST /contexts/{id}/edits/{edit}/begin`
   (`NativeBeginIn`) supplies that fresh content/version and expected revision.
   Only a matching preflight releases `operation` once, after persisted send
   intent. The operation is `replace_table_values` or `replace_target_text`,
   contains the exact bound `target_id`, before hash/version and typed after
   content, and states `scope=bound_target_only`, `strings_are_literal=true`.
   Never execute model-supplied JS, formulas, VBA, URLs or scripts. Until literal
   insertion is accepted on real hosts, formula-like outbound text is rejected.
   Excel replacement must match the captured range dimensions; implicit resizing
   into adjacent professional data is not supported. Bind a suitable explicit
   target rather than silently expanding a smaller selection.
3. Apply only to that target. Do not replace a whole sheet/document when the
   binding names a range/managed section. Preserve unrelated professional edits.
   A copied file or changed selection must not silently reuse the old binding.
4. Re-read actual content. `POST /contexts/{id}/edits/{edit}/readback`
   (`NativeReadbackIn`) supplies content/version and the issued **base_revision**
   as `expected_revision`. A matching screened report records `applied` with
   `client_readback_matched`; this is **not** Microsoft cloud-save confirmation.
   Processing read-back retries reuse the same observation and edit identity.
   A mismatch becomes `conflict`; changed canonical work becomes `outdated`.
   A delayed observation cannot overwrite a newer captured revision.

If begin loses its response, never blindly send the operation again. A repeated
begin with `applying` becomes `uncertain` and supplies no operation. Reconcile
through fresh read-back; do not invent a successful application. This receipt is
not a new user-operated approval ceremony. The host still needs its own narrow
concurrent-edit protections: backend comparison and a subsequent read-back alone
do not create an atomic Microsoft coauthoring transaction.

### Explicit professional corrections

Changing an Excel value is not silently new source truth. Capture the full
managed table range, retaining its headers, subject labels and unchanged derived
values. When the professional **explicitly instructs use of that correction**,
call `POST /contexts/{id}/corrections` (`NativeCorrectionIn`) with current
revision, the last `applied_edit_id` and their reason. There is no value field:
the backend diffs screened bytes against its verified applied result and resolves
canonical cell identities/revisions itself. Layout/formula/derived-cell edits,
stale basis and incompatible types fail without partial updates.

This reuses the existing professional-correction service: prior values, actor,
reason, exact capture and revisions remain; corrected values are professional
input, not quotations from the original source. The original source bytes stay
unchanged. Supporting evidence remains subject to access/currentness checks.
Dependent calculations and affected documents become outdated, not complete.
Repeated identical correction is idempotent. Then give the same Assistant the
instruction to update the comparison and commentary. Its existing Tabular engine
recalculates stale dependencies without requiring a magic “retry” phrase, and
document production retains both versions. No independent model cell-write tool
or new result engine was introduced.

### Complete host acceptance still required

The controlled PostgreSQL test `tests/test_native_cross_application.py` covers
one conversation and table across Outlook capture, comparison/DOCX production,
Excel bounded write/read-back, 125,000→115,000 professional correction against
100,000 budget (25,000/25%→15,000/15%), revised Word text, reopening, copied-tag
denial and connection revocation. Provider/model/parsing/indexing are controlled;
PostgreSQL, local quarantine/versioning, arithmetic and DOCX rendering are real.
This proves a backend integration boundary, not Office operation or professional
dependability. No ordinary data, mail or hosted resources are involved.

The FE/host team must implement and test actual sign-in/installation, exact host
capture, literal bounded insertion and real read-back. Rehearse changing the
selected email, unsaved/coauthor edits, target conflicts, duplicate submissions,
closing/reopening, permission loss and process interruption. Excel listeners
are session-scoped: reopening requires a fresh snapshot/version check. Preserve
initial/revised files and assess the work with a CRE professional. Do not call
controlled model responses actual-Assistant or independent CRE acceptance.

## Cyrenza-owned mailbox — 23 October 2026 current contract

This supersedes the older self-send/service-mailbox-unimplemented statements
below. Both Google Workspace and Microsoft 365 professionals can instruct the
same Assistant through the one configured Cyrenza-owned address. Its host can be
Google or Microsoft; that does not split the Assistant or require two addresses.
Implementation is inactive; no live-provider acceptance, installation or hosted
activation is established by the controlled tests.

No ordinary work UI, Collection selection, Vault attachment picker or new customer
management screen is required by this transport. Incoming mail uses verified
member/firm/own-Sent proof and the shared instruction/result contract. Corrections
associate only with currently authorized work. Header/thread membership never
grants access and external instructions never inherit browser context.

The existing client handoff and `EmailInstructionOut` remain. New exact provider
callbacks are `POST /v1/email/notifications/gmail` (Google push identity) and
`POST /v1/email/notifications/outlook` (Graph subscription/clientState, with its
bounded validation challenge). They are NOT authenticated with a professional's
Cyrenza token. Do not call them from the FE, invent callback metadata or re-post
mail to retry production. The backend commits transport receipts before 202;
that acknowledgement is not assignment completion or recipient delivery.

`GET /v1/connectors/{gmail|outlook}/oauth/authorize` adds the company-only
`purpose=assistant_mailbox`; verified workforce operator authority and explicit
read/send consent are mandatory. Its callback returns the actual connection ID,
address and `authorized_not_activated`. That ID is engineering configuration,
not a professional's new account/workspace. Ordinary professionals use their own
`purpose=assistant` read consent. With the company sender configured they need
not grant personal Send; firm delivery policy still applies.

`POST /v1/email/notifications/manage` is a company-operator control, not client
firm administration. `status` reads; `activate`, `renew`, `reconcile`, `deactivate`
require the exact confirmed company address. Flags do not register notifications.
Do not surface these operator controls as personal settings or create a second
Assistant. Exact setup and real-account acceptance remain in
`docs/runbooks/email_pilot_setup.md`; provider secrets never become FE fields.

Generated OpenAPI/TypeScript contracts are synchronized; no UI/UX source was
changed for this increment. Existing browser result/recovery states retain their
canonical meanings. Tables/documents remain native Assistant work, not a new
email-only production/ownership implementation.

## Accepted email continuation — 23 October 2026

This supersedes the 22 October requirement for a client to retry while captured
attachments are processed. The public request/result schema is unchanged.

Once the provider message/source and actor are verified, the existing user
MessageRow preserves the instruction, original scope, source fingerprint and
intake receipt. While evidence is processing, return the existing
`EmailInstructionOut` with `state=pending`, stable `instruction_id` and
`conversation_id`, and no completed response. That is acceptance of responsibility,
not a completed analysis. The client need not remain open or submit production
again. Startup/existing tenant maintenance resumes accepted intake after clean,
current evidence is ready. Client refreshes reuse the same receipt; malformed
source, conflicting message payload or lost access are not blanket retry signals.

Execution uses the existing owned Assistant producer, concurrency reservation,
snapshot and checkpoint recovery. A running producer cannot be reclaimed because
it is temporarily silent. Accepted pending work blocks a different simultaneous
instruction in that same conversation; it never silently loses its place. There
is no new job owner, queue table, workspace, workflow or mandatory UI.

If production completed before process loss, recovery delivers that saved result
without running the model again. After persisted send intent, uncertain delivery
cannot be blindly retried. The original role, current access, evidence and intake
deadline remain enforced. Safe intake failures may be sent as explicitly
incomplete notices; arbitrary partial model output is still withheld from mail.

Pending intake is private metadata, not an activity graph or pipeline panel.
It is not inserted twice into the model prompt or promoted into context facts.
Ordinary mail **receiving**, service-mailbox routing and installed clients remain
unfinished/off. Continuation of an authenticated accepted handoff is not proof of
an installed email colleague. See `docs/runbooks/email_pilot_setup.md` for exact
administrator prerequisites; do not activate anything from that checklist without
the required authorization. No UI/UX implementation is requested here.

## Explicit mail consent — 22 October 2026

23 October token-lifecycle addition: new Assistant consent requires confirmed
offline authorization and token expiry. Google requests `access_type=offline`
and explicit consent; Microsoft retains its existing `offline_access` scope.
The backend stamps relative provider expiry when tokens are received and rotates
expired tokens under the existing connection's exclusive row lock/envelope
encryption. Current firm/member identity, connection purpose, mailbox and reduced
grants are checked again. Known authorization rejection is a reconnect boundary;
temporary provider failure is not permission to continue with expired credentials.
No secret/token is a frontend field. Refresh never repeats a provider send. Real
provider lifetime/consent/rotation still needs the controlled authorized pilot.

Use the existing authenticated authorization endpoint with:

`GET /v1/connectors/{gmail|outlook}/oauth/authorize?purpose=assistant&deliver_to_requester=true&response=json`

No `workspace_id` is needed for Assistant consent. The backend resolves the
professional's private account and refuses a conflicting supplied account.
This is a provider consent URL, not a new Cyrenza setup screen. The existing
callback is still `/v1/connectors/oauth/callback`; host-specific completion and
installation remain to be built/accepted before advertising a live integration.

The firm must already permit mail instructions and (when requested) requester
delivery. Ordinary `purpose=evidence` stays the default, still requires its
existing authorized storage ID and **does not** request sending. Instruction-only
Assistant consent (`deliver_to_requester=false`) also does not request sending.
Only explicit delivery consent adds `gmail.send` or `Mail.Send`. A broader token
returned by the provider cannot override instruction-only consent.

Assistant consent uses S256 PKCE with the verifier retained only in one-use
server state. The callback rechecks current firm/member authority, actual granted
scopes and provider-retrieved mailbox identity before encrypting credentials.
It reuses the exact owned connection record, never takes another member's
connection and does not create duplicate mail identities. A readonly evidence
reconnect clears Assistant instruction/delivery purposes rather than retaining
an old send authorization. Wrong mailbox, missing scopes or revoked authority
fail without overwriting the existing credentials. Consent itself does not run
an assignment or send mail.

Connection purposes are internal booleans `assistant_instructions_enabled` and
`assistant_requester_delivery_enabled`, not controls for every conversation.
The generated OpenAPI snapshot/types are synchronized. No UI/UX components,
runtime flags, real grants or ordinary account data were changed.

## Email attachment contract — 22 October 2026

Both authenticated Gmail and Outlook handoffs now capture the selected sent
message's file attachments through the existing durable evidence intake. No new
request fields, file picker, Collection, Vault destination or public result shape
is needed. This supersedes the raw-attachment rejection described below.

The backend checks the provider's exact attachment identities and bytes, stores
them in quarantine, then uses the existing screening, isolated parser and index.
It starts production only when **all** supplied files are clean, current and
indexed. The client must distinguish these pre-admission failures from an
already-admitted instruction's `pending` or `incomplete` result:

- `409`, `detail.code=email_evidence_processing`, `Retry-After: 2`: evidence is
  durably captured, but the instruction has **not** started. Retry the same
  provider ID and unchanged request after the stated interval. Never manufacture
  a new message ID or report completed work. Stop polling when the host abandons
  the handoff or authority is lost; unattended continuation is not implemented.
- `422`, `detail.code=email_evidence_rejected`: a file failed screening. No
  production ran; explain the limitation and request a safe replacement.
- `503`, `detail.code=email_evidence_failed`: storage, parsing or indexing did
  not complete. No production ran. A retry must preserve the original handoff;
  it is not permission to ignore that file. Unsupported/corrupt provider payloads
  and capture timeouts also fail explicitly before production.
- Other `409` responses remain conflicts/ownership/currentness failures. They
  are **not** blanket permission to retry. Once an instruction ID exists, use
  its returned canonical state and existing recovery semantics, not new production.

Capture is bounded to 20 files, 4,000,000 bytes per file and 8,000,000 total
decoded bytes, with a 60-second attachment-fetch deadline. Supported intake:
PDF, DOCX, XLSX, CSV, TXT, MD, JSON, PNG and JPEG. Cloud-reference attachments,
attached Outlook items, incomplete attachment listings and unsupported/oversize
files fail explicitly rather than becoming partial success. Inline file parts
also go through screening. Email signatures/images are not silently discarded.
No attachment URL is followed and no provider pagination link receives tokens.

Retries reuse exact source reservations, including an interrupted upload. A
changed attachment on an already-admitted message conflicts; a new corrective
message can supply new evidence to the existing conversation. Matching filenames
do not establish supersession, and removed material is not restored by a retry.
These facts are controlled engineering proof, not live Google/Microsoft acceptance.
No runtime switch, consent, mailbox installation or sending was enabled.

## Current email backend handoff — 21 October 2026

The authenticated backend handoff is implemented for Gmail and Outlook. This
does not activate live email or authorize new UI/UX. Do not build a Cyrenza inbox,
new agent selector, recipient-management screen or Collection setup to use it.
The generated FE specification and TypeScript API types are synchronized.

`POST /v1/chat/email/instructions` uses the existing signed-in firm identity:

```json
{
  "connector_id": "existing-owned-mail-connection",
  "provider_message_id": "provider-confirmed-sent-message",
  "instruction": "Compare the supplied terms and return the recommendation.",
  "vault_file_ids": [],
  "conversation_id": null,
  "deliver_to_requester": true
}
```

The caller is the authenticated professional, not the From header. The provider
must confirm their own connected mailbox and sent message. Outlook IDs must be
requested with the provider's immutable-ID preference. Existing raw inbox items
or quoted email content do not independently become instructions. This endpoint
is not a raw SMTP receiver or a deployed host add-in.

The response includes `instruction_id`, `conversation_id`, `duplicate`, a state
of `completed | pending | incomplete`, the canonical `ChatResponse` when saved,
and optional delivery acknowledgement. Provider retries reuse the same admitted
work. Do not work around `409` by changing IDs or resubmitting a different body.
Threads and verified result references restore only currently authorized work;
the browser's last Collection is not inherited. Headers do not grant sharing.

`deliver_to_requester` scopes delivery with the original authenticated instruction;
it is not an ordinary-work approval ceremony. A separate explicit delivery call
also exists at `POST /v1/chat/email/instructions/{instruction_id}/deliver`.
Delivery states are `accepted | failed | uncertain`, never `delivered`.
No client recipient, sender, CC, BCC or Reply-To override exists. The current
pilot path sends from the verified professional mailbox back to that mailbox;
firm-owned Assistant mailbox/delegation is not yet implemented.

There are three separate authority requirements, not ordinary user setup tabs:
runtime `email_channel_enabled`/`email_delivery_enabled` switches (both off by
default), administrator-approved `tenant.settings.assistant_email` firm policy (off by
default), and an owned connection opted into Assistant instructions with the
specific send grant when needed. The existing org-settings patch/read supports
strict booleans `enabled` and `allow_requester_delivery`. Existing read-only
OAuth requests are unchanged; no credential scope is widened automatically.

Native DOCX/PDF/XLSX/CSV/TXT results and canonical table XLSX exports are bounded
to 1,700,000 attachment bytes, 2,500,000 MIME bytes and 20,000 table cells. Large,
stale, still-running and unverifiable results fail explicitly, not as truncated
successes. Known rejected delivery may retry the exact prepared bytes. Timeout,
uncertain provider outcomes and a lost process after intent must not trigger a
blind resend or production rerun. Already sent bytes cannot be remotely erased.

**Still unavailable:** raw email attachment capture (explicit rejection before
production), approved repository-link delivery, service mailbox/sender routing,
installed clients, unattended inbound-mail admission and live identity/consent/
provider acceptance. Existing Assistant recovery is still bounded; this is not
whole-assignment restart proof. Do not advertise these as available or conceal
them with a browser workaround.

The controlled proof and chronology are in
`deliverables/verification/email-2026-10-21/README.md`. No deployment, real email,
new grant, founder-account mutation, reseeding or frontend component change was
performed. Historical “not implemented” statements below describe the initial
service-first increment, not this current bounded handoff.

## Service-first correction — 21 October 2026

This supersedes the product assumptions in the historical handoffs below.
The first complete experience must work through existing professional tools,
without opening Cyrenza. Do not treat Collections, Vault, Firm Intelligence,
Tabular or the web app as required product modules to preserve or redesign.
Do not build a new portal, channel-specific Assistant, mailbox-management UI
or mandatory Collection selector as the answer to this change.

The backend has extracted one shared instruction-admission boundary. The
existing browser streaming and JSON endpoints still use the same public
request/result contracts. This is not a request for FE schema changes or
replacement renderers. Current conversations/results/history and access rules
must remain intact while genuinely unnecessary surfaces are retired.

For a new external instruction, context is **not** the browser's last-selected
Collection. A verified follow-up restores its exact owned conversation. Context
ambiguity needs a focused question, not an inferred browser folder. Native
documents/models should be inspectable in the professional's existing tools;
a Cyrenza viewer is not automatically a required stop. An attachment is an
exact historical version, not a live-synchronized document merely because it
was downloaded or edited outside the product.

Two controlled PostgreSQL cases prove browser-free initial DOCX production and
source correction through the existing Assistant, evidence, calculations,
table worker and renderer. They do not prove an installed mail integration.
There is no live inbound email instruction endpoint, outbound send, duplicate
message/delivery receipt or new OAuth scope in this increment. The existing
mail connectors remain read-only. Do not advertise two-way email availability,
invent a sending-success state or make the browser compensate for that gap.

Continue to display only actual public Assistant communication, material
questions/failures and committed results in the current browser. Preserve
source/version inspection and the same saved identities. Existing completion,
recovery and revocation limitations below still apply; a new transport does
not make them disappear. No new FE implementation or deployment was made here.

Verification: `deliverables/verification/service-first-2026-10-20/` and the
service-first entry in the canonical convergence register.

### Both mail targets confirmed — 21 October 2026

The founder selected Outlook/Microsoft 365 **and** Gmail/Google Workspace.
These are two transports into one Assistant, not two products or new inboxes
to build. No host app, OAuth grant, account, receiver or send was enabled here.

Technical constraints verified against the provider documentation:

- Gmail sending needs a send-capable grant; its existing `gmail.readonly`
  connection is not that grant. Gmail accepts a MIME message and returns a
  message resource. Scope approval and actual delivery remain distinct from
  producing a file. [Google scopes](https://developers.google.com/workspace/gmail/api/auth/scopes),
  [message send](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send).
- Graph `sendMail` needs `Mail.Send`. Its `202 Accepted` is explicitly not
  completed processing or recipient delivery. Draft-reply creation separately
  requires `Mail.ReadWrite`; do not widen the existing `Mail.Read` grant as a
  silent implementation detail. [Microsoft sendMail](https://learn.microsoft.com/en-us/graph/api/user-sendmail?view=graph-rest-1.0),
  [createReply](https://learn.microsoft.com/en-us/graph/api/message-createreply?view=graph-rest-1.0).
- Outlook ordinary item IDs may change on folder moves; the provider's opt-in
  immutable IDs are case-sensitive and mailbox-bound, not cross-mailbox grants.
  Legacy stored IDs need deliberate handling, not silent reinterpretation.
  [Microsoft immutable identifiers](https://learn.microsoft.com/en-us/graph/outlook-immutable-id).

An incoming message must be associated with a verified existing firm identity,
not authenticated by its From/display name, domain, Reply-To, quoted text or
thread membership. Duplicate admission is message-scoped, not thread-scoped:
a thread contains distinct follow-up instructions. Replies default to the
authorized requester; copied recipients and automatic Reply-To substitution
must not broaden disclosure. An uncertain send must not rerun professional
production or be retried as though no send occurred. These remain backend
implementation/acceptance requirements, not FE success labels or controls.

The CRE work-environment research on 21 October adds a delivery constraint:
the professional's existing repository may require a controlled link rather
than an email attachment. Respect its recipient permissions and version; do
not add a Cyrenza filing destination, copy every source into the message or
describe an external edit as synchronized before it is captured/reconciled.
Communication, production and authoritative records need not live in one app.
The supporting evidence and neutral interview question are in
`exa-results/cre-work-environment-2026-10-21/research.md`. This research did not
enable either mail channel or authorize new provider grants or writeback.

## Current FE handoff — 14 October 2026

This section supersedes older implementation-status statements below. It is the
technical handoff for the existing Assistant experience, not a new product or
permission to introduce destinations, workflow controls or Shared Spaces.

### Delivered in this increment

- The existing Collection result endpoint is now paged. The FE generated contract,
  API client and `useCollectionExperience` data hook are synchronized with it.
- Paging retains origin conversation/message/result identity, handles multiple
  results in one message, equal timestamps and newer work arriving between reads.
  It scans past unavailable/non-result entries rather than declaring older work
  absent at the old candidate limit. Every request checks current access; a cursor
  never grants permission. No total or restricted-result count is exposed.
- The existing result hook keeps one flattened `results.data` list and exposes
  `hasNextPage`, `fetchNextPage`, `isFetchingNextPage` and query errors. It does not
  fetch every page on opening. Collection/account access failure withholds loaded
  pages; a late next-page response cannot restore them to the exposed list.
- Legacy object/array/numeric message errors no longer render as JSON. They use a
  neutral public failure explanation. Existing public string explanations remain.
- No visual design, source uploads, new demo users, account reseeding, schema
  migration or deployment is part of this increment.

### Contract change the FE must adopt

`GET /v1/collections/{collection_id}/results?limit=50&cursor=…` now returns
`CollectionResultsPage`, not a bare array:

```json
{
  "items": [
    {
      "conversation_id": "origin-conversation",
      "conversation_title": "Original instruction",
      "message_id": "origin-message",
      "result": {
        "result_id": "saved-result",
        "kind": "document",
        "document": {
          "artifact_id": "saved-result",
          "title": "Sourced comparison",
          "format": "pdf",
          "filename": "comparison.pdf",
          "download_url": "/v1/artifacts/saved-result/download",
          "size_bytes": 1000,
          "actions": []
        }
      }
    }
  ],
  "next_cursor": "opaque-next-position-or-null"
}
```

Use the unchanged generated `AssistantResultOut` type for each result.
Omit `cursor` on the first read; pass the returned value unchanged for later
reads. `next_cursor: null` means the current traversal ended. Newer results are
obtained by refreshing from the first page, not appended by guessing offsets.
Ordering is newest message first, stable message-ID tie break, then canonical
result order within that message. Repeated references to one current table may
still be deduplicated for display; distinct document versions remain separate.

`422` means invalid or differently scoped cursor. `409` means the saved boundary
changed: refresh the list. A Collection `403/404` is not an empty result and must
clear/withhold its displayed work. An unexpected server/authorization failure is
not “no saved work.” Other inaccessible conversation/output entries are omitted
without disclosing their titles or counts. Paging is a live traversal, not an
immutable catalogue snapshot; access and availability can change between reads.

The earlier missing older-work loading affordance has since been wired in the
existing `CollectionMaterialDialog`: it uses `hasNextPage` and `fetchNextPage`.
That current implementation was inspected on 21 October; this does not sign off
its visual design or prescribe keeping the dialog under the service-first
direction above. Do not create another history page or fetch all pages eagerly.

### Work the FE team can do now

1. **Compose conversation, table and document as the same interaction.** Preserve
   exact conversation/Collection identity, composer draft, reading position and
   table selection on opening/closing results. The current separate “Assistant”
   and “Back to conversation” controls are presentation to resolve, not separate
   execution paths. New instruction is fresh in the selected Collection; explicit
   no-Collection stays explicit. Folder selection must not choose an old chat.
2. **Finish Tabular reading and inspection.** Improve density, subject labels,
   long values, dates, currencies, units and unknown-value wording. Use the
   existing authorized grid, formatting, sorting, paging, live invalidation and
   source/calculation inspection. Preserve selection and scroll during updates.
   No formula, schema, run, Add row/column or manual recalculation controls.
3. **Use one truthful response presentation.** The existing Thinking/elapsed
   disclosure is outward explanation, not private reasoning. Use Assistant prose,
   committed results, material questions and failures; no pipeline narration,
   provider logs, stages, review feedback or extra status panels. A result can be
   saved while the requested explanation is incomplete. Never hide that boundary.
4. **Keep supplied material inspectable.** Intake remains in the composer; source
   inspection/replacement stays available. Upload with `collection_id`, including
   an Assistant-requested replacement, before sending the follow-up. Preserve the
   exact `choice_response` when resolving a pending question. Do not resend all
   earlier attachments or ask the professional to operate Vault. Apply the result
   paging above without reviving a separate filing product.
5. **Finish role-appropriate settings and firm journeys.** Existing account,
   firm-access, connector and Standards-governance components are connected;
   browser acceptance is not complete for every role or provider. Keep ordinary
   personal controls compact; no timezone setup or Shared Spaces. Do not label an
   invitation “sent,” access changed or data deleted before the server confirms.
   Show retention deferral as deferral, never successful deletion.
6. **Retire superseded UI branches after their replacement is proved.** Canonical
   ordinary document results have no Save to Vault/Connect to Deal action. Do not
   restore those filing/promoting ceremonies from historical cache fields. Keep
   direct source reading, download and authorized version inspection.

### Existing stream and recovery contracts — do not replace them

- `message_start`, `conversation_title`: identities/label for this conversation.
- `text_delta`, `citation`: public Assistant prose and authorized references.
- `result`: one canonical `AssistantResultOut`, keyed by `result_id`; upsert it,
  do not reconstruct tool output. For Tabular, follow its reference and authorized
  grid/live subscription; the chat stream is not a stream of every grid cell.
- `user_action`: a genuine missing input, choice or consequential confirmation.
- `warning`, `stream_error`: material limitation/failure; retain it with results.
- `message_stop`: the turn's actual terminal reason and public metadata. An
  `end_turn` is not a universal claim of professional completion or approval.
- `ping`/event IDs: transport only. Reconnect through the existing stream resume
  and state routes, never by POSTing the instruction again.

Leaving detaches delivery; explicit Stop requests cancellation. The existing
browser recovery path reads `/v1/chat/completions/{stream_id}/state` and reconnects
to `/resume`; reopening reads the saved conversation. Display the server's actual
state, preserving incomplete/failed/question states and exact result identities.
Do not turn limited restart checkpoints into a promise of universal continuation.
The proved pending new-table path keeps the original stream pending while its
existing worker completes; a quiet interval is not completion or a reason to
resubmit the instruction. Resume/state/reload use the same identities and states.
No additional recovery panel, backend phase display or manual restart control is
required. Expired authority/budgets or unverified effects remain explicit stops.
On denial, abort affected reads/subscriptions, clear displayed protected material
and prevent late callbacks or object URLs from restoring it. Already disclosed
or downloaded bytes cannot be remotely erased; do not promise otherwise.

### What remains backend/external work, not a UI workaround

- Broader actual-model repeatability, independent CRE assessment and historical
  numeric/before-after explanations are not solved by better cards or caveats.
- Arbitrary partial generation, pending-worker/uncertain-effect and whole-
  assignment restart remain limited to explicitly proved paths. The 14 October
  recovery increment now preserves an originally new table's committed queued
  or partially completed run through process loss, then continues the same
  instruction when that worker finishes. It does not replay creation, rerun
  completed cells, extend the original budget or introduce a new stream event.
  Existing-table mutations, arbitrary partial text and uncertain external effects
  are not covered by this proof. Display the existing continuing/incomplete state;
  do not POST again or make the professional restart the work to recover it.
- Collection collaboration remains owner-only. Existing explicit Deal sharing
  is read-scoped, not general Collection contribution. No Collection-sharing or
  contributor/approval control is authorized by this handoff. Do not substitute
  private-account membership or a fabricated Deal. It needs its own backend proof.
- Hosted identity/connectors/provider arrangements, broader retention/writer
  coverage and operational assurance still require closure. A local owner-role
  test is not hosted customer acceptance, and no deployment is authorized.

### FE acceptance and available test environment

Use the existing isolated local backend on `127.0.0.1:8003`, frontend on
`127.0.0.1:3003`, database `cyrenza_release_test_20261008`, private account
`647f944e-4ad4-4c9b-8992-252ed15a2987`. Local auth is the already provisioned
identity for that isolated namespace, not the founder account. Do not create
another user or seed the ordinary database. Retained public/constructed and
fictional assignment observations are in
`deliverables/verification/release-2026-10-13/current-only-synthesis-browser/`.

For technical rehearsal, `collection-results-paging.spec.ts` is read-only and
requires the FE-only runner inputs CYRENZA_RESULTS_OBSERVATION and
CYRENZA_RELEASE_PRIVATE_ACCOUNT (consumed by that Playwright file, not backend
configuration), plus
`CYRENZA_E2E_BASE_URL=http://127.0.0.1:3003` and `CYRENZA_E2E_LOCAL_AUTH=1`.
It compares one-result pages with the retained full page, opens the actual saved
PDF from the existing inspector and restores its conversation; no uploads,
assignments, model calls or production mutations occur.

After composition, run the existing three actual-Assistant assignments in
`release-assignment-acceptance.spec.ts`: public lease, lender revision, operating
revision with the deliberately published fictional Standard. Then verify
interruption/reconnect without duplicate production, unresolved evidence,
revocation while views are open, long/multi-page tables, role-specific settings
and keyboard operation. Layout, live-click stability and human simplicity need
their own signoff. Mocked/unit success cannot stand in for that browser proof.

Current evidence and exact boundaries are recorded in
`deliverables/verification/release-2026-10-14/verification-fe-handoff.json`.
Final verification: 5,762 backend checks passed, 142 skipped (516.98s); 331 FE
checks passed (43.10s); types/contracts/static checks pass. Real PostgreSQL paging
and the read-only retained-result browser journey pass separately. This increment
made no model calls and does not replace the 13 October actual-Assistant proof or
independent professional assessment.

## Current technical handoff — 8 October 2026

### Backend context correction — 11 October 2026

**Later transport correction:** reload could cancel an in-flight conversation
read, provoke a state update and start another read in the old document between
beforeunload and pagehide. Safari rejected that new request as an access-control
error. The existing API interceptor now cancels new GET/HEAD reads only while
that document is leaving; pageshow restores normal reads. Live table delivery
also aborts before unload-time callbacks can reconnect. A browser-preserved table
reconnects/resyncs on return, but a revoked table remains blocked. This does not
change authorization, CORS, result identity, layout or entrusted backend execution.

`subscription-lifecycle-after/` passes four read-only native/observed cases,
eight reload/return cycles each, with zero browser errors and no model calls or
production requests. All four failing-before cases remain retained. The current
frontend suite passes 323 tests in 70.69s, with types/contracts passing. Current
actual-model whole assignments are separate acceptance, still being rerun.

**Later technical interaction correction:** result controls no longer rely only
on waiting for the final reveal. Within the existing message renderer, display
animation pauses while the pointer is over a control or a pointer gesture is
held; the authoritative text and backend work continue. Leaving, releasing,
cancelling or window blur resumes it without a burst. Hidden tabs flush display
instead of leaving a stuck pause. This is interaction stability, not a new UI
design, timer, state panel or streaming event. The same conversation/Collection
and return route are retained when opening Tabular.

`reveal-interaction-frozen/` passes five controlled browser cases three times:
incoming text during a held click, queued reveal, drag-away, cancellation handler
cleanup and keyboard opening. Cancellation is an explicitly synthetic event,
not claimed native gesture proof. No model call or production write occurs in
those checks. Types/contracts and 319 frontend tests pass. This supersedes the
earlier statement below that live-click stability was wholly unimplemented;
it does not sign off every visual state or the wider product UX.

Instruction-start table/document context is a finding reference, not a live
execution-state projection. Its internal lookup text no longer duplicates old
status/staleness/cell-state flags that can conflict with current results during
revision. Source/currentness receipts remain exact; the existing current result
contract, live updates, authorized grid/document APIs and UI are unchanged.
No new frontend control, state model, refresh mechanism or status panel is needed.
Actual-model lender proof remains in the convergence register; mechanical browser
success is not permission to hide an incomplete response or invent its conclusion.

The completed-work rehearsal now waits for the existing response-reveal flag
before clicking moving result controls. A trace recorded an unstable click and
no table navigation while text was still revealing. This is test synchronization,
not a fix or signoff of live-click stability during reveal; that experience
remains with the FE team. No errors, source checks or terminal-state assertions
were removed.

A separate read-only recovered-lender check reopens the original stream after
the Mac slept: canonical completed state, exact saved content, current table and
version-2 source, retained prior bytes, rendered PDF, reload, zero new production
requests and no browser errors. Its proof remains separate from the original
timed-out live browser run. Full frontend regression remains 317 passes, with
types/contracts passing; no UI/UX implementation was changed.

### Continuity wiring verification — 10 October 2026

New instruction retains this tab's visible Collection or explicit outside-
Collection draft, revalidating through the canonical selection PUT. Another
tab's persisted preference is only a startup fallback, not authority to redirect
active work. New drafts use the existing safe conversation-switch path: delivery
is detached, backend work is not cancelled, and late callbacks cannot populate
the new draft. Route synchronization preserves an explicitly requested saved
conversation during cold table-return/reload instead of replacing it with a
temporary draft. Earlier read-only scope and three cold-return checks pass;
the current actual operating journey also passed initial table return before
encountering a separate backend source-version revision defect.

Types and generated contracts pass; 317 frontend tests pass on the continuity
wiring. The actual lender journeys pass table/source inspection, produced-PDF
canvas rendering, close/reopen and preserved original bytes. This does not
qualify every model explanation: a second lender explanation failed manual
historical-claim inspection, and operating revision/blank-PDF follow-ups remain
tracked in the convergence register. Keep explicit incomplete/error responses;
never infer completion from an available table or document alone.

These are technical connection/lifecycle changes, not a new UI/UX design or
permission to add controls, destinations, work-management screens or acceptance
ceremonies. The FE team still owns presentation refinement.

The final operating initial/revised journey passes table/row identity, corrected
source version, real PDF rendering, retained original output and reopening. The
final blank-PDF journey passes its visible precise upload question, exact
`choice_response`, same-conversation replacement, current table/document and
reload. Typed failed-retrieval metadata now survives the backend's existing tool
receipt; it is not source evidence and needs no new frontend panel. Keep the
existing Assistant question/composer and honest incomplete states. Lender final
explanation repeatability and model prose completeness remain backend quality
work, not permission for the FE to announce completion from saved results alone.
Final `final-readonly-continuity/` checks pass all three tab-local Collection,
explicit no-Collection and cold-table-return cases (14.3s), without model calls
or new work. Final types/contracts pass again.

### Follow-on proof — 9 October 2026

Physical unreadable-PDF recovery retains the same interaction. Requested uploads
must include the selected `collection_id`; the subsequent completion request must
carry the exact `choice_response`. Both omissions are now corrected in the
existing ChoicePicker/chat-store path. A typed question remains usable after an
incomplete/error terminal event even if accompanying prose is withheld. It does
not terminate streaming early or mark production complete, and a late revoked or
cancelled frame cannot restore it. Fulfilled questions must stay resolved on
reload. No new destination, context picker, status panel or UI/UX design is needed.

Direct reads now enforce the parser's unsafe-page findings before admitting
content/citations. Exact source/chunk/page identities also survive the bounded
claim-review projection; filenames are not source IDs. The real browser test
uses an obscured PDF with no underlying business text, then its readable version
2 in the same conversation. Earlier caption-only input and failed trials remain
separate. Current verification is in the top convergence-register entry; generated
documents do not establish independent CRE acceptance. Full FE regression passes
312 tests; types and generated backend-contract checks pass.

Subsequent failed-turn transport proof corrects a separate replay mistake:
server-framed provider errors have a `stream_id` and are followed by the real
terminal frame. They must not start Last-Event-ID replay or close that stream
early just because `recoverable` is true. Genuine connection loss can still
recover; permission revocation still clears immediately. A terminal `error` or
`cancelled` marks the response failed even if optional response metadata is
absent. Two failing-before cases now pass with the existing handlers. The backend
also persists exhausted setup/mid-stream retries as `error`, never success.

Current table sources and multi-file query reads now preserve citation display
metadata and copyable references. The actual-browser gate rejects saved orphan
citations and resolves each Vault citation through normal authorization, not
only a table cell source. Earlier mechanical passes are not retroactively passes
under that stronger check. No new UI control or design was added.

After explicitly approved generated-cache cleanup, the isolated frontend was
restarted on 3003 against the unchanged 8003 backend; `/readyz` returned 200.
Types/contracts passed again. The stronger blank-PDF replacement journey then
passed twice on unchanged code, including same-conversation continuation,
version 2, current document, every saved Vault citation resolving without an
orphan flag, prior-request resolution, source inspection and reload. No founder
data, database, evidence, saved work or UI/UX design was changed. The input remains
explicitly fictional. Broader lender/operating acceptance is tracked separately.

Negative-evidence follow-on uses the same technical contract. Unknown fee and
dependent cost stay null; supplied replacement evidence revises the same table
and subjects, preserving the original conversation and exact source history.
An explicit incomplete/error turn is not a completed assignment. Keep its
Assistant explanation/question and available partial work visible; a saved table
alone must not become a success badge. Empty extraction now returns failed
retrieval and a clearer-copy recovery instruction, not citable empty text.

New actual-browser missing/conflicting cases remain under stricter verification.
Earlier mechanical passes exposed unsupported sensitivity and invented prior
recommendation prose on inspection. Conflict runs identified both fees but did
not finish the precise authority question. These are recorded failures/limits,
not UI responsibilities or permission to manufacture completion. See the top
convergence-register entry for current proof. No new UI control or destination
is required. The stricter missing-fee case passes visible question, corrected
source, same table and actual document. Its first screenshot could precede
progressive reveal; waiting for visible text is mandatory in acceptance.

Two technical FE defects are corrected without changing the design: successful
older history reads cannot overwrite a live/newly finalized response, and
`user_action` must not terminate the stream. Retain that question, receive the
following Assistant explanation, then expose it in the existing composer after
`message_stop`. A late terminal frame cannot recreate revoked/cancelled work.
Forty-six focused streaming/recovery tests and type/contract checks pass.
`conflicting-fee-visible-proof/` is a retained failed actual-model example of the
former premature termination. The corrected unchanged implementation passes
`conflicting-fee-stable-visible-proof/`, including real structured question,
following explanation, visible question and withheld recommendation. The saved
actual question also survives reopening/reload. Full FE regression: 307 passed;
the final types/contracts pass. No responses were intercepted or replaced.

The previously pending verifier is loaded and the controlled financing gate now
has three consecutive complete actual-browser initial/revision successes. Exact
table/subject identity, revised-source version 2, original-document bytes and
current result states are checked. The stronger test also rejects inapplicable
operating materiality columns/purposes in financing tables, not merely their
mention in prose. A 12-month financing variant and a changed operating-workbook
journey passed on the same code; the relevant fictional operating Standard still
influenced the latter. No user controls or new destinations are required.

Source versions, current document filenames and the document's claim/table basis
remain backend-owned facts. Do not infer them from titles or another latest file.
The PDF renderer's subsequent heading-pagination correction passed 44 artifact
checks and fresh-copy visual QA; historical saved documents remain unchanged.
Full BE regression: 5,440 passes, 137 skips. Twelve distinct PostgreSQL boundary
cases passed; eight restart cases were repeated with the actual worker role.
Process-kill provider responses were controlled, unlike the actual browser runs.

This is bounded generated-evidence proof, not broad CRE/customer signoff. The
existing incomplete/error states still matter for unsupported or failed work.
The first-release UI/UX refinement remains with the FE team. No deployment,
founder data changes, new product modes or ordinary acceptance ceremony.

Follow-on technical corrections preserve the same UI contract. Repeating an
unchanged Assistant question no longer starts another table run. Current completed
subject comparisons are read-only capability data; do not add user formula or
comparison controls. The Collection controller ignores a late saved-conversation
restore/error after New instruction has cleared that selection. Its ten focused
checks pass. No visual design or new destination was added.

The stricter actual browser financing set completed one full initial/revision
journey, then stopped on an incomplete initial explanation in its second run;
the third did not run. It also checks that an operating-expense-only Standard is
not portrayed as a lender-cost rule. This is not repeatability or release signoff.
A further configured/typed claim-reviewer correction passes local tests but awaits
backend restart and live re-verification because the approval service is at its
usage limit. Keep truthful incomplete states; never infer success from saved work
or stream termination. See the top convergence-register entry for exact evidence.
Final-tree BE regressions: 5,429 passed, 137 skipped, in 5m15s; FE contract/types
and the ten focused continuity/intake checks passed. Infrastructure skips do not
close PostgreSQL, hosted or actual-model acceptance.

The interaction is unchanged: Collection folders and conversations; fresh
instructions retaining the selected Collection; table/document results of that
same Assistant; direct source inspection; automatic preservation. No new
destination, result-management layer, acceptance ceremony or refresh chore.

The opt-in `tests/e2e/release-assignment-acceptance.spec.ts` now exercises actual
PDF/XLSX uploads and configured-model work on isolated ports 3003/8003. Its
fictional private account is `647f944e-4ad4-4c9b-8992-252ed15a2987`, in disposable
database `cyrenza_release_test_20261008`. Local development authentication selects
that test identity. Do not sign the founder into it or copy its records to the
ordinary environment. No ordinary/demo reseeding or deployment is needed.

The test requires explicit `CYRENZA_RELEASE_ACCEPTANCE=1`, the private account
and evidence directory, local base URL port 3003, and local-development auth.
Backend `scripts/prepare_release_evidence.py` supplies labelled fictional packages
and separate expected values. No answers, model responses or saved results are
substituted. Evidence never claims independent professional/customer acceptance.

Financing and non-Deal expense journeys passed source inspection, comparison,
recommendation/explanatory PDF, fresh-conversation correction, stable tables and
subjects, unchanged original documents and reload. A second input variant passed.
The expense rule was applied from governed fictional Firm Intelligence without
reattachment or restating its threshold in the initial instruction.

Do not infer universal completion: a subsequent financing repeat saved correct
work but ended incomplete. The Collection-search fix is being live-reverified.
Repeatability, remaining failure/permission journeys, final QA and reviewed
candidate remain open. Never override the backend terminal state with a stream-stop
success badge. Exact successes/failures are in the convergence register.

Technical corrections for FE composition:

- `FirmUserResponse.status` includes `deletion_pending`, displayed as "Account
  deletion requested", with no ordinary restore/role mutation controls.
- Canonical source projections have readable names, exact versions and coordinates.
  Do not infer a filename or substitute another latest file.
- Revision preserves the same live table; a revised document is a distinct saved
  result. The original download/bytes remain retained and can be outdated.
- Collection finding/search belongs to the backend. Do not replay older file IDs
  or introduce another material selector to manufacture continuity.
- The capability resolves one established ranking objective and deterministic
  materiality internally. Neither calls for user configuration controls.

Contract/type checks pass. UI/UX refinement remains the FE team's work, using
these existing identities/states. The old `controlled-demo-acceptance.spec.ts`
expects retired Deal-register routes and is not current product acceptance;
replace its assertions alongside current permission/failure proof, never by
hiding failures or loosening access.

## Bounded assignment/revision restart — 4 October 2026

No public API or additional UI action was introduced. Queued Tabular mutations
identify the same live table and return structure/execution state without the
old cells privately masquerading as updated work. The authorized grid/live-update
contract remains the source of visible values. Previous document bytes/history
stay intact when a new document is produced; an outdated document is not current.

Controlled PostgreSQL process-kill journeys now cover source reading, comparison,
deterministic borrowing costs and recommendation production, including a revised
proposal in a fresh conversation. Exact same-turn/file recovery also survives
repairable rejected tool inputs. Changed/revoked evidence and a changed result
still prevent continuation. This needs no new recovery button, workflow panel,
acceptance gate, selector or context display.

The actual configured-model initial assignment produced the correct table and
document. Its fresh-conversation revision recalculated correctly but did not
regenerate the document; unsupported historical claims were withheld and its
terminal state was incomplete. Do not represent a correct current table or a
stream stopping as proof that all requested work finished. Preserve the explicit
failure/partial state and saved results under the existing contract. The failed
trial is recorded in the convergence register, not hidden behind controlled tests.

The final Collection entity-description handling and deterministic-plan
prevalidation remove internal argument chores; they are not new FE controls.
No frontend UI/UX was edited by this tranche. Complete browser acceptance and
independent professional validation remain outstanding.

Final verification: 5,355 backend regression tests passed, 134 skipped, in
3m46s; 53 PostgreSQL restart/assignment tests and seven Collection/revision tests
passed. Backend OpenAPI, frontend generated-contract and TypeScript checks passed.
The corrected local backend is running on port 8000 with readiness 200; the
checked ordinary account/data counts did not change. No frontend UI, ordinary/demo
reseeding or deployment occurred. The actual-model revised-document trial remains
failed despite these engineering passes.

## Collection revision: backend proof and FE boundary — 3 October 2026

Follow-on restart correction: the active conversation and its own outputs no
longer reappear as prior Collection input and invalidate an otherwise safe
checkpoint. Process-kill tests now cover Collection reads and combined evidence
lookup/document production, including reconciliation after the file commits but
before its returned result is recorded. The same turn and file resume; no new
conversation, copied document, second slot or FE action is required. Changed or
revoked Collection sources still stop continuation. This is bounded recovery,
not permission to show every interrupted assignment as continuing or complete.
There is no public event/API or UI change for this fix.

Follow-on verification: 5,351 local regression tests passed, 126 skipped, in
3m44s; 45 distinct real PostgreSQL restart checks and seven Collection/revision
checks passed. Backend OpenAPI and frontend generated-contract checks passed.
Controlled process-loss coverage does not establish actual-model professional
judgment or a completed browser rehearsal.

There is no new public API, selector or result-management surface in this tranche.
An actual configured Assistant used material already supplied to a Collection,
produced a comparison and recommendation document, then revised the same table
from a fresh conversation in that Collection. Neither request supplied historical
file IDs or a table ID. The backend's private finding aids and source-version
resolution are not a directive to add a file picker, status panel or user-run
refresh workflow.

For the existing UI integration:

- A result still identifies the canonical table. Revision keeps that table and
  its subject identities; render current authorized values through the existing
  grid/live-update contract rather than create another table destination.
- A revised document is a new saved output. The earlier output remains intact
  and outdated; do not replace its download with the new file or portray the old
  document as current. Conversation/source identity and version checks still apply.
- A rejected source revision now rolls back its evidence admission and bindings.
  A failed response must not produce a success notification or a fabricated
  optimistic grid. Access denial is not missing evidence; processing is not a
  request for the professional to re-upload already stored files.
- Private search fallback references are not content matches and never become
  an empty result table. Direct source inspection remains available. No historical
  file-ID replay is needed to manufacture cross-conversation continuity.

The provider rejected an incompatible root schema in the earlier saved-document
tool change. This is corrected and guarded at registry validation. Backend
processes must load the corrected code; passing FE types cannot repair a server
still running an obsolete registry.

The original and fresh-conversation revision passed their arithmetic, sourced
document, stable identity and preserved-history checks using fictional text
proposals. The original final answer still included an irrelevant early-repayment
caveat, so professional communication is not signed off. This was pipeline/model
acceptance, not a browser journey, upload/OCR trial or independent CRE adjudication.
Whole-assignment restart and autonomous response to a source change remain open.

The FE team's existing obligations remain: one conversation preserved beside
its opened result; deliberately formatted Tabular with direct source/calculation
inspection; truthful result states; no reattachment chore; and compact settings
with administrator-only firm controls. Collections stays a sidebar heading with
folders, not a register. The current `Thinking` disclosure is retained. Historical
Follow-on/Stage branches remain in `Session.tsx`; “Files and results” still contains
separate management paths in `CollectionMaterialDialog.tsx`. Their retirement and
composition are not completed by these backend changes. No frontend UI was edited.

Final backend regression: 5,350 passed, 120 skipped in 3m37s. Seven explicit
PostgreSQL Collection/revision checks passed. OpenAPI, frontend generated-contract
and TypeScript checks passed. The exact implementation and actual-model
failures/successes are recorded in the convergence register.

The corrected ordinary local backend is now running at `http://127.0.0.1:8000`;
health and readiness returned 200. Existing account/data counts were unchanged
across startup. No isolated demo process was started or reseeded. This is local
runtime readiness, not a hosted or complete browser-acceptance sign-off.

## Collection continuity without another user control — 28 September 2026

The backend now finds relevant saved tables and documents across older
conversations in the selected Collection, rather than only the latest twelve.
It supplies bounded, authorized references to the existing Assistant context
compiler. The Assistant opens the same current table through Tabular, or returns
the exact saved document through the existing production capability. Returning
a document is read-only: no copy, new output, acceptance step or external send.
Earlier chat prose is not imported as an established fact. Saved references
carry current version/staleness and individual private context receipts.

This is not a directive to add a files/results screen, another selector, a
Collection register or a second filing product. Keep Collections as sidebar
folders and conversations beneath them. Keep the selected Collection on the
existing composer. Rendering an earlier table/document uses the same canonical
Assistant result as newly produced work. The browser must not replay historical
file IDs to manufacture continuity; relevant Collection retrieval belongs to the
backend. Source inspection and correcting supplied material remain available.

The public chat/API contract is unchanged. The optional `document_id` belongs
only to the private model-facing capability, not a new UI action. Reopening uses
the original document identity and authenticated download route; its existing
detail API supplies version and metadata. Outdated work must not be presented
as newly produced or current work. All origin and source permissions are checked
again. Rejected vector hits outside the authorized file set are discarded in
both attachment and Collection retrieval and report degraded search.

Controlled checks passed for finding older non-Deal work without reattaching
files, opening the same table in a fresh conversation, returning the same
document in live streaming and reload, preserving stale/version receipts, and
denying derived access after source revocation. Final backend regression passed
5,344 tests, 118 skipped, in 3m38s. Five explicit PostgreSQL Collection tests
passed under non-superuser/non-BYPASSRLS roles using only the disposable test
database. Ruff, compilation, diff checks and the reviewed OpenAPI lock passed.
No UI, account data, migration, reseeding or deployment was changed by this
increment.

This is bounded metadata-based saved-work discovery, not universal semantic
memory. The provider/model responses in these journey tests are controlled.
Actual-model professional completion, broad CRE dependability, shared
Collections, historical Deal migration and large-catalog pagination remain
separate unfinished obligations. No runtime-running claim follows from tests;
restart and readiness must be checked explicitly before a live rehearsal.

The ordinary local backend was then started on port 8000. Health and readiness
passed with PostgreSQL, Redis, Weaviate and local object storage available. It
reused the existing local development identity and private account; user,
workspace, Collection, conversation, file and artifact counts were unchanged
before and after startup. Local readiness does not certify hosted parser,
malware, identity or professional acceptance requirements. The isolated demo
server was not started or interrupted.

## New instruction selection and Collection folder controls — 27 September 2026

Correction to the earlier “fresh equals unbound” assumption: **New instruction
starts a new unsaved conversation, but it does not reset context to zero**. The
last explicitly selected active Collection should already be selected. If the
professional has never chosen one, the backend falls back to the most recently
worked-on accessible Collection. They may switch Collections or explicitly
choose no Collection. Do not reopen the newest conversation automatically.

The backend task owns this contract. The FE team should not request write
access to the backend or implement these endpoints independently. Revision 003
adds only nullable `collections.archived_at`. It passed disposable PostgreSQL
schema/RLS verification and, with explicit authorization, was applied to both
the ordinary development and isolated demo databases after separate backups.
All nine protected user/work/evidence record sets matched before and after in
each database. No demo data was reseeded or deployed.

The final selection contract requires `collection_id` to be present on PUT:
use an ID to select, or explicit `null` to work outside a Collection. Omitting
the field returns 422 instead of silently clearing context. Recent work is
ordered by user-instruction/Assistant-result timestamps; folder and
conversation rename/pin timestamps cannot change the fallback. An unused
folder sorts after worked-on folders; creation time orders unused folders.
Selection/archive/delete preference writers acquire the owner write lock
before Collection locks, avoiding a reproduced PostgreSQL lock-upgrade
deadlock while retaining the existing account-deletion fence.

Final verification: 5,335 backend tests passed with 117 skipped in 2m14s;
four explicit PostgreSQL Collection tests passed, including eight simultaneous
selection/archive writers. Repository-wide Ruff, compilation, reviewed OpenAPI,
generated frontend contract and TypeScript checks passed. The skipped tests
were not counted as database or professional acceptance.

- `GET /v1/collections/selection?workspace_id=…` returns
  `{collection_id, source}`. `source` is `last_selected`, `recent_activity`,
  `explicit_none` or `none`. The selected ID is reauthorized and never an
  access grant. The recent fallback uses real instruction/result activity, not
  folder or conversation rename time.
- `PUT /v1/collections/selection` accepts `{workspace_id, collection_id}`.
  Passing `null` records an explicit no-Collection choice. Use this when a
  professional changes the selection. A fresh instruction retains the selected
  Collection, not the previous conversation. An inaccessible or archived
  selection falls back to another active authorized folder.
- `PATCH /v1/collections/{id}` with `{name}` renames the folder only.
- `POST /v1/collections/{id}/archive` hides the folder from the ordinary
  sidebar list. `POST /v1/collections/{id}/restore` reverses this. Existing
  conversations and source links remain accessible; archive is not deletion or
  revocation. `GET /v1/collections?workspace_id=…&include_archived=true` lets
  the FE expose restoration without a new Collections section.
- `DELETE /v1/collections/{id}` succeeds only for an empty Collection. If it
  contains a conversation or any linked material it returns `409` with an
  archive direction. Do not show Delete as a way to erase a populated folder;
  do not delete its conversations or evidence separately to make it empty.

Collections remains a **sidebar label** with named folders and nested
conversations, not a third workspace section or register page. The selected
Collection belongs in the existing New instruction composer as context; the
Assistant remains one interaction. The FE team owns the exact UI treatment.
All routes are owner-scoped and covered by negative permission tests. These
controls neither implement sharing nor change professional result authority.

On New instruction, load the selection contract and show its authorized
Collection before the first send. Starting the instruction allocates a fresh
local draft in that Collection and sends `collection_id` with the first turn;
do not reuse the selected Collection's most recent `conversation_id`. A
selection change writes through `PUT /collections/selection`; an explicit
outside-Collection choice writes `collection_id: null`. If the saved choice is
archived, deleted or inaccessible, the backend returns a current authorized
fallback. Do not infer selection from a stale browser cache. The Collection
folder itself also starts a fresh draft, while a nested conversation restores
its exact identity.

The ordinary backend was started on port 8000 with the new routes. Read-only
live checks passed for health, readiness, authenticated selection and the
loaded control-route contract. No choices, Collections, work or files were
written by those checks. The existing isolated demo backend on port 8001 was
not interrupted; its process still needs a coordinated restart to load these
routes. Do not silently interrupt the FE team's active demo session.
The reviewed backend OpenAPI snapshot and generated frontend API types are
synchronized; frontend type and contract checks pass. This backend continuation
did not edit the FE team's UI, navigation or handwritten API client.

## Collection technical integration — 27 September 2026

The technical integration now exists in the workspace repository. This is not
the final sidebar, Collection creation interaction or Tabular design. The FE
team owns those surfaces; the old Deals/Vault screens have not been visually
replaced. **Collections is a sidebar heading, not a separate workspace section
or a Collection register page.** Each Collection appears under that heading as
a named folder, with its conversations nested beneath it.

Use these existing integration points rather than introducing another store or
Assistant implementation:

- `src/hooks/useCollections.ts`: authorized data for the sidebar's Collection
  folders, creation action and optional file/result inspection. The private
  account ID is supplied internally. The list API does not imply a list page.
- `src/hooks/useCollectionAssistant.ts`: authorized route restoration and
  `startInstruction()` within the selected Collection. Selecting the folder
  prepares a local, unsaved conversation there; it never automatically resumes
  whichever prior conversation happens to be newest. Selecting a nested
  conversation restores that exact one. The backend persists a conversation
  only when the professional sends a meaningful instruction.
- `src/lib/product-routes.ts::collectionPath(id, conversationId?)` and
  `/collections/[collectionId]`: open the existing Assistant, not a new shell.
  A mismatched or inaccessible saved conversation is not replaced silently.
- `useChatConversations` / `useConversationHistory`: optional Collection filter,
  scoped cache keys and exclusion of unrelated locally cached conversations.
- `vaultApi.uploadChatAttachment`, `uploadBulk` and `uploadFolder`: pass the
  Collection target at intake. Folder imports preserve relative paths and the
  original idempotency key on retry. Current Collection composer uploads are
  durable at every size, and support the backend's 100-file instruction limit;
  validation errors are retained instead of silently dropping excess files.
- `src/lib/experience/conversation-resolution.ts`: one authorized restoration
  path shared by the Collection route and Tabular SidePeek. Opening a table
  retains its originating conversation and Collection; return links include
  the Collection route. General Assistant panels keep the current interaction.
- Chat state carries Collection identity through reload and temporary/server
  ID promotion. Text drafts move with that identity. Collection follow-ups send
  current-turn file selections, not every historical file ID. A late upload
  cannot append itself to a different conversation's composer after navigation.
- Material/result/history caches refresh on scoped upload and completed-turn
  events. No new idle polling or fake progress was added. Inspection hooks
  withhold cached material after permission/account errors.

The latest backend OpenAPI is synchronized and generated FE types are checked.
The final full frontend suite passed all 278 tests in 62 seconds. TypeScript,
lint and contract checks passed on the final tree. The local production build
compiled the Collection route successfully; later package-limit/general-panel
refinements also passed the complete regression. These are controlled engineering
checks, not a populated browser/real-model professional-acceptance rehearsal.

Local schema revision 002 was applied after a protected backup at
`/private/tmp/cyrenza-collection-schema-20260927-lggsn23_/before-002.dump`.
Existing protected record sets matched their pre-migration checksums; startup
and read-only checks created no extra users, workspaces or work records.
`/health` and `/readyz` returned 200, the authenticated Collection-list API returned
200, and an unknown Collection returned 404. No Collection/demo data was seeded.
No hosted deployment or historical Deal migration occurred.

For UI/UX work, compose the sidebar heading, named Collection folders,
conversation children and creation interaction from these hooks. Do not add a
Collection index/register page. Preserve one Assistant and current result
identity. Remove old navigation only alongside the working replacement. Do not
offer sharing, invent unimplemented pagination, require transaction setup or
reintroduce Shared Spaces. A full visible browser rehearsal follows that UI.

## Collection backend contract — 27 September 2026

This section supersedes the earlier Deals/Vault navigation assumption. It is a
backend handoff, not a UI implementation or visual design. The FE team owns the
experience. Existing screens have not been removed by this backend increment.

- `POST /v1/collections`: `workspace_id`, `name`, optional `deal_id` and initial
  `file_ids`. The account boundary is existing private storage, not a workspace
  the professional creates or switches. Initial admission is atomic.
- `GET /v1/collections?workspace_id=…` and `GET /v1/collections/{id}`: supply
  the sidebar's folder identities and selected context, not a Collection page.
  Only the owner may read; firm or account membership is not a share grant.
- `POST /v1/collections/{id}/files`: associate exact authorized existing file
  identities. Retries/concurrent admissions preserve one link per version.
- `GET /v1/collections/{id}/files`: visible filenames, exact version, processing
  status, `is_latest` and an unavailable-material flag. No restricted names leak.
- `GET /v1/collections/{id}/results?limit=…`: authorized canonical Assistant
  results across its conversations, with originating conversation/message IDs.
  This is discovery, not a second result format or new result owner.
- `GET /v1/conversations?workspace_id=…&collection_id=…`: Collection-scoped
  history; summaries and detail retain optional `collection_id`.
- `POST /v1/chat/completions`: optional `collection_id`. An existing conversation
  retains its Collection when omitted; a different target returns `409`. A new
  unbound instruction remains possible. No fabricated Deal is needed.
- `/v1/vault/upload`, `/v1/vault/upload/bulk`, `/v1/vault/upload/folder`: optional
  `collection_id` query parameter. File relationships are durable before object
  writing. The existing folder import requires its idempotency header; a key
  cannot redirect the import to another Collection.

All Collection composer material must use durable upload, regardless of size.
Sending ephemeral `inline_files` or `context.inline_files` into a Collection
returns `422`. Once uploaded with the Collection target, do not resend every
historical file ID to simulate shared context. The backend resolves relevant
current authorized material itself. Existing files may be admitted once through
the Collection file endpoint or the current instruction's selected file IDs.

The streaming/reload result contract is unchanged. Tabular and documents remain
Assistant results with the same conversation beside them; no new Collection
execution mode is introduced. Retained source versions stay inspectable, while
current retrieval follows a clean replacement. Earlier result basis is preserved
and marked stale rather than silently rewritten. Automatic revised work is not
claimed by this handoff.

The initial backend increment regenerated OpenAPI without frontend changes.
The subsequent technical integration above synchronizes those types and wires
the upload target and direct Collection route. Final UI composition remains
with the FE team.

Still outstanding: sharing, owner-scoped migration of historical Deal work,
bounded pagination for long sidebar Collection lists, broader cross-conversation
result use by the actual Assistant, and complete Deal/non-Deal assignment proof.
Do not claim these as implemented or silently share private conversations.


## Verified document continuity — 27 September 2026

The live demo exposed a real contract defect: a document saved from the selected
table used an internal assignment-bound state that the public projection did
not recognize. The Assistant could correctly report the save while both live
delivery and conversation reload omitted the file. The canonical document
normalizer now serves successful production results regardless of that internal
ownership state. It does not grant access or expose the state. Previously saved
turns may restore the exact document from their successful private receipt;
historical messages and files are not rewritten. Negative tests verify that
source revocation still denies these restored results.

The corrected path was exercised through the real model and authenticated local
HTTP service on the isolated controlled demo. The client disconnected after the
document result arrived. The same turn completed in 31 seconds; live delivery,
durable recovery and conversation reload returned the same document identity,
payload and elapsed metadata. Its authenticated download returned 38,422 bytes.
The DOCX contained USD 5,416.67, USD 135,000.00, USD 140,000.00, 6.00% and
6.50%; all four earlier document results remained available. No financing,
sharing or send action occurred. This verifies one real-model document turn
over fictional evidence, not independent professional acceptance or a complete
assignment surviving process failure.

Document actions now survive repeated normalization. Recovery, synchronous
responses and conversation detail omit only absent fields rather than changing
the result shape through different default-field policies. Cloud artifact
storage also returns the same authenticated download route instead of a direct
bucket URL; cloud-provider operation was not exercised by this local check.

The fresh visual/browser rehearsal remains outstanding: the browser-control
policy blocked this session. The Assistant's live confirmation was supported,
but still included an unnecessary byte count despite the instruction to keep
that telemetry out of prose. Do not represent this as polished communication,
broad CRE dependability, completed collaboration or hosted release acceptance.

Final local verification for this increment: 5,257 backend tests passed and
28 skipped in 2m04s (`pytest -m 'not real_db' -n auto`); all 250 workspace
tests passed. Compilation, backend static checks, OpenAPI lock, generated
frontend contract, TypeScript, lint and diff checks passed. The separate real
PostgreSQL test suite was not rerun. One prior parallel run timed out in a
five-second connection-survival test; its focused rerun and the final full run
passed without relaxing the timeout. This remains a timing observation, not
evidence that every lifecycle or release boundary is closed.

## Experience contraction — 26 September 2026

- Ordinary Assistant documents now follow the same saved working-material path
  with or without Deal context. Deal context no longer creates an acceptance
  lifecycle. Explicitly governed historical production records remain intact.
- The Tabular result preview now includes its subject column and formats
  deterministic values according to recorded types, units and currency. The
  FE treats that preview as a reference to the full table, not a second grid.
- Documents assembled from Tabular now print professional values rather than
  raw fractional rates or unrounded floating-point calculations. The claim
  manifest still retains original typed values, source versions and calculation
  basis; presentation formatting does not change the recorded work.
- The one Assistant disclosure says **Thinking** while a turn is live. An
  expanded disclosure contains only outward, checked Assistant prose. On a
  committed turn it collapses into actual elapsed time; failures say Stopped.
  Private chain-of-thought and tool logs never enter this contract. Metadata
  is projected consistently into live stop, synchronous response, recovery
  state and conversation reload. Old turns without measured duration do not
  display a fabricated duration.
- A process-restarted turn may commit its message before an attached SSE
  reader receives the terminal frame. The FE now reconciles only that active
  recovered turn against the existing durable `/state` result; completion
  refreshes the canonical message and interruption retains its partial output.
  No instruction or production action is resubmitted.
- The document reviewer now includes the exact current-turn saved file identity
  and size in its private receipt, and rejects a final explanation that denies
  a confirmed saved document. This addresses the controlled correction turn
  where a real corrected DOCX was available but the Assistant said otherwise.
  The final Assistant sees only the file title, format, size and saved state;
  artifact and Deal identifiers remain in private audit records. If the
  explanation still cannot be verified, the saved file remains accessible but
  the turn now reloads as **Stopped**, with an explicit incomplete message—not
  a blank reply labelled **Worked for**. This is a truthful failure state, not
  evidence that the requested explanation succeeded.
  The controlled live check produced a correctly formatted, source-connected
  DOCX, but its first final explanation incorrectly denied the save; a later
  turn was interrupted after saving another file. The same live reviewer then
  passed the precise statement that the file was saved and available when its
  receipt also identified current-user access and this conversation. It did
  not pass the stronger word "corrected" without an old-versus-new change
  comparison. A full fresh live production turn after this reviewer adjustment
  remains an acceptance check, not a claimed pass.
- Personal settings no longer ask the professional to configure timezone.
  Ordinary timestamp display uses device context; contractual and financial
  dates retain their recorded source and period. Firm membership is reachable
  from an administrator-only account-menu entry, without Shared Spaces.
- Tabular opens with the same Assistant beside it. One selected cell opens a
  compact source/basis popover rather than permanently shrinking the grid.
  The composer retains an unsent draft while moving between the table and its
  originating Deal conversation.

This is an implementation boundary, not a claim that professional depth,
completed Deal collaboration, hosted identity or the complete investor-demo
journey are proven. Existing source revisions, permission denial and output
recovery still need connected browser acceptance on the final build.

Scope: complete the existing Assistant, Deals, Tabular, Vault, Firm Intelligence
and settings connections. Preserve the design system and the canonical product
constitution. No new product module, ownership system or user-operated Tabular
production controls are required.

## FE team handoff — 24 September 2026

The FE owns the interaction and visual finish; the backend owns professional
methods, authority and result truth. The current frontend type-check and
generated API contract check pass. That is connection evidence, not populated
browser or professional acceptance.

1. Keep one Assistant. `New instruction` starts its unbound conversation;
   opening a Deal uses the same `Session` with authorized Deal context. A Deal
   never automatically becomes Tabular. Do not add a Deal dashboard, work
   stages, modes, a second chat implementation or a generic canvas. The
   default `Bring a Deal` path is conversational; any manual context form must
   remain secondary and ask only what the Assistant cannot safely establish.
2. Finish Tabular as an Assistant result: a legible, space-efficient table of
   rows, columns and cells. The existing renderer already has the canonical
   grid, live updates, paging, sort, cell selection and a source list. It is
   not the finished professional body. Show units/currencies, distinct
   source-established facts versus calculations, missing/failed/stale values,
   and one selected cell's concise basis. The Assistant works with the
   selection. Do not add manual `Run`, schema, execution or spreadsheet
   controls. Sorting is optional user convenience, not production work.
3. Make source inspection exact. The grid currently receives source page,
   sheet, cell and quoted text but its click handler opens Vault file details
   using only the file ID. Wire the existing viewer to the retained locator,
   or expose a truthful fallback when the viewer cannot jump to it. Never
   advertise an exact source opening that lands at an unrelated file overview.
4. Render only the public Assistant contract: prose, citations, result objects,
   necessary warnings/errors, deliberate user actions and turn completion.
   Tabular's separate authenticated update stream silently refreshes the same
   result. No private thinking, tool cards, execution phases, automatic
   progress narrator or mandatory Flags panel. `Session` still contains
   historical plan/checkpoint/Flags branches: check reachability against the
   current public API, retire unreachable presentation, and preserve genuine
   authority requests rather than deleting approval UI blindly.
5. Keep Vault a calm files-and-folders environment and Firm Intelligence a
   readable library. Remove customer-facing `Select a workspace` language:
   internal private-account and firm-knowledge scopes are not user-managed
   Shared Spaces. Do not add new settings or governance dashboards.

Acceptance must be browser-based with a separate controlled populated account:
New instruction → files → sourced table → exact source → recommendation
document → correction/revised result; opening the same work from a Deal;
interrupted/reconnected stream; incomplete document save with retained table;
stale evidence; and permission revocation. Check a small laptop and keyboard
navigation. Do not present an investor demo as customer proof or seed the
founder's development account. FE should not wait for permissioned CRE
adjudication to finish the UI, but must not label work professionally approved
or complete when the backend says otherwise.

Local controlled demo (24 September): the separate browser preview is
`http://localhost:3002/home`, backed by `http://127.0.0.1:8001`. It uses
development-only automatic login, **not** a production/Auth0 firm identity.
Its isolated database is `cyrenza_demo_test_20260924`; its Redis, Weaviate and
local object-storage paths are separate from the founder's development system.
The account identity is `tenant_id=dev-tenant`, `user_id=dev-user`, scoped to
this demo backend only; workspace ID is
`2b97a3d1-2d85-4c8b-a0c8-17f7a47a31dc` (“Controlled Demo Account”). IDs are
not globally unique across the two local databases. Do not use the founder's
development database or run the old `seed_dev_fe.py` there.

The demo has two processed/indexed **fictional** lender text files, the
“Northbank Financing — Controlled Demo” Deal
(`ec40584b-e8d3-406b-85f2-d872bf1ed123`), one conversation
(`9cacd6f3-8c9d-440d-aba2-d3209347aa9c`), one populated table
(`31a0dd40-e01f-4564-964d-6342e8079612`) and one unaccepted PDF working
draft. The browser visibly signed in as “Demo Professional”; Deals, the saved
conversation, the professional correction and Tabular reopened. The first
Assistant answer added an unrequested early-repayment aside; the next turn
corrected it without changing the table or creating another document. This is
a useful correction state, **not** a clean investor demo or proof of reliable
professional judgment. Firm Intelligence remains empty; no Standard was
fabricated or activated to make the library look populated. Exact-source
viewer behavior, failure/reconnect, correction after changed evidence and
access revocation still require FE/browser acceptance. If either local process
stops, restart the isolated demo backend/frontend rather than switching the
ordinary workspace on port 3001 to the demo account.

## Backend demo support — 20 September 2026

### Assistant result explanation — 23 September 2026

Substantive Assistant prose is now checked before its text or citations enter
the public stream or saved recovery snapshots. The check uses the current
authorized table, completed calculation values, source terms, actual tool
receipts and saved document identity. A source marker or tool name alone is not
evidence that an additional claim was established. A new monetary amount,
percentage, basis-point difference or time horizon is withheld unless the
relevant source or completed calculation supports it. The existing reviewer
also checks the meaning of claims against the basis. It can ask the Assistant
for one corrected answer; completed effects are not replayed by that correction.

A plain Assistant statement of intended approach can still appear promptly.
Tables and documents update through their existing result contract. Material
failures remain explicit: if the proposed explanation cannot be verified, the
turn ends incomplete and any available result remains accessible. A table with
missing required values cannot be announced as complete. Document production
now stops on an incomplete table basis instead of repeatedly trying to render
an unsupported recommendation. A saved draft and human approval remain distinct.

This changes the timing of substantive chat prose: a complete text block is
checked before delivery, so a longer explanation may appear later than a brief
intent sentence or a live table update. No new visible progress panel or review
badge is part of the contract. The earlier 22 September live observations below
describe the defect before this correction; the current isolated run results
are recorded in the convergence register. This is not broad professional
acceptance across customer evidence.

24 September update: a source-backed explicit negative statement such as
“No other fees apply” is retained as a cited text cell rather than a completed
null. A genuinely absent answer stays null. The controlled storage-outage
case now leaves the populated table accessible, reports that no document was
saved, and ends incomplete; the Assistant may not promise storage will recover
on a later session. The compulsory final `Flags:` line is gone. FE should
render genuine material issues in the Assistant's answer, not introduce a
separate flags/status panel. No new FE wiring or visual treatment was added.

### Assistant explanation and retired execution UI — 22 September 2026

The compiled prompt no longer says that the platform narrates progress. The
Assistant is instructed to explain its approach or a material finding when
useful, distinguish intent from completion, and describe limitations plainly.
Private reasoning remains private. This is a communication requirement, not
proof that every live response satisfies it.

The obsolete working-log, thinking/reasoning disclosure, tool-card, phase and
provider-switch components and their Session callers are removed.
The tool card's orphaned Vault-output renderers/parsers and handwritten private
payload types are also removed; the actual Vault file/search interface remains.
Conversation reload now admits only canonical public message metadata; old
private metadata cannot restore these displays. Prose, citations, documents/tables, staleness,
necessary warnings and user actions remain. No new layout or visual design was
implemented. FE should not replace the removed components with another narrator.

Repeated capability failures now let the same Assistant give a final explanation
with tools disabled. Pending actions in a stopped batch receive explicit
non-execution receipts, not fabricated success. The turn ends and persists as
an error, with available partial results retained. Document-saving failures
are identified as storage failures, not as evidence or format problems; changing
PDF to DOCX cannot be presented as their remedy. An uncertain storage write is
not claimed to have produced a downloadable document.

Controlled browser checks pass for explanation reload without private metadata,
document staleness/revocation and live Tabular continuity. These do not exercise
real model judgment. Live-model cases were also run separately on an isolated
test database with generated evidence, without modifying the founder's account.

**Professional communication acceptance remains open.** The complete case
produced the correct stored costs and recommendation document, but its chat
added an incorrect, uncomputed break-even claim. The missing-fee case withheld
the document and ultimately explained the missing input, but announced completion
too early. The storage-failure case now reports the failure without switching
formats, yet still adds unsupported analysis. The conceptual answer includes
unrequested, unsupported market-history claims. Prompt changes and passing
transport tests do not close these findings. See the dated evidence in the
canonical convergence register. Do not add a UI badge implying verified prose.

The FE contract is still: render Assistant-authored prose; update result objects
silently; show material limitations and explicit failures. `message_stop` ends
the turn, not the assignment or professional review. Final visual treatment
continues to belong to the FE team.

Final verification for this increment: **5,190 backend regression tests passed,
seven skipped, in 5m06s**; **224 frontend tests passed**; **three WebKit checks
passed**. Compilation, backend static checks, frontend type/lint and generated
contract checks passed. The first browser attempt during backend restart showed
the expected service-unavailable screen; after `/readyz` returned 200, all three
passed together in 14.8s. Backend and workspace servers are running locally.
These counts exclude hosted/real-stack acceptance and do not override the
live-model failures above. Backend report:
`.codex/verification/communication-20260921/regression-closed.xml`.

### FE live wiring — 21 September 2026

The founder subsequently authorized wiring, while keeping UI/UX with the FE
team. `TabularWorkspace` now consumes the authenticated table subscription via
the existing browser-to-backend proxy. The two-/three-second polling and
chat-turn-completion refresh dependency are removed. Initial connection and
reconnection refresh the same current table/grid query. One refresh is in
flight at a time; changes received during a read cause a following read, so a
slow response cannot silently consume a newer invalidation. Sort, page,
selection and the Assistant conversation remain intact.

The subscription closes when the table is hidden/unmounted or account context
changes. It reconnects with bounded backoff and resumes on browser reconnection;
a stalled connection fails explicitly rather than presenting its old data as
current indefinitely. Revocation cancels outstanding reads, removes cached table
pages and withholds the linked conversation. Late responses cannot resurrect
revoked values. Request cancellation now remains cancellation rather than a
network-error retry. The proxy forwards table-view cancellation upstream.

Automatic activity narration was removed end-to-end from the frontend SSE
parser, chat handler, transient state and renderer. Old activity frames are
ignored; Assistant prose, citations, results and necessary user actions remain.
No replacement progress narrator or extra model call was added. Table layout,
typography, source inspection controls and SidePeek design were not redesigned.
A composer ResizeObserver callback now defers/coalesces height writes to the
next animation frame, fixing the WebKit loop warning during panel opening.

Proof lives in frontend `tabular-stream.test.ts`, `tabular-integration.test.tsx`,
`assistant-stream.test.ts`, `backend-stream.test.ts`, `sidepeek-continuity.test.tsx`
and `tests/e2e/tabular-live.spec.ts`. The WebKit rehearsal covers refresh during
ongoing work, no idle polling, selection/conversation continuity, reconnection
and revocation. Document currentness, Deal sharing and Shared Spaces retirement
also pass their browser checks. Browser responses are controlled; they do not
seed the founder's account or claim live-model/professional acceptance. Actual
PostgreSQL commit/revocation proof remains in the backend suites below.

Final FE verification: **227 unit/component tests passed**, frontend type/lint
and generated-contract checks passed, and **four WebKit journeys passed**
(live Tabular, document currentness, Deal sharing and Shared Spaces retirement).
The live-table journey also passed twice consecutively after the resize fix.
No production build/deployment or account reseeding was performed.

### Live Tabular and one speaking voice — subsequent correction

The earlier two-/three-second FE polling is not the final live contract.
Backend exposes `GET /v1/tabular/{tabular_id}/updates`, an authenticated
`text/event-stream` subscription. The retired run-ID-specific event route is
removed. No run IDs, worker phases, tool payloads or percentages are needed.

- `tabular_changed`, data `{"tabular_id":"…"}`: immediately read/invalidate the
  current table and grid query. Fires at subscription start and after committed
  table/row/column/cell/source/state changes, including bulk invalidation. This
  is not a chat message or notification to display.
- `ping`: connection keepalive and fresh permission check; no narration and no
  periodic table-data refresh.
- `stream_error`: stop the subscription. `ACCESS_REVOKED` is not retryable;
  `TABULAR_UPDATES_UNAVAILABLE` or access-check failure may be retried with
  bounded backoff. Clear unavailable material after revoked access.

Subscribe when the table is visible; close on unmount/leave. On a change, allow
one grid request in flight and keep a dirty flag for another immediate read if
changes arrive during that request. Preserve selection, sort, offset and stable
identities. Prevent an older response from overwriting newer data. An interval
is not the normal update mechanism.

Every connection starts with a refresh signal, including reconnect carrying
Last-Event-ID. Event IDs are connection-local, unique across connections, and
are **not** a durable delta cursor. Notifications may coalesce; the database's
current committed grid is authoritative. Missed events or server restarts do
not require inventing/replaying cell patches. Never suppress initial refresh
because of an old cursor.

Verified cells commit separately as provider calls complete; a slow cell no
longer holds back its whole column. Values and sources commit together.
Dependencies remain ordered; cancellation/early exit cleans up pending provider
calls. No partial financial number is streamed into a cell.

The Assistant public stream no longer emits `activity`. Resume also filters
old saved activity frames. Assistant-authored `text_delta`, citations, results,
necessary actions/warnings/errors and message identity/end remain. Do not
replace removed activity with hard-coded “Producing document” sentences, tool
cards or extra model calls solely to narrate progress. A nonverbal working
indicator is not an assertion of professional completion. `message_stop` is
still a turn boundary, not assignment acceptance.

One shared PostgreSQL connection serves currently open tables; local pending
notifications are bounded/coalesced. Triggers emit only a routing digest after
commit; rollback cannot publish. Missing triggers produce an explicit failure.
Each delivered frame rechecks account, table and evidence authorization.

Proof: `tests/test_tabular_live.py`, `tests/test_tabular_live_postgres.py`, the
progressive-cell test in `tests/test_assistant_tabular_document.py`, and public
stream/reconnect tests. The subsequent authorized FE wiring is recorded above;
final visual design and the full investor evidence/Standard rehearsal remain
separate from that integration proof.

Verification completed 21 September: **5,182 passed / seven skipped in 4m12s**
in the local regression tier. The isolated database suite passed **44 tests**;
the three focused real-PostgreSQL delivery tests also passed, including the
additional revoke-before-next-frame case. All six empty-database baseline tests
passed. Reports are `.codex/verification/tabular-live-{regression,postgres,delivery,baseline}.xml`.
The eight commit triggers are installed in the local development database
without changing user/file/table records. No hosted deployment or UI work was
performed.

This section supersedes historical descriptions below. UI/UX implementation
belongs to the FE team. This increment changes backend behaviour and generated
API types only; it does not authorize a new Tabular interface, a demo reseed or
automatic publication of firm knowledge. Shared Spaces remains retired.

### Contracts ready for FE adoption

| Interaction | Backend contract | FE responsibility |
| --- | --- | --- |
| Table identity and heading | `GET /v1/tabular/{id}/grid`; `tabular.subject_label` supplies “Loan proposal”, not `loan_proposal` | Use the supplied label; retain the table's identity and existing Assistant conversation. |
| Values and units | `columns[].data_type`, `format_config.currency/unit`, raw `cells[].value`, optional `display_value` | Align/format by type; do not guess a currency or treat a missing value as zero. Percent/ratio values use 1 = 100%. |
| Cell sources | `cells[].sources[]`: exact `vault_file_id`, version/hash when retained, page/sheet/cell location and quoted text | Open the exact source ID, never search for the latest file by name. No source means no invented citation. |
| Calculation inspection | `result_kind=calculation`, `basis`, and declared column calculation/dependencies | Display the recorded explanation. New calculations retain input labels/values/units at execution. Do not reconstruct an old result from newly corrected inputs. Historical generic explanations remain honestly limited. |
| Sorting | `POST /v1/tabular/{id}/grid/query`, `sorts=[{column_id,direction}]`, offset/limit | Sorting applies before pagination; missing values remain last in both directions. Unknown columns return 422. No user-run controls. |
| Corrected or incomplete work | `is_stale`, `execution_status`, error and cell revision; existing Assistant resource identity | Refresh the same grid after Assistant changes. Old retained values are not current completion. A table/document being produced is not professional approval. |
| Exact source opening | `GET /v1/vault/files/{id}` and `/download` | Detail now supports retained older versions; access is rechecked. Revoked, deleted or quarantined downloads remain unavailable. |
| Upload failure | `VaultFileInfo` and detail expose nullable `processing_issue={code,message,recovery}` | Show the professional explanation, not raw scanner output. `replace`, `retry`, and `contact_support` have distinct meanings. |
| Upload retry | Existing `POST /v1/vault/files/{id}/reindex` | Retains the same file/version and re-screens quarantine. Repeated concurrent requests reuse the pending attempt. The existing tenant-admin/owner gate is unchanged; do not offer retry to an unauthorized role. |

Owners can now see metadata for their own processing/rejected uploads in Vault
and exact file detail. This is not access to unsafe contents. Other people's
pending/rejected files remain hidden; the same ACL and ethical walls apply.
Content retrieval, downloads and the Assistant do not consume quarantine.

### PDF recovery

The previous raw `/OpenAction` rejection confused a local opening-page/zoom
destination with executable content. The scanner now checks PDF objects inside
the existing resource-/sandbox-bounded parser process. Explicit local opening
destinations pass; scripts, remote/automatic actions, action chains, attachments,
encryption, malformed structures and incomplete inspection do not. Compressed
objects and escaped names are tested. Configured ClamAV remains required.
Original bytes are never stripped or rewritten to make a file pass.

Twelve of the thirteen founder-uploaded PDFs completed security screening and
indexing in the existing account. `Initial Condition Institutional Documents.pdf`
contains an embedded C2PA Content Credentials attachment and remains unsupported
under the current embedded-file policy; this is not a claim that its attachment
is malicious. A copy without embedded attachments, or separately validated
support for that attachment format, is needed. All thirteen files have since
been moved to Trash; this work did not restore them. Their stored content hashes
still match the original bytes. No new user or demonstration data was created
in the development account.

### Firm Intelligence and document production

The connected controlled backend test now exercises actual PDF scanning and
isolated text extraction, source admission, calculations, a versioned Standard,
and the Assistant's document capability. Draft Standards do not enter context.
An activated blocking requirement prevents output; deliberate activation of a
revised requirement changes the evaluated basis. The resulting DOCX retains
the applied Standard versions/checks and displays them alongside source claims.
Expired versions no longer affect Tabular after leaving Assistant context.

A table-backed review draft follows the same verified-table production path
with or without Deal context. It no longer fails by creating a second legacy
deliverable with invalid acceptance requirements. It does not accept itself.

This test uses controlled extraction choices and explicitly mapped Standard
metrics. It is not proof that the live model selects every applicable Standard,
maps arbitrary custom questions correctly, or delivers a dependable overall
credit recommendation. The earlier live-model lender initial/revision evidence
remains separate. No Standard has been activated in the founder's firm.

### Remaining demonstration sign-off

The FE team must implement/adopt the interactions above, then rehearse the
connected browser story with explicitly designated demo data. The demo Standard
and its activation need explicit approval. Rehearsal must cover upload failure,
source opening, table correction/refresh, document return, reconnect/reload and
an unresolved requirement. Do not treat generated-contract checks or a controlled
service test as browser acceptance or independent CRE adjudication.

Verification sources: `tests/test_vault_malware_boundary.py`,
`tests/test_reindex_endpoint.py`, `tests/test_api_cre_tabular.py`,
`tests/test_assistant_tabular_document.py`, `tests/test_cre_tabular_engine.py`,
`tests/test_professional_production_instruction.py`,
`tests/test_workspace_integration_contract.py`, and the existing public-stream,
source-revision and authorization suites.

Final verification for this increment: **5,172 passed, seven skipped** in the
four-worker local regression tier (**3m57s**); **42 passed** in the isolated
PostgreSQL sharing/restart suite (**2m21s**). Backend lint, compile, application
type checks and targeted medium/high security checks passed. Backend and FE
OpenAPI snapshots are identical; generated FE contract and type checks pass.
Reports: `.codex/verification/demo-backend-20260920.xml` and
`.codex/verification/demo-postgres-20260920.xml`. The local tier deliberately
excludes hosted/infrastructure/integration/chaos gates; these counts do not
claim their completion.

## Deal read sharing — 14 September 2026

An owned Deal now exposes a restrained **Share Deal** action above the existing
Assistant. The owner selects an active firm colleague and the files to disclose,
then confirms once. No workspace creation, invitation membership assignment,
workspace switching or second Assistant is introduced.

The dialog explicitly states that conversations/other files remain private and
that editing/approval is not granted. A selected file version is pinned to the
owner's displayed confirmation, not silently replaced on query refresh. A
conflict keeps the selection visible, offers a fresh review and never retries
the grant automatically. Removal is immediate on subsequent protected reads.

The recipient sees the shared Deal in their own register. Their conversation
uses their own private account and the authorized shared sources. This first
scope does not expose the owner's Tabular, documents, production records or
private conversation; contributor and approval actions remain unavailable.

Verification uses `tests/test_deal_sharing.py` for actual API/file/Assistant
composition, `tests/test_deal_sharing_postgres.py` for real role/concurrency/RLS,
the `deal-sharing.test.tsx` component suite and `deal-sharing.spec.ts` WebKit
journey. Browser fixtures intercept responses only; they do not seed or share
anything in the empty development database. Full two-person browser acceptance
with real shared produced work is not claimed.

Current checks: 202 frontend tests passed; all three WebKit journeys passed
(sharing, document currentness, Shared Spaces retirement); frontend type/lint
and generated-contract checks passed. Backend regression: 5,118 passed, seven
skipped; PostgreSQL sharing/restart: 42 passed. Your development account remains
empty. The local database received only the new sharing table and forced tenant
policy, not demo records. No deployment or commit was performed.

## Earlier implementation boundary

The backend corrections and frontend adoption below are implemented in the two
local working trees. The reviewed OpenAPI snapshots are byte-identical and the
frontend uses regenerated types. This is integration work on the existing
surfaces, not the final Tabular visual design or a production release. The prior
write-permission blocker is resolved. No new schema was added by this tranche.

### Conversation and Tabular continuity

`ConversationSummary` and `ConversationDetail` now provide nullable `tabular_id`.
It identifies the table in persisted conversation context, not its selected
cells or internal authority objects. The canonical table authorization resolver
rechecks access before this identity is returned. Revoked, missing, inconsistent
or cross-workspace identities are omitted/null. Other people's conversations
remain private.

`GET /v1/conversations` accepts optional `tabular_id` and `deal_id` filters before
pagination. A table filter requires current table access in the requested
workspace. The frontend can therefore find a table's conversation without
guessing from the newest 100 general conversations.

The frontend carries this identity through API mapping, persisted conversation
loading, streaming and SidePeek. SidePeek resolves the saved table conversation
independently of cell selection and preserves draft/server-ID continuity.
History pagination tracks fetched pages rather than the size of the conversation
cache, so separately opening old conversations cannot skip history pages.

The existing Tabular renderer pages past 100 rows, clears selection across pages
and tables, and refreshes from the canonical grid after Assistant changes and
while durable execution continues. Hidden retained screens no longer overwrite
the active Assistant context. Direct table links resolve their authorized
workspace. Failed and stale cells remain visible; access errors cannot remain
hidden behind a workspace-switch loading state. No manual run/schema controls
were added.

### Settings contracts and persistence

Generated schemas now cover:

- `FirmProfileResponse`;
- `FirmSettingsResponse`, `FirmSettingsUpdate`, `FirmSettingsUpdatedResponse`;
- `FirmBillingResponse` and its period/token/user/agent breakdowns;
- `FirmOnboardingState`, `FirmOnboardingUpdate`;
- `FirmActivityResponse`, including the retained `immutable` flag;
- `AccountDeletionRequestResponse`, `AccountDeletionCancelResponse`, and
  `AccountDeletionStatusResponse`.

The frontend clients now use generated aliases instead of declaring
`enabled_industries`, `disabled_agents`, billing-user email or billing-agent name
as required response properties: those are not supplied. The real deletion
request statuses are `deletion_scheduled` and `already_pending`; cancellation
returns `deletion_cancelled`. Profile status includes `deletion_pending`.

Organization settings now merge partial branding changes into a fresh JSON
object and serialize updates under a row lock. Unrelated stored configuration
is preserved but excluded from the public settings response. Unsupported keys
and explicit top-level null values return 422 rather than succeeding silently.
Onboarding requires a real boolean rather than coercing the string `"false"`
to true. Profile/preference patches preserve other fields, reject null maps,
and validate nested professional preferences before writing.

### Frontend corrections implemented

1. `stale`/`stale_reason` are displayed alongside the preserved Assistant answer.
2. Tabular continuity, paging and durable refresh are connected as above.
3. Vault import reaches `/settings/connectors`; this does not prove live OAuth
   authorization/import with an external account.
4. `/settings/firm-intelligence` renders authorized Standard-candidate review,
   not account settings. Review is explicitly separate from policy activation.
   Full draft promotion and activation UI is not claimed by this change.
5. Historical workspace-management implementation was subsequently removed.
   Shared Spaces, switching, creation and workspace invitation grants must not
   be restored. Explicit Deal sharing is the collaboration boundary.
6. Account load/save errors are visible and recoverable. Partial profile,
   theme and timezone updates preserve unrelated fields; theme failure rolls
   back. Unsaved edits survive a rejected save.
7. The ineffective Working details toggle is removed. The unmounted onboarding
   checklist no longer invents industry/setup completion.
8. Organization, profile, onboarding and deletion contracts use regenerated
   aliases rather than obsolete hand-written response shapes.
9. The root render-error recovery action reloads the workspace. A local backend
   restart exposed that resetting the client error boundary alone retried the
   same rejected server content; a unit test covers the root recovery callback.

### Live Tabular failure found and corrected

The live lender-summary assignment initially failed exact-quotation validation:
the cell model replaced source line breaks with semicolons in `quoted_text`.
The cell instruction now explicitly requires contiguous verbatim quotations.
The verifier was not weakened. Regression tests accept the real multiline
excerpt and reject rewritten punctuation.

The Assistant also received a storage-sized grid which could truncate before
execution status or later lenders. Its model-only projection now preserves
execution state first and provides bounded, whole-subject previews. Pending
updates omit old values from the model result and present a link to the live
table through the existing `resource` result type, not a stale grid passed off
as the update's result. The public normalizer and reload projection are tested
on this exact return shape. Execution declares automatic completion separately
from professional acceptance. Full receipts remain in the private tool record;
the public result schema is unchanged.

The development fixture itself had inconsistent lender economics and invented
quotation text. The seeded document and cell values now share one fixture
definition, matched by filename rather than row position. Reseeding preserves
Assistant-created columns and subsequent corrections. Only seed-owned values
in the marked local showcase were repaired. The fixture remains synthetic.

### Authorized local database rebuild

The user selected backup/rebuild/reseed of `cyrenza_cre_enterprise`. The old
database was backed up and restored to a separate recovery database before the
active development database was rebuilt from baseline 001 and reseeded.

- Backup directory: `/Users/tumelorampai/Cyrenza-local-backups/workspace-integration-20260905.vWROxx`.
- Dump SHA-256: `de582d663ab350e9c109e18cd4aaa409bf9f4db3e46802e1d5d8f96f6fb871c9`.
- Retained recovery database: `cyrenza_restore_drill_20260905_integration_vwroxx`.
- Restored schema and row contents were compared; row ordering alone differed
  in plain dump output. The active database is the loopback PostgreSQL 15
  instance, not the separate Docker PostgreSQL service.
- `/readyz` returns ready on the rebuilt local stack. Development-only optional
  parser/antivirus gates do not constitute hosted production assurance.

## Verification and remaining acceptance

### Continuing local closure — 8 September 2026, later tranche

This continuation follows the verified 5,008-test tranche below; final combined
regression verification is still running as this entry is written.

- **CONC-002 closed:** Deal corrections require the inspected `updated_at`
  revision. The existing timestamp also versions ORM writes/deletes with a
  monotonic generator. Competing edits cannot silently overwrite each other;
  stale transactions roll back with a conflict. PostgreSQL tests exercise both
  concurrent API corrections and internal writers. No DDL/schema field added.
- Saved analysis, decision material and valuation now reauthorize their exact
  evidence before read/list/review. New production also checks the live actor
  and supporting evidence. Deal-document references resolve to their canonical
  Vault files and Deal walls. The obsolete Work-analysis route is removed;
  responses no longer report a supporting assignment as the stored owner.
- Removed the unused self-deactivation endpoint that reassigned spaces outside
  retention-aware deletion. Profile/preferences/password writes recheck account
  state under their lock. Firm administration checks the current stored role
  and active account, not only an earlier token claim. Bulk invitations repeat
  that check after each item commit. Historical malformed test fixtures were
  repaired to carry actual users and actual source-document records.
- Assistant capability authority no longer trusts its cached workspace role.
  Account state and membership are refreshed between tool calls. Firm admins
  cannot enter another person's personal space through the old role shortcut.
- Machine scopes cannot exercise reserved professional review, acceptance,
  publication, Standard promotion or final Decision authority.
- Query-scoped document retrieval no longer swallows embedding/search failures
  into empty passages. Failed source matching returns an explicit failure;
  an inconsistent returned document identity cannot become a citation.
- Workspaces and members use stable-ID pages (default 100, maximum 200). The
  existing frontend reads subsequent pages, preserves workspace sorting, rejects
  repeated cursors and fails explicitly on an incomplete fetch. No paging UI or
  new Spaces product is introduced. Unused workspace document/output counts
  are removed, including their queries, generated fields and frontend cache.
- Local sign-in refresh uses atomic GETDEL, verifies ticket ownership and checks
  the shared revocation marker. Revocation stays effective through refresh-token
  lifetime and fails closed on cache failure. Password changes cannot claim
  revoked sessions when that step fails. A real Redis concurrency/revocation
  test passes; this is not hosted identity acceptance or Redis-loss durability.
- Public contract: 174 documented and 184 hidden mounted operations. Snapshot
  SHA-256 is `81f46f0be72946385d37458f5333b7c7e2b6cedf12d65c518c540d35cfdbe00c`.
  Frontend generation/type-check passed, and 179 frontend tests passed.

Remaining internal scope is still recorded in the existing closure ledger;
pagination and historical retention/derived-result coverage are not declared
complete. No customer data, approvals, deployment, reseeding, commit or push
were performed by this continuation.

### Current local boundary — 8 September 2026

This section supersedes the older dated test counts below; those entries are
retained as history, not cumulative acceptance or a production claim.

- The final broad backend run passed **5,008 tests**, with seven explicit
  skips and five PDF-library warnings, in 238 seconds. This includes the
  ingestion-effect fence, connector HTTP/credential boundaries and legacy
  Assistant/Firm Intelligence contraction. No hosted release is implied.
- The broad PostgreSQL run passed **35 checks**, with the dedicated-role test
  unconfigured there. The configured dedicated-role test passed separately.
  Real Redis owner-token expiry/replacement protection also passed.
- The actual local Vault infrastructure journey passed after the effect-fence
  correction: quarantine, current ClamAV scan, OCR, vector indexing, exact-byte
  download, versioned-object recovery and vector backup/delete/restore. It used
  a separate temporary vector server (port 18080), isolated test PostgreSQL and
  uniquely named test buckets—not development evidence. Earlier scanner-startup
  and stale-signature failures were not counted as passes; current definitions
  were loaded without weakening the freshness requirement. The test used
  deterministic four-dimensional embeddings and macOS resource isolation, not
  a real embedding provider or Linux bubblewrap/seccomp acceptance.
- **175 frontend tests across 37 files passed**. Generated contract comparison
  and frontend type-check passed. This continuation makes no final UI redesign.
- Backend/frontend OpenAPI snapshot SHA-256 is
  `9672f8440250fed4fb590cb065fcb54226b2c9eac326ff97ba6063c70d8c0f78`.
  The actual runtime exposes 175 documented and 185 hidden operations. Hidden
  routes remain callable; they are not counted as retired.
- Account write checks now revalidate before Assistant start/final persistence.
  Service API keys cannot administer workspace membership or ownership.
- Retrieval distinguishes unavailable semantic search from a genuinely empty
  result. Filename-only fallback remains usable but explicitly degraded. The
  frontend no longer presents that failure as “no matching documents.”
- Connector writes retain a PostgreSQL connection-owned lock across per-file
  commits. Connection loss fences the old session instead of allowing it to
  reconnect under a successor. Periodic recovery does not rewrite live receipts
  and pages beyond busy imports. Terminal jobs do not execute twice.
- Full-source watermarks advance only on successful complete scans and only
  to the scan start. Partial, selected and changed-scope imports do not advance
  the global watermark. Explicit file selections bypass incremental cutoffs.
- Google Drive, OneDrive, Gmail and Outlook no longer silently skip failed
  downloads or capped listings. Download bytes are bounded during reading;
  each redirect is validated, and OAuth headers/cookies do not follow signed
  download URLs. Graph continuation links cannot leave the Graph API origin.
  Provider page continuation, broader connector bounds, DNS/egress enforcement
  in the hosted environment and real-account acceptance remain open.
- Each import HTTP request now reloads the exact active connection before
  dispatch. Credential rotation replaces the OAuth header; disconnection blocks
  subsequent pages and signed downloads. Signed downloads still receive no
  OAuth header. Runtime licensed credentials require a workspace and cannot
  silently select credentials from another one. An already-dispatched external
  request is not retroactively cancelled by this pre-dispatch check.
- Removed the unused automatic-artifact corpus retrieval wrapper, generated-
  work ranking boosts, edit-inferred quality grading, disabled settings lookup,
  duplicate house-style prompt renderer and stale production CRUD instructions.
  Firm conventions still arrive through the versioned context envelope;
  canonical Standards, published Precedent and Performance Learning remain.
  Dormant historical schema columns are not claimed removed.
- Document ingestion now checks and locks its current lease before object
  promotion and vector replacement, not only at the final database commit.
  Real PostgreSQL proves concurrent claim, takeover, old-generation denial and
  protected-effect serialization. External-store/process-death windows still
  need process-death/fault acceptance beyond the successful restore journey;
  database locks are not distributed atomicity.
- The backend was restarted with the corrected local runtime and `/readyz`
  returned 200/ready. Authenticated reads confirmed one workspace and zero
  Deals, tables, Vault files, folders and conversations. It was not reseeded.
- Compilation, Ruff, Mypy (373 source files), medium/high Bandit checks and
  dependency audit passed. The editable local application is not a published
  dependency in the vulnerability database. The temporary vector server and
  test PostgreSQL were stopped; the canonical backend and development data
  services remain running. No files in the user's workspace were deleted.

The unchanged professional-depth gate remains **two modeled Tabular cases,
four document fixtures, zero permissioned independently adjudicated cases,
production_ready false**. Retention disposition is still unapproved. US is
only the requested geography; no exact hosted target, provisioning, deployment,
provider promotion or customer-data release is authorized.

### Finalized local checks in the continuing closure tranche — 7 September 2026

- **4,980 backend tests passed**, seven explicit skips and five existing PDF
  library warnings, in 134 seconds. This run includes the corrected document
  handoff, folder retries, context retry contract and professional-completion
  depth gate. The last CLI fixture-label change was checked separately.
- **174 frontend tests across 37 files passed**, along with type-check and
  contract verification. The production Next build passed. A real local WebKit
  test proved nonce-matched framework/theme scripts, rendering without page
  errors, a blocked parser-inserted untrusted script, nonce rotation, and the
  Auth0 login redirect. This is not hosted identity acceptance.
- The production CSP now has no script `unsafe-inline` or `unsafe-eval` and no
  localhost/tunnel network grants. Styles still use inline allowance for the
  existing component system; dependency/egress restrictions remain under review.
  The existing Auth0 proxy carries the nonce; no second authentication proxy
  or application surface was introduced.
- **34 real PostgreSQL checks passed** in the broad run (dedicated-role check
  separately unconfigured there); the configured dedicated-role check then
  passed. A later 32-test database/clean-baseline subset also passed. Failed or
  skipped infrastructure attempts were not counted: the earlier temporary
  cluster disappeared after a machine restart, and a new isolated test cluster
  was initialized. Development data was not rebuilt or reseeded.
- The development PostgreSQL server was restarted in place. Its stale PID file
  referred to a non-PostgreSQL process after restart and was preserved separately
  before startup. Authenticated local reads confirmed one empty workspace:
  zero Deals, tables, conversations and Vault files. `/readyz` returned 200/ready.
- The public contract now requires `Idempotency-Key` on Deal-context establishment.
  Frontend retries preserve that instruction key and reuse successful uploaded
  file handles within the form. Changed instructions get a new key. Replays
  recheck current access; the private receipt is not exposed as Deal metadata.
  Backend/frontend snapshot SHA-256 is
  `06d50719862b9150d38848826aeb17a9a8dea00d64aa788d5e4a78ed200dfe16`.
- Folder items use stable upload reservation IDs. Initial processing handoff is
  created within the storage transaction and reused by single/bulk/folder/Vault
  promotion/connector callers. Controlled storage failures and lost responses
  preserve the same file IDs and one receipt per source. Concurrent PostgreSQL
  tests prove same-item replay and sequential version numbering.
- Correction memory now checks the current active account and exact owned
  conversation. The visible UUID-to-filename cleanup uses full file ACL/wall
  authorization rather than tenant identity alone.
- Executed the existing public Nuance lease plus controlled rent-roll manifest
  from its byte-locked source files without a model. Both cases ran; diagnostic
  field/numeric/source metrics passed their known fixture expectations. They
  remain **public/controlled, not permissioned independent adjudication**, and
  production readiness remains false. The older metric-only command now labels
  its saved observations explicitly; it is not a live OCR/RAG result.

The user does not yet know the required retention schedule. A
[review proposal](../runbooks/account_deletion_retention.md) now separates access,
private data and retained firm records without inventing retention durations.
It is not an approved policy. No production deployment, customer release,
signing key, provider promotion, account ownership transfer or reseeding occurred.

### Additional local closure — 7 September 2026

- User clarified **US target, DO NOT DEPLOY**. No cloud provisioning, model
  promotion, production signing identity or hosted customer-data acceptance is
  authorized. The exact cloud/account/region and operator-controlled keys remain
  to be supplied, along with contracted rates and permissioned adjudicated cases.
- Removed four generic outcome endpoints and their read models/serializers that
  bypassed governed Performance Learning. Removed five duplicate underwriting
  aliases after migrating tests to existing analysis routes. Runtime count is
  **178 documented + 189 undocumented operations**. No public schema changed.
- Deal-context duplicate detection no longer returns a walled Deal's identity.
  Performance publication rechecks its baseline and subsequent Deal references.
  PostgreSQL negative tests cover known-ID admission and restricted baseline use.
- Provider receipts now reserve capacity before deployed calls under a short
  firm lock. Concurrent PostgreSQL admission, failed/unknown reservation retention,
  exact rates and release of reported unused capacity are tested. Bounds remain
  conservative and need real-provider calibration; this is not a claim of final
  spending/invoice assurance. CoStar now uses the same egress/receipt boundary and
  reports HTTP/response failures explicitly instead of returning no results.
- Old pending-upload reconciliation preserves identities as failed, rather than
  deleting them and orphaning uploaded bytes. Active writer locks are skipped.
  Trash purge rechecks deletion eligibility under lock so a restored object is
  not removed using an old enumeration result.
- Maintenance callbacks serialize per firm across processes via the existing
  PostgreSQL connection/lock facility. Cancellation releases coordination;
  callback-spawned jobs continue using their existing durable leases.
- Fixed double-counting rent-roll rent when operating-statement rental income
  already exists, and stopped replacing explicit zero NOI with a fallback sum.
  Controlled numerical tests pass; this does not promote any CRE readiness gate.
- Model and customer-release manifests now require Ed25519 signatures from
  deployment-configured public keys. Self-supplied bundle keys are not trusted;
  tampering and key revocation fail closed. Customer releases require full exact
  commit hashes. Test signing keys are ephemeral test-only identities.

The readiness reports were rerun: **two modeled Tabular cases, four document
fixtures, zero permissioned independently adjudicated cases; production_ready
remains false**. Tests and signatures cannot manufacture professional evidence.
The final frozen-tree regression and PostgreSQL verification are in progress;
older passing counts below do not cover every change in this section.

### Continued retention, billing and import closure — 7 September 2026

- Immutable activity is archived in place in the existing store. Removed the
  executable reference to a nonexistent archive table; no substitute store was
  added. Daily retention steps commit independently and roll back failure before
  later steps. PostgreSQL proves original audit content and timestamps survive.
- Replaced bulk Artifact SQL deletion with bounded per-object retention checks,
  main/preview storage erasure and retryable row preservation. References from
  production, version lineage and saved answers prevent deletion. The same
  guard protects direct soft deletion and account cleanup. New document writes
  capture the storage backend/location fingerprint in existing metadata;
  unknown or changed historical locations require explicit disposition.
- Preview generation rechecks a live document under its row lock and cannot
  recreate a preview after deletion. It restores the caller's tenant scope.
  This is optional-preview safety, not guaranteed preview delivery after every
  process interruption or uncommitted document creation.
- Expired memory cleanup now removes the exact searchable correction before
  its SQL identity; provider failure preserves the record for retry. Current
  corrections stay independent from older expired entries.
- Usage recording requires a stable execution/message identity. Database
  ON CONFLICT handles replays without transaction aborts or double counting.
  PostgreSQL proves concurrent month rollover and concurrent duplicate billing.
- Committed usage carries its own metering delivery state; no duplicate outbox
  table or billing service was added. Customer, event identity and timestamp
  remain fixed through retry. PostgreSQL proves uncommitted/rolled-back usage
  is not delivered and concurrent drainers dispatch once. Failed delivery uses
  backoff; unresolved events after 23 hours or credential changes require
  reconciliation, not automatic resubmission. Account cleanup preserves them.
  This follows [Stripe's at-least-24-hour event uniqueness contract](https://docs.stripe.com/api/billing/meter-event/create),
  not a claim of unlimited exactly-once external delivery. No real Stripe call
  was made during verification.
- A slow older scan no longer becomes current after a newer document version.
  The existing version chain serializes currentness; the highest clean version
  wins. PostgreSQL proves version 3 completing before version 2 leaves only
  version 3 current and invalidates the previous source once.
- Early request byte limits reject oversized declared bodies before dispatch
  and count actual chunks even when Content-Length is absent or false. Default
  non-multipart allowance is 4 MiB; multipart uses the existing file/bulk
  allowance. Complete nested-schema/decode-depth stress coverage is still open.

Verification checkpoint: **4,968 backend tests passed, seven explicit skips**,
five existing PDF warnings, in 262 seconds. **30 PostgreSQL tests passed**;
the separate dedicated-role test was not configured in that run. This checkpoint
predates the last body-limit/memory-retention additions, whose focused tests pass;
final regression remains required. Full Mypy, Ruff and compilation pass at the
recorded checkpoints. REC-005, BILL-001 and BILL-003 are now closed on their
specific tested criteria, not as platform-wide completion claims.

The user will provide hosted authorization/provider arrangements and permissioned
CRE evidence. No particular hosted environment, deployment, provider contract,
retention-disposition policy or independent professional adjudication is implied
by that commitment. Those concrete inputs remain required. Other open ledger
items remain open; no UI change or development population is authorized here.

### Connector import reservation and interruption recovery — 7 September 2026

- PostgreSQL serializes reservation of each connector resource across concurrent
  attempts, including its first version. Source lookup includes quarantined
  versions rather than only the latest clean version, and filters the source
  identity in SQL instead of loading all workspace files.
- Failed or interrupted uploads reuse their reserved file identity and storage
  key. Quarantine status and its ingestion receipt commit together. A failure
  before that commit leaves a pending reservation, which the connector can retry;
  this is not a claim that unreceived provider bytes recover without refetching.
- Unchanged rejected bytes retain their rejection. Retrying does not reset the
  malware decision or create another copy of the same source version.
- Local folder manifests and connected imports now use the same hierarchy
  resolver. Folder creation flushes within the caller's transaction rather than
  committing mid-import. Concurrent creates share the existing workspace lock;
  account authorization is checked before that lock, matching cleanup lock order.
  The direct folder endpoint explicitly commits its completed write.
- The PostgreSQL regression first reproduced duplicate source files and folders.
  It now proves four simultaneous imports of one resource produce one identity,
  one blob write and one ingestion receipt. It also proves distinct resources
  with identical bytes remain distinct while sharing one newly created hierarchy.
- Controlled interruption tests cover cancelled upload, failed receipt commit,
  failed storage retry, quarantined-version retry and rejected-content retry.
  Folder rollback proves the hierarchy helper cannot commit the caller's work.
- Verification: **4,957 backend regression tests passed, seven explicit skips**,
  five existing PDF-library warnings, in 230 seconds. The separate PostgreSQL
  suite passed 25 tests; its dedicated-role check was then configured separately
  and passed, for **26 PostgreSQL checks passed**. The strengthened different-source
  concurrency case also passed afterward. Ruff, compilation, all-backend Mypy,
  OpenAPI lock and byte-identical frontend snapshot checks pass.
- The checked backend was restarted locally: `/readyz` returned 200/ready.
  Authenticated reads found one workspace and zero Deals, conversations, Vault
  files/folders, Tabular tables and artifacts. The retired contract returns 404.
  The isolated PostgreSQL test server was stopped; no development data was added.

REC-003 remains **in progress**. These are canonical-path reservation guarantees,
not a new database uniqueness constraint over every writer. Commit-time connector
lease fencing, out-of-order version promotion, local-manifest interruption coverage
and real hosted-provider recovery still need proof/closure. Complete retention/data
coverage, remaining legacy routes, concurrent spending controls, hosted assurance
and independently adjudicated CRE production remain open. No UI, schema, public
API or product model was added; the development workspace was not populated.

### Account write boundaries and first route retirement — 7 September 2026

- Existing mutation authorization now checks the current account, including
  pending deletion, suspension and the irreversible-cleanup marker. A cached
  Assistant workspace role cannot skip that check. Actual direct/connector
  upload reservation and generated-artifact persistence also check the account.
- The shared account-row lock serializes guarded writes with cleanup's exclusive
  preflight/start. PostgreSQL proves cleanup waits for an active write and the
  reused writer session is denied after cleanup starts. Long-running request
  contention and all unguarded/background write paths are still not closed.
- Pending/quarantined upload records defer cleanup before external deletion.
  These records bridge the gap between committed upload reservation and its
  external storage/ingestion work. Import attempts from an account in cleanup
  cannot create folders or write file bytes through the guarded import path.
- Auth0 pending-deletion identities may authenticate only for account profile,
  deletion status and cancellation. Those reads do not reprovision workspaces,
  resync profiles, reactivate the account or grant work access. The existing
  cancellation service still refuses after irreversible cleanup has begun.
  This is code-tested, not a claim of hosted Auth0/browser acceptance.
- Removed the unused `/professional-work/contract` endpoint, response model and
  imports. Its old dashboard/Deal Room composition is no longer executable.
  The router now has **178 documented and 198 undocumented operations**; the
  other compatibility routes are still tracked under ARCH-003, not waived.
- Direct storage/authority tests now create real actor fixtures instead of
  treating a string user ID as authority. No development data is seeded by tests.

No product model, Spaces UI, Deal invitations or public response shape changed.
Full lifecycle, provider spending, import idempotency and hosted assurance remain
separate open boundaries.

### Deletion recovery — 7 September 2026

- Cleanup leases now return unique ownership tokens. Acquisition/reclamation is
  atomic; renewal and release require that same token. Lock release no longer
  commits the cleanup transaction implicitly. Cancellation rolls back before
  cleanup releases its lease, so it cannot commit partially deleted SQL rows.
- `UserRow.deletion_started_at` records the irreversible start outside editable
  profile data. A failed cleanup retains rows for retry and cannot be cancelled
  back into an active account after some external content may have been deleted.
  Upload checks also block during the gap between those retry attempts.
- Provider errors and partial vector deletion now raise instead of returning
  zero. Successful document and memory deletion verifies that matching records
  are absent. Existing memory rows are retained until their searchable copies
  have been removed. Personal output referenced by another workspace defers
  account purge before external deletion.
- PostgreSQL proved one concurrent lease owner, stale-owner renewal/release
  denial, cancellation rollback and subsequent successful retry. The complete
  configured PostgreSQL selection passed **24 tests** on the 6 September code.
- Two live Weaviate tests passed using uniquely named disposable collections:
  document/memory removal is idempotent and preserves other users and firms.
  The test collections were removed afterward; the development corpus was not
  used or populated.
- The reviewed public contract change is only the account-deletion description:
  the waiting period is subject to retention and cancellation ends when cleanup
  starts. Backend/frontend snapshots and generated types were synchronized.
- The two additive local columns were applied after a backup without rebuilding
  the active database. Its firm sign-in and empty personal workspace remain.
- Final 7 September verification: **4,940 backend tests passed**, seven explicit
  skips and five existing PDF warnings, in 267 seconds. The initial full run
  caught a stale output fixture, missing tenant-denial tests for the new vector
  methods, and the changed API description; those were corrected before this
  clean rerun. The focused denial/recovery group passed 98 tests.
- Frontend verification: **173 tests passed across 37 files**, generated contract
  check and TypeScript passed. Backend Mypy, Ruff, compilation and diff checks
  passed. Snapshot file SHA-256 is
  `658a1dbd6788823e7c4699542953085686cc4d390e977159deb718ae3b86d1b2` in both repositories.
- The two targeted PostgreSQL retention/recovery tests passed again on
  7 September, followed by six documentation/release/contract checks. The isolated
  PostgreSQL cluster was stopped. Local readiness is true and authenticated
  product data was not added by verification.

DATA-004 and REC-006 remain open: no complete all-writer fence, full historical
personal-data inventory, provider-backup erasure, hosted identity cancellation
journey or universal retained-record disposition is claimed. A failed cleanup
is recoverable, not reversible; deleted external bytes cannot be restored by a
database rollback. No new UI, product abstraction or production deployment was
introduced.

### Worker isolation and deletion safety — 6 September 2026

- Removed all 123 blanket worker RLS policies. The existing worker session pins
  one firm across commits; it refuses an absent or conflicting tenant. Bounded
  firm-ID discovery uses the existing identity role, then maintenance runs one
  firm at a time. The baseline checksum reflects the removed policies.
- Dedicated PostgreSQL roles prove cross-firm read/write/delete and job-claim
  denial, plus recovery for both firms. The general PostgreSQL test fixture had
  relied on the removed global worker privilege to seed two firms; it now binds
  each fixture tenant explicitly. The corrected general selection passed 21
  tests with one dedicated-role case unconfigured; the separate dedicated-role
  run passed against its explicitly configured isolated database.
- The existing migration identity applied the policy-only correction to the
  backed-up local database without rebuilding or reseeding it. Startup reports
  137 expected policies over 123 protected tables and no worker bypasses. The
  backend is ready and the development workspace remains empty.
- Account deletion checks pending status, the waiting period, shared ownership,
  retained links and source uses before irreversible cleanup. A deferred
  account stays pending; eligible empty personal accounts can be removed without
  deleting another user's data or stopping other pending requests.
- Expired Vault trash checks retained source references before blob/vector
  deletion. A database CASCADE or SET NULL is not permission to discard evidence.
- This is **not complete account-deletion acceptance**. Full personal-data
  coverage, retained-record disposition, renewable purge fencing, concurrent
  writer coverage and cross-store recovery remain open under DATA-004/REC-006.
  No retention duration, automatic ownership transfer or new UI was invented.
- Final sharded backend regression: **4,917 passed**, seven explicit skips and
  five existing PDF warnings, in 129 seconds. Full Mypy, Ruff, compilation,
  diff checks and the unchanged backend/frontend snapshot comparison pass.
  The subsequent 52-test policy/documentation/lifecycle check also passed.
- The final complete PostgreSQL selection, with all dedicated-role URLs
  configured, passed **23 tests with no skips**. It includes the additional
  retention preflight and empty-personal-account deletion under real foreign
  keys. The isolated test cluster was stopped after verification.

### Platform stabilization — 6 September 2026

- Corrected the nine full-backend type-check errors without disabling checks or
  removing stream cancellation. Full backend Mypy and Ruff pass.
- Internal table acceptance requires the inspected basis fingerprint. The
  server compares current material after the existing authority lock and stores
  the exact accepted basis in existing snapshot/activity records. Later changes
  do not inherit approval. PostgreSQL proves stale acceptance waits for a
  concurrent correction and then returns a conflict. This is not new UI, a
  sharing grant, or an assertion that every authority boundary is closed.
- Account exports reauthorize saved conversations, owned files/folders and
  derived artifacts. An export cannot restore content whose ordinary access was
  revoked. Complete purge/retention and in-flight export revocation remain open.
- Replaced the frontend's static Vite/Express container with the actual Next.js
  standalone server. A clean Docker build passed without local environment
  files. The image started as `nextjs`, returned HTTP 200 for its static asset,
  and became healthy. Admin, Learn, marketing and local secret files were absent
  from the runtime. The smoke container was stopped after verification.
- Image tested: `cyrenza-workspace:local-stabilization-20260906`, manifest-list
  digest `sha256:e5363a44cab02a55a2c246df6aebb7b0997976615e6f1e204d1829ac348ef290`.
  Auth0 configuration is deliberately not baked into the image; build warnings
  about absent identity configuration do not constitute hosted acceptance.
- Frontend regression: **173 passed across 37 files**, type-check and generated
  contract check passed. The public backend/frontend snapshots remain unchanged.
- The first sharded backend regression reported 4,900 passed, seven skipped,
  and one old production fixture missing its inspected acceptance basis. That
  fixture was corrected; the focused 59-test acceptance/production rerun passed.
  Final sharded regression passed **4,907 tests**, with seven explicitly skipped
  tests and five existing PDF-library warnings, in 133 seconds. No failures.
- The complete disposable PostgreSQL selection subsequently passed **21 tests**,
  with one dedicated-role case skipped because its separate role URLs were not
  configured. Five connector-lock tests passed against isolated Redis, including
  the real old-owner/new-owner case. These do not close the worker-role bypass.

The development workspace remains empty. No showcase was recreated, and no
product screen, Deal collaboration model, customer deployment or model approval
was introduced by this tranche.

### Active stream follow-up — 6 September 2026

`security.derived_access.guard_stream_output` now wraps public live output
before Redis accumulation and wraps resumed output after reading replay
events. It uses fresh, short tenant-bound reads before every public data frame,
not the long-running request's ORM identity map. User/tenant status, workspace
membership, API-key revocation/expiry/scope reduction and the recorded material
basis are rechecked. Vault checks are batched by workspace.

Complete source identity sets travel privately from capability execution into
the public projection before raw-result truncation. The normalizer does not
expose them; both live and persisted results retain the same bounded public
contract. `ACCESS_REVOKED` is terminal/nonrecoverable and clears cached frontend
conversation content. `ACCESS_CHECK_FAILED` safely stops on an authorization
outage without claiming revocation. Non-streaming JSON also withholds previously
collected content when the guard denies final delivery.

As of 9 September, explicit execution cancellation reaches the provider and tool
executor; closing an HTTP delivery connection only detaches its reader.
Already-dispatched durable work remains subject to its own execution
authority; this change does not roll back committed effects or recall context
already sent to a provider.

The existing Stop button now sends the authenticated stream-cancellation request
before aborting delivery. A failed acknowledgement preserves the connection and
recovery state. A running snapshot on reload reattaches through the existing
resume endpoint and public handlers; it must not be declared interrupted or
resubmitted as a new instruction. This is not whole-assignment process-restart
recovery, and Stop is not a rollback of already-queued durable Tabular work.

Verification for this increment (9 September): all 185 frontend unit tests
passed across 38 files in 7.14 seconds; workspace type checking and generated
contract verification passed. The authenticated backend proxy now forwards
`X-Stream-ID` before the first token; a streaming proxy test proves it without
exposing the server credential. Unexpected EOF is recoverable, and reload of an
active turn reuses the existing handlers. Browser and hosted acceptance were
not run for this increment.

Verification so far:

- Test-first coverage for file/member/user revocation between frames,
  authorization outages, fresh snapshot evidence, live HTTP integration,
  hidden source identities and non-streaming withholding.
- Isolated PostgreSQL 15/RLS test passed for revocation committed between two
  frames. The temporary cluster does not use the development database.
- Two live normal Assistant requests passed, most recently 24 live and 24
  replay events, with durable conversation title and complete reload.
- Full frontend regression: 169 passed across 36 files. A late error from an
  old stream clears only its own conversation, never a newer active one. The history test was
  updated to the current `Find in history` label and exact open action; no
  concurrent UI composition was reverted. Stream-revocation handling is tested.
- First full backend run: 4,898 passed, 46 skipped, one exception-documentation
  check failure. The catch's fail-closed rationale was documented. The full
  rerun passed **4,900 tests**, with 46 skipped and five existing PDF-library
  warnings. Subsequent replay/cancellation/keepalive tests passed in a 23-test
  focused run. TypeScript, targeted lint, compilation and OpenAPI checks pass.
- PostgreSQL/RLS read-revocation and active-frame tests both passed after the
  Vault batching change. The isolated test cluster was stopped afterward.

Limits: a commit after a frame's access check can race that one network send;
the next frame rechecks. Already delivered bytes, open document viewers,
provider-held context, session-token revocation and all durable-job authority
races are not covered by this proof. Large-workspace/concurrent-stream cost and
latency need acceptance before hosted release. Professional depth and the
permissioned CRE corpus remain a separate major gap; release/provider assurance
work remains deferred. This tranche adds no new public API or product module.

### Source currentness and revocation follow-up

- Fixed independent source replacement exiting early when no DealDocument
  existed. Independent Tabular rows/dependents, message receipts and sourced
  artifacts now become stale without rewriting the accepted historical basis.
- Context receipts retain the Vault document ID as well as the retrieved chunk
  ID. Both participate in the receipt fingerprint.
- Saved conversations and their titles, follow-up instructions, snapshot
  recovery, reconnect entry and produced-document reads/catalogs recheck their
  recorded evidence through existing canonical authorization guards.
- New-conversation SSE metadata binds the actual conversation ID when emitted;
  old metadata can resolve it through the persisted snapshot.
- Frontend denial handling clears cached conversation results and stops the
  local stream. A table denial also clears SidePeek. Fixed the error adapter
  incorrectly changing backend 403 responses into 401 errors.
- The browser journey uploads a new **synthetic** source version through real
  ingestion, observes stale table cells and an unchanged old answer with its
  warning, then adds a temporary wall only on the synthetic test subject.
  It proves the table/SidePeek are withheld and history cannot disclose the
  result, then deactivates that wall and verifies access returns. No customer
  evidence, real Deal wall or workspace membership is modified.
- Negative tests proved this source revocation boundary on isolated PostgreSQL
  15 with the baseline and RLS enabled. The separate test server on port 55439
  was stopped afterward; the active development database was untouched.
- Full backend regression after fixture corrections: **4,889 passed, 45
  skipped**, five existing PDF-library warnings, in 454 seconds. A subsequently
  added accumulator-identity test passed in a 30-test focused run.
- Subsequent focused boundary regression: **108 passed**, including the fix
  for historical sources whose `source_id` denotes an internal evidence record
  while `vault_file_id` denotes the actual file. Authorization uses the explicit
  Vault identity, not a guessed interpretation of the internal record ID.
- Frontend regression after denial-cache/error-status corrections: **167 tests
  passed across 36 files**. Concurrent frontend composition changes to Spaces
  and settings tabs were preserved; browser selectors were updated to those
  actual controls rather than reverting the UI.
- Final authenticated browser smoke: **11 passed, 1 explicitly skipped** (the
  paid live-model update). The new real-ingestion/source-replacement and
  revoke/restore journey passes alongside table continuity, paging, saved stale
  warnings and current Spaces/settings controls. Backend readiness is true;
  backend/frontend OpenAPI snapshots remain byte-identical.
- The first full run reported ten failures. They were corrected, not waived:
  nonexistent source/artifact/workspace fixtures, a display-only manifest
  mistaken for a source receipt, the Assistant prompt length budget, and the
  reduced router-query count. The clean full rerun above followed.

This proves read/reload/turn-entry revocation, not every frame of an ongoing
stream or erasure of content already delivered. Complete historical receipt
coverage and already-open document-viewer revocation remain unproven. No such
broader security guarantee follows from these tests.

Backend verification for this tranche:

- Full local regression: **4,876 passed, 46 skipped**, with five existing PDF
  library deprecation warnings. No failures.
- Focused integration run: **105 passed** across profiles, firm settings,
  workspace/invitation boundaries, conversations and public streaming.
- Static checks, compilation, targeted type checks and OpenAPI lock check pass.
- Subsequent focused backend regression after live Tabular corrections:
  **108 passed**. The full 4,876-test run predates those last corrections.
- Frontend unit/component tests: **157 passed across 33 files**. Type-check,
  targeted lint, contract generation/check and both repository diff checks pass.
  Existing React test warnings remain; this is not a warning-free UI claim.
- Direct browser checks proved sourced summaries updated the same table and
  were identical after reload, and Vault import reached connected-source settings.
- **11 browser journeys passed**, including the opt-in live model-backed table
  update, verified non-stale cell completion, saved table reference and identical
  displayed values after reload. Other journeys cover workspace membership,
  role change, ownership transfer/back, removal, archive/restore and preservation
  of the personal workspace. This proves transport/persistence and the
  controlled assignment, not general professional quality. The live Assistant
  incorrectly described human review as necessary to finish execution; its
  capability status and instructions were tightened afterward. A fresh live
  follow-up then correctly stated automatic completion, shortened all three
  summaries, and preserved the result reference. This is one observed correction,
  not evidence that all future Assistant explanations will be correct.
- Final browser smoke after the root recovery-control change: **10 passed,
  1 explicitly skipped** (the paid model-backed test was not repeated in that
  last smoke run; its passing run and subsequent direct follow-up are above).
- The rebuilt PostgreSQL baseline runs, but the full disposable `real_db` suite
  has not been rerun here. Hosted identity and live connector acceptance remain
  separate from local-development authentication.

Still do not infer complete product acceptance from these checks. Further
browser proof must include:

- New instruction → result → source revision → visible out-of-date notice;
- Deal instruction → result → correction → reload;
- Vault import, folder/file operations and permissions;
- full governance publication and restricted actions for the correct firm role;
- cross-workspace evidence denial and access revocation during active work;
- profile/theme/timezone save and reload, failure recovery, and deletion
  request/repeated request/cancellation.

The deferred production-environment work remains deferred. No hosted release,
customer-data approval, model promotion, empirical CRE readiness or final
Tabular UI completion is implied by these integration fixes.

### Standalone draft restart recovery — 13 September 2026

An interrupted Assistant turn can now recover a standalone draft that was
committed before its result or continuation checkpoint reached the original
process. This uses the existing document result, conversation, stream and
artifact identities. The recovered result is emitted through the normal public
stream projection; the frontend must not generate or submit the draft again.
Recovery does not accept or approve it. Missing, ambiguous, changed or
unauthorized material prevents automatic continuation.

Artifact detail responses omit completion receipts, storage fingerprints,
content hashes and private inherited-access references. Those remain stored
internally for verification. No new visible progress controls, workflow screens,
document ownership model or frontend endpoint is required.

The generated frontend contract and workspace type checks pass. Backend proof
includes 40 isolated PostgreSQL restart/role tests, actual child-process death
on both sides of the tool-result snapshot, one original DOCX identity, and the
restored public document event. The broad local backend selection passed 5,111
tests with seven skipped. This is not a new browser acceptance run or proof of
general multi-capability assignment recovery; governed document chains and
other uncertain effects remain outside this completed boundary.

### Current table documents and reopen checks — 13 September 2026

Standalone and assignment-bound production now honor supplied table references
and preserve the table's exact values and cell/source claims in a working
document. A draft does not require invented schedule acceptance, and does not
accept itself. Existing accepted-output gates are unchanged. Changed evidence
or cell values during rendering returns an explicit conflict rather than a
current document result.

`ArtifactFullViewModal` fetches current authorized metadata before displaying
bytes, cached inline content or an embed. Outdated documents remain readable
with a restrained warning. A failed access check hides content and the download
action. Late responses for a previous document cannot replace the current one.
The cold `/home?conversation=...` route waits for workspace resolution before
starting its scoped conversation read; the link is not discarded during
initial hydration.

The new WebKit `document-currentness.spec.ts` covers a cold conversation result,
normal viewing, reopening after source change, and denied reopening without
fetching the old bytes. It uses browser-intercepted controlled responses and
does not populate the live development database. This is UI integration proof,
not actual backend revocation, full customer acceptance or continuous
authorization of an already-open viewer. Backend tests separately prove source
access and document invalidation at the production handoff.

Final verification: 189 frontend unit/component tests, the one controlled
WebKit journey, frontend type/contract/lint checks, 5,121 broad local backend
tests (seven skipped), and 40 isolated PostgreSQL restart/role tests passed.
The local backend and workspace were restarted; Weaviate was restored using
its existing container and volume. No development Deals, files or conversations
were added. This is local readiness, not hosted release authorization.

### Personal settings boundary — 13 September 2026

Personal settings now contain Account and Connected sources only. The username
editor and its submission state were removed; name changes use the existing
profile fields without overwriting legacy login identifiers. A narrower,
unboxed personal form replaces the wide stack of card containers.

Standards review is reached from the Standards library for principals with the
existing review eligibility. Its backend authority was not widened or replaced.
Shared-space management is outside personal settings tabs. The sidebar omits
the empty Spaces section, but preserves active shared work. The account menu
checks the existing archived-inclusive list on open, keeping restore/management
reachable when only archived shared spaces remain. No records were moved,
archived, deleted or implicitly shared. Shared-space setup and its backend
remain until the explicitly approved Deal-level replacement is verified.

Deletion copy now describes a request subject to the waiting period and
retention, not guaranteed deletion of all data on a displayed date. Unknown or
failed deletion status cannot expose a fresh deletion action. Firm owners see
the backend's ownership-transfer prerequisite instead of a guaranteed-to-fail
button. No retention policy or cleanup authority was invented.

Verification: **202 frontend unit/component tests passed**, type checking,
lint and generated contract checks passed. Two WebKit journeys passed: document
currentness and personal settings, including saved-name reload and failed
deletion-status handling. Browser writes were intercepted controlled profile
responses, not real account mutations. **35 focused backend tests passed** for
user APIs, existing policy/workspace denial, product instructions and the closure
ledger. The development database still has zero Deals, Vault files and
conversations. This does not complete firm administration, Deal invitations,
retention closure or the end-to-end professional assignment.

### Shared Spaces removed — 13 September 2026

This supersedes the earlier temporary retention of shared-space navigation.
The founder explicitly removed Shared Spaces as a product, with Deal sharing
as the only intended collaboration experience.

Removed the settings route/screen, creation modal, sidebar entries, switcher,
workspace/member mutation clients, store actions and unused query hooks. The
workspace-member picker in Vault is also removed; file security checks remain
underneath and no individual file was made more accessible. Tabular no longer
switches the user's account context to a different workspace when opened.

The backend workspace router now has only two private-account reads. Creation,
rename, settings mutation, archival/restoration, member listing/mutation and
ownership transfer are physically unmounted, not hidden from OpenAPI. The
generated workspace contract drops shared/member/owner-email metadata and the
retired mutation schemas. Firm invitations reject workspace assignments, no
longer expose them, and local/Auth0 onboarding no longer applies them. Their
unused storage column is absent from the ORM and clean baseline.

Private-account storage still provisions automatically. The existing internal
firm-knowledge storage boundary remains necessary for governed publication;
it is not selectable or shareable as a workspace. Historical non-personal rows
and permissions were not destroyed, reassigned to clients, or converted into
Deal grants. The active development database was not rebuilt or migrated; the
removed, unused column may remain physically present there until its next
authorized rebuild. Current application code neither reads nor writes it.

Obsolete shared-space walkthrough/showcase seeders were deleted along with
their dedicated tests. Historical authorization/review tests retain isolated
fixtures to exercise revocation, correction and accepted history; they do not
reintroduce the removed public membership API. Narrow Deal membership,
shared-source access and private-conversation separation remain the next
implementation, not an implicit effect of removing Spaces.

Live WebKit acceptance proves no Spaces navigation or settings page and
404/405 responses from retired management routes. The existing document
currentness and personal-settings browser journeys also pass. No demonstration
records were created. The revised baseline was applied to the separate
`cyrenza_spaces_retirement_test_20260913` database and a real PostgreSQL test
proves own-account-only discovery and denial of other/private/historical shared
contexts, including a deliberately invalid old membership row.

Final verification: 5,087 broad local backend tests passed (seven skipped),
41 real PostgreSQL tests passed on the fresh baseline, 197 frontend tests
passed, and all three WebKit journeys passed (Shared Spaces retirement,
personal settings, document currentness). Lint/type/contract checks passed.
The local backend and workspace are running; backend readiness is 200. There
was no deployment, commit, account-data deletion or development reseeding.
