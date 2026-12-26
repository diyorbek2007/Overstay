import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { printable } from "../format";
import { caseHref } from "../route";
import { CopyButton } from "./CopyButton";
import { Icon } from "./Icon";

const example = "python3 -m overstay capture cases/lab/LAB-02 --output case.json";

export function ImportView() {
  const heading = useRef<HTMLHeadingElement>(null);
  const [file, select] = useState<File>();
  const [confirmed, confirm] = useState(false);
  const [busy, pending] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [error, fail] = useState("");
  const [result, finish] = useState<Awaited<ReturnType<typeof api.importCase>>>();
  useEffect(() => heading.current?.focus(), []);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!file || !confirmed || busy || result) return;
    pending(true);
    fail("");
    try {
      // Send original bytes so duplicate keys and invalid encoding reach the existing validator.
      finish(await api.importCase(file, conflict));
    } catch (e) {
      const path = e instanceof ApiError && e.where ? printable(e.where) + " · " : "";
      fail(path + printable((e as Error).message));
      if (e instanceof ApiError && e.status === 409 && e.message.includes("Import as a new version")) {
        setConflict(true);
        confirm(false);
      }
    } finally {
      pending(false);
    }
  }

  return (
    <article>
      <h1 ref={heading} tabIndex={-1}>Evidence import</h1>
      <p className="muted">Import one normalized case into the local database. The service validates the file before storing it.</p>
      <div className="columns even">
        <section className="panel">
          <h2>Case document</h2>
          <form onSubmit={submit}>
            <label className="field">JSON file · up to 1 MiB
              <input type="file" accept=".json,application/json" disabled={busy}
                onChange={(event) => {
                  const next = event.target.files?.[0];
                  const invalid = next && (!next.size || next.size > 1048576 || !/\.json$/i.test(next.name));
                  select(invalid ? undefined : next);
                  fail(invalid ? "Choose a nonempty .json file up to 1 MiB." : "");
                  confirm(false);
                  setConflict(false);
                  finish(undefined);
                }} />
            </label>
            <p>Remove real names, identifiers and private text before import. Saved evidence is append-only. Reports repeat visible records.</p>
            {!result && <>
              {error && <p className="failure" role="alert">{error}</p>}
              <label className="choice">
                <input type="checkbox" disabled={!file || busy} checked={confirmed}
                  onChange={(event) => confirm(event.target.checked)} />
                <span>{conflict ? "Append a new evidence version and keep previous versions." : "This case is synthetic or sanitized."}</span>
              </label>
              <div className="actions">
                <button className="primary" disabled={!confirmed || busy}>
                  <Icon name="upload" /> {busy ? "Validating…" : conflict ? "Append version" : "Validate and import"}
                </button>
              </div>
            </>}
          </form>
          {result && <div role="status">
            <h3>{result.status === "unchanged" ? "Already stored" : "Import complete"}</h3>
            <p>{result.case_id} · version {result.version}</p>
            <p>SHA-256 <code>{result.sha256}</code></p>
            <a href={caseHref(result.case_id)}>Open latest case version</a>
          </div>}
        </section>
        <section className="panel">
          <h2>From an offline capture</h2>
          <p>Prepare capture.json, Security event XML, membership CSV and approval JSON in one folder. Run the converter locally from the repository, then choose its output here.</p>
          <p className="muted">Synthetic example · use a fresh output filename</p>
          <pre><code>{example}</code> <CopyButton value={example} label="Copy conversion example" /></pre>
          <p>Check the listed files, filters and gaps before importing. See <code>docs/lab-import.md</code> for the schema.</p>
          <p className="notice">Tested with synthetic captures only. Raw EVTX and Wazuh files are unsupported.</p>
        </section>
      </div>
    </article>
  );
}
