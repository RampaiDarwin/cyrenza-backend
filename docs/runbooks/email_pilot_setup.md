# Cyrenza-owned Assistant email: controlled pilot setup

Implementation and primary provider documentation checked on 23 October 2026.
This handoff is **not authorization** to create resources, register notifications,
deploy, enable delivery or send. Controlled tests do not prove real-account
acceptance or professional CRE dependability.

## What Darwin needs to do

1. Choose the actual Assistant address on a Cyrenza-controlled domain. Cyrenza
   owns and operates it; client firms do not create Assistant mailboxes.
2. Choose its host: **one dedicated Google Workspace or Microsoft 365 mailbox**.
   Professionals can use Gmail or Outlook regardless. Supporting both clients
   does not mean hosting the same address twice. An alias/shared mailbox is not
   the supported starting point.
3. Identify who administers Cyrenza's Google Cloud project and Microsoft Entra
   applications. Both OAuth registrations are needed for both professional
   providers. This is company setup, not every professional's responsibility.
4. Name an approved test professional mailbox from each provider, matching an
   active, verified Cyrenza firm member. Obtain the firm's permission for mail
   instructions and delivery to its members.
5. Separately approve the test environment, public HTTPS API origin,
   resources/spending limit and exact allowed sender/recipient addresses.
   Deployment and live sends remain unauthorized until that approval.
6. Complete consent with engineering, then authorize controlled activation and
   send/reply tests with generated/public evidence. No add-in or separate Cyrenza
   workspace is required for the email interaction.

Application IDs, project/tenant IDs and approved test addresses may be shared.
**Never paste secrets, tokens, passwords, downloaded credential JSON or the
connector encryption key into chat, source or tickets.** Use the approved secret
store/access channel with the engineer administering the pilot.

## 1. Current implementation boundary

An arriving message is a lookup hint, not client authority. The backend resolves
an active, verified professional and enabled firm, then independently finds the
matching message in that professional's connected **own Sent folder**. The
verified instruction and attachments use the existing Assistant, evidence,
results and recovery path. Recognized plain-text/HTML quoted reply blocks are
preserved as untrusted evidence. Real-account acceptance must include the firm's
actual message formats; these boundaries are not proof against all prompt
injection or every email client's quoting conventions. Ambiguous
firm membership or unavailable proof stops admission; no client is guessed.

Company mailbox credentials and transport receipts stay in Cyrenza's workforce
boundary. Client work/evidence stays in the client's account; the central mailbox
is not imported into a shared Vault of client documents.
The mail provider necessarily retains the correspondence/attachments it receives
and sends. The database-role denial tests are not proof that this third-party
mailbox is physically tenant-separated. It is a sensitive company service
mailbox: restrict operator access and establish provider/retention arrangements
before admitting real client data. Never use it as cross-firm Assistant context.

Replies come from Cyrenza and go only to the verified requester. There is no
automatic reply-all, arbitrary-recipient override or implicit send-as grant over
a professional's mailbox. Delivery retries do not repeat production. Provider
acceptance is `accepted`, not confirmed recipient delivery; an uncertain send is
not blindly repeated.

Email delivers a copy into the recipient's existing system. Later revocation
blocks new access/delivery but cannot recall already received attachments or
copies. The firm must authorize that disclosure channel and its provider/data
handling arrangements; OAuth consent alone is not hosted security or retention
assurance. Use generated/public evidence for this pilot, not unapproved client
documents.

Both host adapters are implemented; only the configured company mailbox's host
can be activated. Real registration, grants, delivery, renewal and uninterrupted
operation still require the controlled real-account acceptance below. This
document does not claim those external tests have happened.

Current bounded intake supports up to 20 attachments, 4,000,000 bytes per file
and 8,000,000 bytes in total including captured correspondence. Native return
limits remain 1,700,000 attachment bytes, 2,500,000 MIME bytes and 20,000 table
cells. Unsupported/oversize material is not truncated into successful work.
Approved repository-link delivery and larger-package service levels are not
implemented by this mail transport; include those limits in pilot expectations.

## 2. Register both OAuth applications

### Microsoft — authorized Entra application administrator

