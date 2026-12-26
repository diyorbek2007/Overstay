# Synthetic cases

Every record here is invented. No real person, host or log is involved.

| Folder | Contents |
| --- | --- |
| `catalog/` | The 20 design scenarios from [docs/policy-table.md](../docs/policy-table.md). |
| `lifecycle/` | 17 departures, transfers and contract ends from [docs/lifecycle-policy.md](../docs/lifecycle-policy.md). |
| `lab/` | Three offline captures as folders: XML events, CSV member lists, a manifest. Written by hand in the form that [docs/lab-import.md](../docs/lab-import.md) describes; not exported from Windows. |
| `inputs/` | Input format examples: a case plus a CSV event file, a rejected file, and `NEW-01`, a boundary case added during implementation. |

Case files hold evidence only. Designed answers are kept apart in `tests/expected/`, and the
loader rejects unknown fields, so an answer cannot travel inside a case.

## Try the two input formats

```bash
python3 -m overstay validate cases/catalog/CASE-01.json
```

```bash
python3 -m overstay validate cases/inputs/csv-case.json --events-csv cases/inputs/csv-events.csv
```

A file with a timestamp that has no UTC offset is rejected with exit code 2:

```bash
python3 -m overstay validate cases/inputs/rejected-naive-time.json
```

## CSV columns

`ref, source, host, channel, capture_id, event_record_id, event_id, occurred_at, available_at,
actor_sid, member_sid, group_sid, member_name_raw`. `available_at` and `member_name_raw` are
optional. An empty SID cell means "identity unavailable". Rows are added to the case's
`group_events` and pass the same validator as JSON events.

## Differences from the plan

- The three opening cases keep the planned facts exactly (`CHG-184`, `E401` at 09:04, removal at
  09:26, snapshot `S28` at 09:42).
- Synthetic snapshots arrive two seconds after collection (`S28` at 09:42:02), as in the design
  walkthrough.
- `CASE-11` carries an unrelated ticket for another host instead of an empty export.
- Catalog outcomes give 7 of 20 `ESCALATE`. An older starter archive reported 8 of 20 for a
  different catalog that is not available here. The cases were not tuned to match it.
