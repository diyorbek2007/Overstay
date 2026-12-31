# Importing an offline lab capture

> **What was verified.** The importer was built and tested with synthetic files that follow
> Microsoft's published field names. **It has not yet read a file from a real Windows computer.**
> The commands in section 5 come from Microsoft's documentation and were not run by this project.
> No Wazuh format is supported.

A capture is a folder. Overstay reads it, checks it and treats it as an ordinary case. It never
connects to a computer, a directory or a monitoring service.

```bash
python3 -m overstay review cases/lab/LAB-02
python3 -m overstay capture cases/lab/LAB-02
python3 -m overstay trace cases/lab/LAB-02 SEC-1010:5121
```

`review`, `validate`, `inspect`, `relationships` and `db import` accept a capture folder wherever
they accept a case file. `capture` lists the files and gaps without any recommendation, and
`--output case.json` writes the case document, indented unless that would pass 1 MiB. `trace` leads
from one record back to its file.

## 1. The folder

| File | Contents |
| --- | --- |
| `capture.json` | What was collected, when, with which filter, and whether it worked |
| one XML file per log export | Security events `4732` and `4733` as Windows event XML |
| one CSV file per member list | `Get-LocalGroupMember` through `Export-Csv` |
| one JSON file with approvals | A `ticket_export` object as in [evidence-schema.md](evidence-schema.md) |

All names are plain file names in that folder. Links and paths are refused. Files are UTF-8, or
UTF-16 with a byte order mark.

## 2. `capture.json`

```json
{
  "format": "overstay-lab-capture-0.1",
  "data": "synthetic",
  "case": {
    "case_id": "LAB-01",
    "computer": "LAB-PC01.lab.example",
    "member_sid": "S-1-5-21-…-1128",
    "as_of": "2026-12-14T10:45:00+05:00",
    "display_timezone": "+05:00",
    "aliases": {"S-1-5-21-…-1128": "field.tech"}
  },
  "approvals": "approvals.json",
  "event_exports": [{
    "ref": "SEC-1040", "file": "security-1040.xml",
    "computer": "LAB-PC01.lab.example", "capture_id": "LOG-PC01-A",
    "collected_at": "2026-12-14T10:40:00+05:00", "collection_status": "complete",
    "covers_from": "2026-12-14T00:00:00+05:00", "event_ids": [4732, 4733], "other_filter": null
  }],
  "membership_lists": [{
    "ref": "MEM-1041", "file": "members-1041.csv",
    "computer": "LAB-PC01.lab.example", "capture_id": "M-1041",
    "collected_at": "2026-12-14T10:41:00+05:00", "collection_status": "complete", "member_count": 1
  }]
}
```

| Field | Meaning |
| --- | --- |
| `data` | `synthetic` or `sanitized_lab`. Your statement; reports repeat it as such. |
| `case.computer` | The name exactly as the events carry it. A short name and a full name are different names; Overstay does not guess. |
| `computer` | The same computer again for each export and list. A capture is about one computer; another name is refused, because a typing error would otherwise hide a warning. |
| `case.group_sid` | Optional; local Administrators, `S-1-5-32-544`, if left out. A list of another group is refused. |
| `collection_status` | `complete`, `partial`, `failed` or `missing`. The last two have `"file": null`. |
| `capture_id` | One uncleared log. Give two exports the same value only if the log was not cleared between them. If you are not sure, use two values: Overstay then does not compare record numbers. |
| `covers_from` | Start of the exported period, or `null` for "from the oldest event the log still held". With `null` an export counts from the oldest event that it holds in this case, because the log may have been cleared or overwritten before. |
| `covers_until` | Optional; `collected_at` if left out. |
| `event_ids` | The IDs you asked for, or `null` for every event. |
| `other_filter` | Any other condition in words, or `null`. |
| `available_at` | Optional: when a reviewer could first read the file. `collected_at` if left out, and never earlier. |
| `member_count` | Rows in the CSV file. Required when complete. |
| `error_detail` | Optional: the error message of a failed collection. |

`covers_from`, `event_ids` and `other_filter` must be written even when they are `null`. A filter
that nobody mentions would look like full coverage.

## 3. From source fields to Overstay fields