In the [Microsoft Entra admin center](https://entra.microsoft.com/):

1. Select the approved directory, then **Entra ID → App registrations → New
   registration**. Use an accurate Cyrenza test application name.
2. Select multiple organizational directories for approved cross-firm testing;
   the code uses Microsoft's `/common` authorization endpoint. Personal Microsoft
   account support is not required for this Microsoft 365 pilot.
3. Add a **Web** redirect URI exactly matching the approved API origin plus
   `/v1/connectors/oauth/callback`. For authorized machine-local consent only,
   the default is `http://localhost:8000/v1/connectors/oauth/callback`.
   Notifications require a separately approved public HTTPS origin. Do not
   improvise a tunnel or deployment.
4. Configure Graph **delegated** `User.Read`, `Mail.Read`, `offline_access` and
   `Mail.Send`. The company mailbox needs read/send; professional consent
   requests read only once the company sender is configured. Declaring send
   support on the application does not grant it to every user.
5. Securely supply the client ID and expiring secret value; record the directory
   ID and application owner. A client's tenant policy may require its admin's
   permission for the application.

No application-wide mail access, `Mail.ReadWrite`, shared-folder/send-as rights
or all-user grants as a shortcut. The dedicated company mailbox signs in as its
own mailbox, not as a shared/delegated folder.
[App registration](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app),
[Outlook subscription permissions](https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview).

### Google — authorized project administrator

In the approved [Google Cloud console](https://console.cloud.google.com/):

1. Enable Gmail API in the approved project. Configure Google Auth Platform
   branding and contacts accurately; do not invent security/privacy assurances.
2. Configure the permitted test audience/users. External Testing is not public
   verification; an internal-only audience cannot admit arbitrary client firms.
3. Create a **Web application** OAuth client using the exact callback above.
   Securely supply its client ID/secret to engineering.
4. Declare `https://www.googleapis.com/auth/userinfo.email`,
   `https://www.googleapis.com/auth/gmail.readonly` and
   `https://www.googleapis.com/auth/gmail.send`. Send is requested for the
   company sender, not each professional in this company-mailbox flow.
   Do not add modification/full-mail access, domain-wide delegation or mailbox
   impersonation. The later Pub/Sub push identity is not a Gmail reader.

Assess restricted-scope verification and applicable security assessment before
external rollout. A test exception or company mailbox does not automatically
exempt access to clients' mail.
[Web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server),
[Restricted-scope requirements](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification).

## 3. Configure without activating

Engineering supplies these actual settings through approved configuration,
not Git:

```text
GOOGLE_OAUTH_CLIENT_ID
GOOGLE_OAUTH_CLIENT_SECRET
MICROSOFT_OAUTH_CLIENT_ID
MICROSOFT_OAUTH_CLIENT_SECRET
OAUTH_CALLBACK_BASE_URL
CONNECTOR_ENCRYPTION_KEY
PLATFORM_OPERATOR_EMAILS
ASSISTANT_MAILBOX_ADDRESS
ASSISTANT_MAILBOX_CONNECTOR_ID
ASSISTANT_MAIL_NOTIFICATION_BASE_URL
```

Initially keep `EMAIL_CHANNEL_ENABLED=false`, `EMAIL_DELIVERY_ENABLED=false`
and the company connector ID empty. Set the exact company address before consent.

The operator needs a current active, verified workforce identity and issued
platform-operator authority, plus their login email in `PLATFORM_OPERATOR_EMAILS`.
An allowlist entry alone does not create that identity or promote a client admin.
The operational owner and actual mailbox address can differ; they are separately
checked. Use the existing private operational account, not a new client firm/user
per notification. A personal source connection cannot be overwritten as company
credentials. Resolve such a conflict explicitly, preserving its records.

The authorized environment must apply the canonical database-role grants from
`cyrenza/security/database_roles.py`. Company transport requires existing platform
`connector_configs` SELECT/UPDATE and `connector_sync_logs` SELECT/INSERT/UPDATE,
with the existing RLS policies. This does not grant the platform identity access
to client conversations or Vault. Engineering must verify those denials; do not
grant all client tables to make a connection work. Nothing in this handoff applies
grants to an ordinary or hosted database.

### Consent to the company mailbox

The authenticated workforce operator requests the URL for the company host:

```text
GET /v1/connectors/gmail/oauth/authorize?purpose=assistant_mailbox&deliver_to_requester=true&response=json
GET /v1/connectors/outlook/oauth/authorize?purpose=assistant_mailbox&deliver_to_requester=true&response=json
```

Use only the applicable one. Open the returned consent URL and sign into the
actual dedicated company mailbox. The callback verifies provider identity,
actual read/send grant and offline credentials, saves encrypted credentials and
returns:

```json
{
  "connector_id": "<actual returned connection ID>",
  "provider": "gmail or outlook",
  "address": "<exact company mailbox address>",
  "status": "authorized_not_activated"
}
```

Set `ASSISTANT_MAILBOX_CONNECTOR_ID` to that returned ID and
`ASSISTANT_MAILBOX_ADDRESS` to the verified address. Never invent an ID or edit
stored identity/purpose/token fields. Consent alone registers no subscription
and sends nothing. Reconsent cannot silently change the stored provider identity.

## 4. Authorize client firms and professional read connections

After approval to test admission, enable `EMAIL_CHANNEL_ENABLED=true`; retain
`EMAIL_DELIVERY_ENABLED=false` until the approved send run. No subscription is
activated yet.

The authenticated **client firm owner/admin** uses:

```text
PATCH /v1/org/settings
```

```json
{"assistant_email":{"enabled":true,"allow_requester_delivery":true}}
```

Set both booleans deliberately; omitted policy booleans default false. This is
firm policy, not a provider grant, deployment or permission to bypass runtime
flags. Do not simulate it by editing the database. Ordinary professionals need
not manage firm settings.

Each approved active, verified professional authenticates as themselves and
opens the URL for their **own** provider:

```text
GET /v1/connectors/gmail/oauth/authorize?purpose=assistant&deliver_to_requester=false&response=json
GET /v1/connectors/outlook/oauth/authorize?purpose=assistant&deliver_to_requester=false&response=json
```

The mailbox must match the member's verified email. No Collection/workspace
selection is required. These read connections supply independent own-Sent proof;
unknown/unconnected senders are not auto-enrolled. New external instructions do
not inherit browser-selected context.

A usable refresh token and confirmed token expiry are required. Google requests
offline access with explicit consent; Microsoft requests `offline_access`.
Refresh uses the existing connection lock and encryption path and rechecks
identity/purpose/grants. Rejected refresh requires reconnection. Do not insert
tokens manually or claim renewable access from legacy credentials without
confirmed expiry metadata.

## 5. Prepare the chosen host's notifications

These are **future actions requiring separate approval**.
`ASSISTANT_MAIL_NOTIFICATION_BASE_URL` must be the public HTTPS API origin,
without a path/query/fragment. Preserve provider Authorization headers and Graph's
`validationToken` query at ingress. Do not add browser login to the provider
callbacks or treat a provider tenant ID as a Cyrenza client identity.

### Company mailbox on Google

1. In the OAuth application's project, enable Cloud Pub/Sub and prepare the
   approved topic. Its project ID must match the project executing Gmail's watch.
   Grant `roles/pubsub.publisher` on that topic to Google's publisher
   `gmail-api-push@system.gserviceaccount.com`.
2. Create an **authenticated push subscription** pointing to
   `<approved API origin>/v1/email/notifications/gmail`. Select a dedicated push
   authentication service account; set its audience to that exact endpoint.
3. Grant the necessary token-minting authority for Pub/Sub's service agent and
   `actAs` for the administrator creating it, following Google's instructions.
   Do not download a service-account key or grant it Gmail access. The publisher
   and push authentication identities have distinct responsibilities.
4. Configure the exact resource names/identity:

   ```text
   ASSISTANT_MAIL_GOOGLE_TOPIC=projects/<project>/topics/<topic>
   ASSISTANT_MAIL_GOOGLE_SUBSCRIPTION=projects/<project>/subscriptions/<subscription>
   ASSISTANT_MAIL_GOOGLE_PUSH_SERVICE_ACCOUNT=<push identity email>
   ASSISTANT_MAIL_GOOGLE_PUSH_AUDIENCE=<approved API origin>/v1/email/notifications/gmail
   ```

The backend verifies signed Google push identity, audience, subscription and
mailbox, records the receipt, then reads actual provider history. Activation
below starts the INBOX watch; Pub/Sub creation alone does not.
[Gmail setup](https://developers.google.com/workspace/gmail/api/guides/push),
[Watch project requirement](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users/watch),
[Authenticated push](https://docs.cloud.google.com/pubsub/docs/authenticate-push-subscriptions).

### Company mailbox on Microsoft

No Google topic/subscription is needed for that company mailbox. Explicit
activation creates a **delegated own-mailbox** subscription for new INBOX
messages, with notification and lifecycle callbacks at:

```text
<approved API origin>/v1/email/notifications/outlook
```

Graph validates the HTTPS endpoint during creation. The backend persists intent
and an encrypted random `clientState` before the request, then verifies actual
subscription identity and secret on incoming notifications. Do not invent/paste
that secret into configuration or create a duplicate manual subscription. No
tenant-wide mailbox permission is required.
The actual callback URL has a persisted random `registration` query reference;
preserve it at ingress, including during validation. It identifies registration
intent, not authority to submit notifications. Microsoft redacts `clientState`
when listing subscriptions, so reconciliation matches the exact recorded URL,
application, mailbox creator and resource; it does not expect a list response to
reveal the secret. Notification authentication still requires that secret.
[Graph delivery/validation](https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks),
[Delegated-mailbox limits](https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview).

## 6. Explicitly activate and operate

After the deployment/activation/send plan is separately authorized, engineering
enables `EMAIL_DELIVERY_ENABLED=true` for the approved pilot, retaining independent
firm policy and provider grants. Flags alone do not register subscriptions.

The authenticated Cyrenza workforce operator calls:

```text
POST /v1/email/notifications/manage
```

Inspect without activation:

```json
{"action":"status"}
```

Activate only the confirmed company address:

```json
{"action":"activate","confirmed_address":"<exact company mailbox address>"}
```

The same endpoint accepts `renew`, `reconcile` and `deactivate`, each requiring
the same exact `confirmed_address`. A client administrator cannot operate the
company mailbox.

- **Renew:** extends a confirmed active subscription. Existing
  startup/maintenance performs necessary renewal/recovery only after explicit
  activation, never initial registration just because flags are set. Current
  renewal target is about 20 hours; Graph requests two days. Inspect actual
  returned expiry and failures, not merely a maintenance run.
- **Reconcile:** operator recovery after unconfirmed registration, authority
  failure or history gap. Restore/reconsent revoked grants first. Outlook must
  find one matching saved subscription;
  Gmail re-watch replays the saved activation interval. Never erase cursors or
  create duplicates merely to make status look green. Pre-activation historical mail is
  not bulk imported.
- **Lifecycle:** missed Microsoft notifications trigger delta reconciliation;
  reauthorization uses one prompt PATCH renewal, not a separate competing
  reauthorize call. Provider removal stops intake with explicit attention and
  preserved cursors. Operator reconciliation is not automatic recreation.
- **Deactivate:** stops local intake first, then attempts provider stop/delete.
  If that fails, remote resources may remain. Unknown Outlook creation must be
  reconciled rather than blindly replaced.

Transport `attention` is an operator issue, not permission to guess context,
silently abandon accepted work or repeat uncertain sends. Workforce operator
departure/revocation stops credential authority; never transfer it by database
edits. Gmail watches must be renewed before expiry.
[Gmail watch lifetime](https://developers.google.com/workspace/gmail/api/guides/push).

## 7. Real-account acceptance before customer claims

Use only the expressly approved environment, addresses and generated/public
evidence. Retain a redacted record of:

- Actual registrations, grants, firm policy and verified mailbox identities;
  no tokens or client message bodies in operational receipts.
- Gmail professional → company mailbox and Outlook professional → that same
  mailbox. Test the other company-host adapter separately before claiming both
  hosts accepted; one connector is configured at a time.
- Document-backed instruction → received native work → reply correction →
  revised result, preserving the assignment and history. Inspection/correction
  must not require opening a Cyrenza portal.
- Client closure, service restart, duplicate provider notification and delayed
  Sent visibility. No duplicate production or overwritten instruction.
- Spoofed/unknown sender, ambiguous firm, wrong mailbox, quoted hostile text,
  unreadable/rejected attachments and revoked grants. No cross-firm disclosure,
  auto-enrollment or reply-all.
- Real token refresh/reconsent, lease renewal, missed notifications,
  interrupted registration, history gaps and deactivation. Reconcile uncertainty
  instead of reporting unsupported success.
- Actual receipt in the intended inbox, native attachment bytes/hashes and
  correlation headers. Provider/API acceptance is not recipient delivery.
  Uncertain sends remain uncertain until resolved.

Record failures as failures. Separate controlled engineering tests, real-provider
acceptance and independent CRE assessment. This handoff itself creates no
accounts, subscriptions, customer approvals or deployment authorization.
