# Analyst workspace

A browser view of the local API. Business rules stay on the server.

## Start

One command installs what is missing, builds the page, loads the synthetic samples and serves on
`127.0.0.1:8000`:

```bash
scripts/start.sh
```

Needs Python 3.11 or newer and Node 22.12 or newer. `PORT` and `OVERSTAY_DB` change the defaults.

## Use

1. **Queue.** Search by case, host, account or person; filter by case type, review state or
   deadline. No program recommendation appears here. Search and filters are kept when you come back.
2. **Case.** The approval window sits beside the records in time order. "Sources and gaps" lists
   failed or partial collections, competing revisions and unidentified accounts. Lifecycle cases
   show the HR change, linked accounts and exceptions instead of an approval window. What a role
   permits is kept apart from the access that was observed.
3. **Judgment.** Tick "Cite" on records, choose CLOSE, WATCH, VERIFY or ESCALATE, write why, save.
   Each save is a new revision. A draft stays in the browser tab until saved or discarded.
4. **Recommendation.** Shown only when you ask. Judgments saved after viewing are marked.
5. **Replay.** "Start", "Previous change", "Next change", "Reset" or a typed time set the
   cutoff. A record appears only once it had both happened and arrived. Drafts and judgments stay
   with their time.
6. **Compare.** Two timelines at the same cutoff, side by side, with differing records marked.
7. **Relationships.** "Relationships at this time" draws who and what the records connect. Each
   number in the diagram is a row in the table below it; every row links back to its record at
   the same time. Large cases draw only the nearest items; the table lists the rest.
8. **Export.** "Download Markdown report" includes the recommendation and your judgments up to
   the same time.

Everything works from the keyboard: Tab between controls, Space to cite, arrow keys between the
four calls, Enter to open a case or save. The diagram is for pointing devices; its table offers the
same links and details from the keyboard.

## Develop

Run the API (`.venv/bin/python -m overstay.api`), then in `frontend/`:

```bash
npm run dev
```

```bash
npm test
```

```bash
npm run build
```

The test fixtures come from the real service. After changing API responses:

```bash
python3 scripts/make_ui_fixtures.py
```

## Limits

- One local user; no accounts.
- Automated accessibility checks run without layout or colour, and the palette is checked by
  calculation. No screen reader has been tried.

## Experiments

"Experiments" in the header compares three ways of watching invented records. Choose a dataset,
think about which rule you would prefer, then show the results. Each difference leads to the items
behind it and to every step taken for one item. These pages never touch the case queue. See
[experiments.md](experiments.md).

## Capacity

"Capacity" puts those requests into a queue with limited staff. The three-case exercise opens first:
predict both schedules on paper before you look. Then choose an organization, change one input and
press Run. The address holds every input. See [capacity.md](capacity.md).

## Imported captures

Records from a lab capture have a "Source file" line. It opens the file name, its SHA-256, the entry
and the original fields. Event exports appear as records with their period and filter, and
"Sources and gaps" names a filtered or failed one before you decide. Import a folder with
`python3 -m overstay db import <folder>`. See [lab-import.md](lab-import.md).
