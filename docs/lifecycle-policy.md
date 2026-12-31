# Lifecycle review policies

> Fictional operating rules for a synthetic lab, written before the code. They are not HR, legal
> or compliance advice, and no real organisation uses them. Owner review is pending.

**Question.** When a person leaves, changes department or reaches the end of a contract, what
should an analyst verify?

The administrator-grant policy ([policy-table.md](policy-table.md)) is separate and unchanged.
Policy version: `lifecycle-policy-1.4`. Version 1.1 changed one situation: two complete sources
that disagree at the same moment no longer count as access gone (rule g). Version 1.2 changed
another: access seen before an exception was revoked is no longer an escalation (section 4).
Version 1.3 closes three gaps: a later incomplete list that shows an unexplained permission counts,
every link of a person is compared with other people's links (rule b), and a failed collection is
named before a complete one of the same moment (rule i). Version 1.4 closes one more: a complete
observation of access gone no longer gives `CLOSE` once a collection of that moment or later has
failed, was partial or is missing (rule g).

## 1. Terms

| Term | Meaning |
| --- | --- |
| Effective time | When the change applies, from the HR record. |
| Known time | When that HR record reached the reviewer (`available_at`). It can be later. |
| Deadline | When access must be gone. Each policy defines it from the effective time. |
| Limit | The deadline, or the end of a valid exception if that is later. |
| Account status | What a directory export recorded: `enabled` or `disabled`. |
| Observed permission | What an access list showed for an account at one moment. |
| Anticipated entitlement | What a role definition says a role should have. It is not an observation. |
| Activity | A record that an account was used. It does not say who used it. |

People are linked to accounts only by an **account link** record with a validity period. A display
name never links anything.

## 2. The three policies

| | Departure | Transfer | Contract end |
| --- | --- | --- | --- |
| Effective time | Last working moment | Start in the new role | Contract end |
| What must end | Every linked account is disabled | Permissions the old role has and the new role does not | Every linked account is disabled **and** holds no permission |
| Deadline | Effective time | Effective time + 7 days overlap | Effective time |
| Exception must be approved | By the deadline | By the deadline | By the deadline |
| Longest exception | 14 days past the deadline | 30 days past the deadline | 90 days past the deadline |
| Evidence for `CLOSE` | Complete status export at or after the effective time showing `disabled`, for every account | Complete access list at or after the effective time with none of those permissions, for every account | Both kinds, at or after the effective time, for every account |
| Responsible reviewer | IT account administrator; HR confirms the last day | Owner of the old department's resource | Contract sponsor and IT account administrator |
| Next check while waiting | Effective time, or exception end | End of the overlap, or exception end | Effective time, or exception end |

Time boundaries are half-open: access is allowed **before** the limit. An observation exactly at
the limit already counts as past it.

## 3. Order of rules

Case level, using only records visible at the cutoff:

1. No HR record for this person and change: `VERIFY` `NO_CHANGE_RECORD_VISIBLE`.
2. The HR record replaces one that is not visible: `VERIFY` `CHANGE_HISTORY_INCOMPLETE`. Two
   current HR records: `VERIFY` `CONFLICTING_CHANGE_RECORDS`.
3. The change was cancelled: `CLOSE` `CHANGE_CANCELLED`. Nothing has to be removed.
4. The cutoff is before the effective time: `WATCH` `CHANGE_NOT_YET_EFFECTIVE`.
5. The change is only planned although its time has passed: `VERIFY` `CHANGE_NOT_CONFIRMED`.
6. Transfer only: a role definition is missing: `VERIFY` `ROLE_DEFINITION_MISSING`.
7. No usable account link: `VERIFY` `NO_ACCOUNT_LINKED`.

Then one check per account (departure, contract end) or per account and permission (transfer):

| Order | Finding | Result |
| --- | --- | --- |
| a | The link is unconfirmed or names no account | `VERIFY` `ACCOUNT_LINK_UNCONFIRMED` |
| b | The account is linked to two people at once, by any of their links | `VERIFY` `ACCOUNT_LINK_CONFLICT` |
| c | Access or use seen at or after the limit, but the exception source is not complete | `VERIFY` `EXCEPTION_SOURCE_UNAVAILABLE` |
| d | The account was used at or after the limit (departure, contract end) | `ESCALATE` `ACTIVITY_AFTER_DEADLINE` |
| e | Access seen at or after the limit | `ESCALATE` `ACCESS_REMAINS_AFTER_DEADLINE`, `EXCEPTION_EXPIRED_ACCESS_REMAINS` or `EXCEPTION_OUTSIDE_POLICY` |
| f | Two records from one source and moment disagree | `VERIFY` `CONTRADICTORY_RECORDS` |
| g | Since the effective time, the latest complete observation and every other collection from that moment on are complete and show access gone | satisfied: `CLOSE` `ACCESS_ENDED` |
| h | The limit has not been reached | `WATCH` `OVERLAP_PERIOD_ACTIVE` or `EXCEPTION_ACTIVE` |
| i | A collection of the newest moment since the effective time failed, was partial or is missing | `VERIFY` `COLLECTION_FAILED` |
| j | Only older observations exist | `VERIFY` `EVIDENCE_TOO_OLD` |
| k | No observation exists | `VERIFY` `NO_OBSERVATION` |

