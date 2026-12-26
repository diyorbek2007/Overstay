import { Icon } from "./Icon";
import { useEffect, useRef, useState } from "react";
import { clock, day, zoneLabel } from "../format";

export type Direction = "start" | "previous" | "next";

interface Props {
  /** The cutoff being shown, with its offset. */
  asOf: string;
  zone: string;
  /** True when the cutoff is the one the case file names. */
  isDefault: boolean;
  step: (direction: Direction) => Promise<string | null>;
  /** Show this cutoff; null returns to the case's own review time. */
  onGo: (asOf: string | null) => void;
}

const NOTHING: Record<Direction, string> = {
  start: "There is no recorded evidence to start from.",
  previous: "There is no earlier change.",
  next: "Nothing more changes after this time.",
};

const localValue = (stamp: string) => stamp.replace(/(Z|[+-]\d\d:\d\d)$/, "");

/** Turn the input's local time into a timestamp in the case's zone. */
export function toCutoff(value: string, zone: string): string | null {
  value = value.trim().replace(" ", "T");
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?$/.test(value)) return null;
  const parsed = Date.parse(value + "Z");
  if (!Number.isFinite(parsed) || new Date(parsed).toISOString().slice(0, 16) !== value.slice(0, 16))
    return null;
  return `${value.length === 16 ? `${value}:00` : value}${zone}`;
}

export function ReplayBar({ asOf, zone, isDefault, step, onGo }: Props) {
  const [value, setValue] = useState(localValue(asOf));
  const [seen, setSeen] = useState(asOf);
  const [message, setMessage] = useState("");
  const [moving, setMoving] = useState(false);
  const request = useRef(0);
  useEffect(() => () => { request.current++; }, []);
  const current = useRef(asOf);
  current.current = asOf;

  if (seen !== asOf) {
    setMoving(false);
    request.current++;
    setSeen(asOf);
    setValue(localValue(asOf));
    setMessage("");
  }

  async function move(direction: Direction) {
    if (moving) return;
    const id = ++request.current;
    setMoving(true);
    const from = current.current;
    setMessage("");
    try {
      const target = await step(direction);
      // Ignore the answer if the reviewer has moved somewhere else meanwhile.
      if (current.current !== from || id !== request.current) return;
      if (target) onGo(target);
      else setMessage(NOTHING[direction]);
    } catch (error) {
      if (id === request.current) setMessage((error as Error).message);
    } finally {
      if (id === request.current) setMoving(false);
    }
  }

  function reset() {
    request.current++;
    setMoving(false);
    setValue(localValue(asOf));
    setMessage("");
    onGo(null);
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    request.current++;
    setMoving(false);
    const target = value === localValue(asOf) ? asOf : toCutoff(value, zone);
    if (!target) return setMessage("Enter YYYY-MM-DD HH:MM:SS with up to six fractional digits.");
    setMessage("");
    onGo(target);
  }

  return (
    <section className="replay" aria-label="Replay">
      <p className="cutoff" role="status">
        <Icon name="time" /> Historical replay · Known at{" "}
        <strong>
          {day(asOf)} {clock(asOf)}
        </strong>{" "}
        {zoneLabel(zone)}
        {isDefault && <span className="muted"> · default cutoff</span>}
      </p>
      <div className="replay-controls">
        <div className="actions" role="group" aria-label="Step through changes">
          <button type="button" aria-disabled={moving} onClick={() => move("start")}>
            <Icon name="start" />Start
          </button>
          <button type="button" aria-disabled={moving} onClick={() => move("previous")}>
            <Icon name="prev" />Previous change
          </button>
          <button type="button" aria-disabled={moving} onClick={() => move("next")}>
            Next change <Icon name="next" />
          </button>
          <button type="button" onClick={reset}>
            <Icon name="reset" />Reset
          </button>
        </div>
        <form onSubmit={submit} noValidate>
          <label>
            Go to time
            <input
              type="text"
              placeholder="YYYY-MM-DD HH:MM:SS"
              title="Case time, e.g. 2026-12-10 09:42:01.000001"
              autoComplete="off"
              value={value}
              onChange={(event) => setValue(event.target.value)}
            />
          </label>
          <button type="submit" className="primary">Go</button>
        </form>
      </div>
      <p className="replay-message" role="status">
        {moving ? "Finding change…" : message}
      </p>
    </section>
  );
}
