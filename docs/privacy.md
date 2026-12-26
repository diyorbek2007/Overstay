# Privacy and data handling

Overstay is made for synthetic or sanitized records. It makes no statement about legal requirements;
if you want to use it with records about real people, ask whoever is responsible for that first.

## What it processes, and where it stays

| Data | Where | Sent anywhere? |
| --- | --- | --- |
| Cases and captures: computer names, account names, SIDs, ticket numbers, times | The files you name | No |
| Imported evidence, stored answers, your judgments and their reasons | The database, `var/overstay.db` unless you choose another | No |
| Backups | Where you put them: complete copies of the database | No |
| A judgment you are still writing | Session storage of the browser tab, until you save it or close the tab | No |
| Reports and exports | Your download folder or the `--output` file | Only if you send them |

Copy buttons write the selected value to the system clipboard on request. Check clipboard history and sync settings before copying sensitive data.

There is no telemetry, no account and no request to another computer while it runs. Only the
installation downloads packages from PyPI and npm. The service writes no request log, and an
internal error is logged with its type only.

## What appears in reports

A report repeats the visible records it relies on: computer, accounts, SIDs, tickets, times, texts from
the records, and for a stored case the saved judgments with their reasons. **Treat a report like the records
themselves.** The HTML export contains the evidence and decision. The Markdown export from the workspace also includes saved judgments. Hiding later records by cutoff is for replay, not for privacy: the database still holds
them.

## Before records leave the lab

- Replace computer names, account names, SIDs and ticket numbers, the same way in all files.
- Read free text: ticket reasons, error messages, file names.
- Remove events and fields that you do not need.
- Calculate hashes after that. A hash of the original can show that somebody has the original.

[lab-import.md](lab-import.md) describes this for a capture. Overstay does not sanitize for you, and
`"data": "sanitized_lab"` is your statement, not a check.

## Removing data

Single records cannot be removed, because the history is append-only. To remove everything, stop the
service and delete the database file you used, its backups, and exported reports. Check the name first:

```bash
ls -l var
```

Close the browser tab to drop unsaved text. Deleting a file does not reliably erase it from a disk,
from snapshots or from other backups. For that, use an encrypted disk.

## Before you publish

- `git status --ignored` shows what Git leaves out. Look at what it does **not** leave out.
- Look through new files for names, addresses, SIDs, home folders and screenshots.
- Remember the history: a file that was committed once stays in it.
