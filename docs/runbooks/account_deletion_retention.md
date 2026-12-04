# Account closure and records retention — proposal for review

**Status:** Product/engineering proposal, not an approved legal retention schedule.
**Scope:** US launch planning; no deployment is authorized.

## The simple distinction

Closing someone's access must not erase the firm's accepted work. Conversely,
retaining a legitimate firm record must not become a reason to keep every
personal preference, credential or unused document forever.

The professional should not configure retention. The firm designates a records
owner at onboarding; Cyrenza applies the approved policy quietly. Exceptions go
to that authorized owner, not back to every departing employee.

## Proposed behavior

| Record | Proposed treatment |
|---|---|
| Sign-in, sessions and service keys | Revoke access when closure takes effect; do not reactivate old credentials on return. |
| Profile, private preferences and corrections | Delete or minimize when no approved purpose remains; remove searchable copies too. |
| Accepted work, its cited evidence and decisions | Preserve under the firm's applicable retention schedule and legal holds, with necessary authorship. Account closure alone cannot delete it. |
| Unaccepted drafts and unattached files | Apply a separate shorter approved schedule; do not silently treat every draft as an accepted firm record. |
| Billing and security records | Retain only the fields needed for reconciliation, security and applicable obligations; unresolved charges cannot be discarded. |
| Backups and providers | Define expiry and deletion propagation in the provider agreement; restored backups must reapply deletion records before access resumes. |

This proposes categories and authority, **not durations**. There is no universal
"seven years for all CRE" rule being adopted. Before launch, qualified counsel
and the firm's records owner must set the periods, starting events, hold/release
rules, request-handling obligations and any lawful exceptions relevant to the
firm's activities and jurisdictions. US geography alone is insufficient.

The FTC recommends keeping sensitive information only while a legitimate need
exists and documenting what is retained, how it is protected and how it is
disposed of. [FTC business guidance](https://www.ftc.gov/business-guidance/resources/protecting-personal-information-guide-business)
California's deletion statute, where applicable, distinguishes deletion requests
from permitted retention for specified purposes, including legal obligations;
it does not authorize blanket indefinite retention. Applicability requires
review. [California Civil Code §1798.105](https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=CIV&sectionNum=1798.105.)

## Current implementation and limits

- The existing 30-day deletion wait is an application behavior, not a legal
  conclusion or the approved period for every type of record.
- Referenced work/evidence and unknown historical storage locations currently
  defer destructive cleanup. This prevents loss but is not the finished
  customer-facing account-closure experience or a policy to retain indefinitely.
- No automatic reassignment of private files, sharing with colleagues or
  transfer of firm authority follows from this proposal.
- Code-level cleanup/retention tests do not establish hosted provider erasure,
  backup expiry, legal compliance or independent approval.

## What Cyrenza should prepare, rather than ask a founder to invent

Prepare a bounded record inventory and this proposed treatment for legal review;
identify the firm's regulated activities and contract obligations; obtain one
approved schedule; then encode and test it. Until that happens, keep historical
destructive exceptions explicit and do not claim complete automated deletion.