| Overstay | Windows event XML | If absent |
| --- | --- | --- |
| `event_record_id` | `System/EventRecordID` | file refused |
| `event_id` | `System/EventID` | file refused |
| `occurred_at` | `System/TimeCreated/@SystemTime` | file refused |
| `host` | `System/Computer` | file refused |
| `channel` | `System/Channel` | file refused |
| `actor_sid` (who did it) | `EventData/SubjectUserSid` | kept as unknown |
| `member_sid` (who was added or removed) | `EventData/MemberSid` | kept as unknown |
| `group_sid` | `EventData/TargetSid` | kept as unknown |
| `member_name_raw` | `EventData/MemberName` | empty |
| `available_at` | from the manifest | |
| `capture_id` | from the manifest | |

From the CSV only the column `SID` is used. Names never identify anybody and are not copied; labels
come from `aliases`. Other fields of an event, such as account names and logon IDs, are not copied
into the case. The reference of an event is `<export>:<record number>`.

Events with other IDs are counted and left out. Each record keeps its file name, the SHA-256 of
that file, its position and the original values.

## 4. What the importer protects against

![The evidence of LAB-03 in time order: an approved ticket, its export, an addition, a removal at 10:24:40 and an event export marked as filtered, with the note “only events by lab.helpdesk”. Each imported record links to its source file.](images/lab-03-filtered-export.png)

*`LAB-03` in the workspace. The removal is on record, but the export holds only events by one operator. A
later addition by somebody else would be missing, so the answer is `VERIFY`. Invented data.*

| Situation | Result |
| --- | --- |
| The removal is there, but the export was filtered, partial or starts too late | `VERIFY`, not `CLOSE`: a later addition could be missing |
| Two exports claim the same period, but only one holds the removal | `VERIFY`: one of them is not what it claims to be |
| A second export with an unknown start | It does not fill a gap unless it holds an event from before the gap |
| A failed member list | Unknown membership, never an empty group |
| An empty CSV file | Accepted only with `"member_count": 0`, because a failed command leaves the same file |
| A cut-off XML or CSV file | Refused |
| An export or list of "another" computer, for example after a typing error | Refused, so that its gaps cannot be overlooked |
| Events of other computers inside an export | Counted, shown and not used |
| An event later than its own export | Refused: usually a wrong UTC offset |
| Two overlapping exports of one log | The same event counts once; a differing copy gives `VERIFY` |
| The same capture imported twice | Nothing changes |
| A changed file or alias | Stored only as a new version; the old one stays |
| Entities, document types, very large files | Refused; content is never executed or fetched |

| Limit | One file | All files of a capture together |
| --- | --- | --- |
| Size of the files | 8 MiB per XML file, 1 MiB per other file | 32 MiB |
| Events of any kind | 50,000 | |
| Group events | 2,000 | 2,000 |
| Entries in member lists | 2,000 | 10,000 |
| Case document | | 1 MiB |

The case document holds every record with its source values, so it is usually the limit that a large
capture meets first. The totals are counted while the files are read: the first one that is passed
ends the import, later files are not opened, and nothing is stored. All commands apply them, so
`review` refuses the same folders as `capture` and `db import`. Events added with `--events-csv`
(one file of up to 1 MiB) count towards the 2,000 of the case.

## 5. Collecting in your own disposable lab (not yet tested)

Only on a machine you own and can throw away. Reading the Security log needs administrator rights
there. Windows PowerShell 5.1:

```powershell
Get-Date -Format o
wevtutil qe Security "/q:*[System[(EventID=4732 or EventID=4733)]]" /f:xml /e:Events > security.xml
```

```powershell
$members = Get-LocalGroupMember -SID S-1-5-32-544 -ErrorAction Stop
Get-Date -Format o
$members | Export-Csv members.csv -Encoding UTF8
@($members).Count
```

Write down each time, count and error at once. If the second block stops with an error, record
`failed` and the message.

**Before the files leave the lab, sanitize them:** replace the computer name, every SID (keep the
form `S-1-5-21-a-b-c-rid`) and every name, with the same replacement in all files. Delete events you
do not need. Never put raw files into this repository; `captures/` is ignored by Git for that reason.

## 6. Still unknown

- Whether real exports of current Windows versions differ from the published samples.
- What `Export-Csv` writes for an empty group or for a member that cannot be resolved.
- How record numbers behave after a log was cleared.
- How a Wazuh export names and filters the same events.