Contract end adds a second check per account, on permissions. A permission left on a disabled
account is `VERIFY` `PERMISSIONS_REMAIN_ON_DISABLED_ACCOUNT`: it needs cleanup, but a disabled
account cannot be used for a new sign-in. If the account is not known to be disabled, rule e
applies to its permissions. Transfer adds `VERIFY` `PERMISSION_NOT_IN_EITHER_ROLE` for an
observed permission that neither role explains. The latest complete list since the effective time
counts, another source of that same moment, and any later incomplete list.

"Access seen" in rules c and e means a complete observation that no copy of itself contradicts. An
incomplete list or one of two disagreeing copies never escalates; it prevents `CLOSE` (rules f, g, i).

**The newest collection decides.** Take a leaver whose account a complete export shows disabled at
08:00, and an export at 10:00 that fails:

| What arrives next | Result |
| --- | --- |
| Nothing | `VERIFY` `COLLECTION_FAILED`, citing both exports. With an exception that still runs: `WATCH`, because nothing is due yet |
| A complete export from 11:00: disabled | `CLOSE` `ACCESS_ENDED` |
| A complete export from 11:00: enabled | `ESCALATE` `ACCESS_REMAINS_AFTER_DEADLINE` |
| A complete export from 10:00 (another source) or 09:00: disabled | still `VERIFY` |

The time of collection counts, not the time of arrival. Before the failed export has arrived, replay
shows the `CLOSE` that a reviewer would have seen. Two collections of one moment cannot be put in
order, so neither a name nor the arrival lets one of them settle the other. If the newest status
export failed, a contractor's account is not known to be disabled, so rule e applies to permissions
that a complete list still shows.

If the new role includes everything the old role had, a transfer needs no removal: `CLOSE`
`NO_ACCESS_TO_REMOVE`.

**The case result is its most serious check:** `ESCALATE`, then `VERIFY`, then `WATCH`, then
`CLOSE`. `CLOSE` therefore needs every linked account to be satisfied. Among several `VERIFY` checks
the case names one that a failed collection only reopened last.

## 4. Exceptions

An exception names one person, one account, optionally one resource, an approver and a period. It
counts only if it is visible, is the current revision (or was, until it was revoked), is approved, was approved by the deadline,
starts by the deadline and is not longer than the policy allows. Otherwise it is listed with the
reason it did not count. It never covers another person's account, even one with the same name.

In schema 0.2 an entry can reach the register before final approval. An approved entry
requires both an approver and an approval time. Replay shows it only once the export has been
collected and delivered and both the entry’s `available_at` and `approved_at` have passed or
equal the cutoff. Compare instants including offsets and microseconds. The record keeps its
original arrival time. A future approval cannot replace an earlier one in the meantime.
Pending, rejected and revoked entries need no approval time and appear on delivery of the
entry and export. An announced HR change remains visible before its effective time.

A newer revision that revokes an exception ends it at the moment that revision arrives. The time
before stays permitted, so the arrival becomes the limit:

| Last seen | Result once the revocation has arrived |
| --- | --- |
| Access, before the revocation | `VERIFY` `EVIDENCE_TOO_OLD`: collect a new observation |
| Access, at or after it | `ESCALATE` `EXCEPTION_EXPIRED_ACCESS_REMAINS` |
| Access gone | `CLOSE` `ACCESS_ENDED` |

This needs an exception that counted until then. A revocation by the deadline, or of an exception
that broke the rules above, gives no extra time.

## 5. What a result does and does not say

- `ESCALATE` means a person must follow up on remaining access. It does **not** mean misuse. The
  report says separately whether any use after the deadline was recorded.
- A role definition says what was expected, not what an account had.
- `disabled` was true when the export ran. It does not end sessions that were already open.
- The policies do not update a directory, contact an employee or open a ticket.

## 6. Records in a lifecycle case (`schema_version` `0.2`)

Common to all: `ref`, `source`, `available_at` (required: arrival is never assumed here). A `ref` that
appears twice with different contents is refused.

| Record | Main fields |
| --- | --- |
| `hr_records` | `person_id`, `change`, `status` (`planned`, `confirmed`, `cancelled`), `effective_at`, `from_role`, `to_role`, `supersedes_ref` |
| `role_definitions` | `role_id`, `permissions` (`resource_id` + `permission`) |
| `account_links` | `person_id`, `account_sid`, `link_status` (`confirmed`, `unconfirmed`), `valid_from`, `valid_until` |
| `status_observations` | `account_sid`, `status`, `collected_at`, `collection_status`, `error_detail` |
| `access_observations` | `account_sid`, `permissions`, `collected_at`, `collection_status`, `error_detail` |
| `activity_records` | `account_sid`, `activity`, `resource_id`, `occurred_at` |
| `exception_export` | `collected_at`, `collection_status` and `exceptions`: `person_id`, `account_sid`, `resource_id`, `status`, `approved_by`, `approved_at`, `valid_from`, `valid_until`, `reason`, `supersedes_ref` |

`person_id` and `resource_id` are invented identifiers such as `P-1001` and `RES-PAYROLL`. `names`
holds display labels and is never used for matching. The administrator case format (`0.1`) is
unchanged.
