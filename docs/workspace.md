# Analyst workspace

A browser view of the [local service](api.md) on your own computer. The rules stay on the server; the page
only shows them. Starting, stopping and troubleshooting are in the [quickstart](quickstart.md). For a first
investigation take the [60-second walkthrough](walkthrough.md).

## Use

1. **Queue.** The first page and the overview. Search by case, host, account or person; filter by case
   type, review state or deadline; select a count to filter by it. Sort from the column headings, or with
   **Sort by** on narrow screens. No program recommendation appears here. Each case stands at its own review
   time. "Reviewed" means that a person saved a judgment for that evidence version at or before that time;
   the case may still need work. Pages hold up to 50 cases. Search and filters are kept when you come
   back. They are also in the address, so do not share addresses with private terms.
2. **Case.** The access timeline first, then the approval window beside the records in time order. The
   coloured interval shows what a single approved ticket permits. It never measures membership. Select an
   event on the timeline to go to its record. "Sources and gaps" lists failed or partial collections,
   competing revisions and unidentified accounts. Lifecycle cases show the HR change, linked accounts and
   exceptions instead of an approval window. What a role permits is kept apart from the access that was
   observed.
3. **Judgment.** Tick "Cite" on records, choose CLOSE, WATCH, VERIFY or ESCALATE, write why, save. Each save
   is a new revision. A draft stays in the browser tab until saved or discarded.
4. **Recommendation.** Shown only when you ask, and again only when you ask after each change of time.
   Judgments saved after viewing are marked.
5. **Replay.** "Start", "Previous change", "Next change", "Reset" or a typed time such as
   `2026-12-10 09:42:01.999999` set the cutoff, in the case's own time zone. A record appears only once it
   had both happened and arrived. Drafts and judgments stay with their time.
6. **Compare.** Two timelines at the same cutoff, side by side, with differing records marked.
7. **Relationships.** "Relationships at this time" draws who and what the records connect. Each number in
   the diagram is a row in the table below it, with full identifiers; every row links back to its record at
   the same time. **Fit width** gives an overview; scroll to pan. Large cases draw only the nearest items;
   the table lists the rest. See [relationships.md](relationships.md).
8. **Reports.** After the reveal, "Download Markdown report" includes the recommendation and your
   judgments up to the same time. "Download printable HTML" holds evidence and decision for offline
   reading; open its recommendation before you print it. Both contain the evidence of the case, so treat
   them like the records ([privacy.md](privacy.md#what-appears-in-reports)).

Everything works from the keyboard: Tab between controls, Space to cite, arrow keys between the four calls,
Enter to open a case or save. The diagram is for pointing devices; its table offers the same links and
details from the keyboard. The theme and sidebar controls apply until you reload the page.

## Import

**Evidence import** accepts one synthetic or sanitized case as JSON, up to 1 MiB. The file goes to the local
service only after you confirm and submit, and a successful import is stored at once. A changed case needs a
separate decision to add a version. The link after an import opens the latest version, even if you submitted
an older duplicate. Nothing is sanitized for you, and nothing is collected live.

A capture folder is imported from the command line, or converted first; see
[lab-import.md](lab-import.md):

```bash
python3 -m overstay db import cases/lab/LAB-02
```

Its records have a "Source file" line that opens the file name, its SHA-256, the entry and the original
fields. Event exports appear as records with their period and filter, and "Sources and gaps" names a
filtered or failed one before you decide.

## Simulations

**Experiments** compares three ways of watching invented records. Choose a dataset, think about which rule
you would prefer, then show the results. Each difference leads to the items behind it and to every step
taken for one item. See [experiments.md](experiments.md).

**Capacity** puts those requests into a queue with limited staff. The three-case exercise opens first:
predict both schedules on paper before you look. Then choose an organization, change one input and press
Run. The address holds every input. See [capacity.md](capacity.md).

**Calculations wait for you.** An invented organization takes up to half a second of work, so it is
calculated when you press **Run** or **Open dataset**, choose a dataset under Experiments or ask for the
comparison, and never because a link was opened. A bookmark or a reload fills in the inputs and waits.
Only the three-case exercise and the six-item sample, which take a few milliseconds, open at once.
**Cancel** stops the waiting; the service finishes what it has begun. Results stay until the page is
closed or loaded again, so Back and Forward show them without a second calculation.

Neither touches the case queue.

## Limits

- One local user; no accounts.
- A case page prints in the light colours, whatever the screen shows. A case with thousands of records is
  too long to print from Chromium. Use the reports instead.
- Browsers and devices that were not tried are listed in [testing.md](testing.md#where-it-was-tried).

## Develop

Run the API (`.venv/bin/python -m overstay.api`), then in `frontend/`:

```bash
npm run dev
```

Vite serves the page on `127.0.0.1:5173` and passes `/api` on to the service, so what you save there is
stored in its database. It sends the security headers of the service as well: no other website may show
the page in a frame. Only the rule about the sources of scripts and styles (`default-src`) is missing,
because Vite adds some of its own. A page test compares both servers.

Checks are in [CONTRIBUTING.md](../CONTRIBUTING.md). The test data comes from the real service. After
changing API responses:

```bash
python3 scripts/make_ui_fixtures.py
```
