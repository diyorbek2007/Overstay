import { useRef, useState } from "react";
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

const localValue = (stamp: string) => stamp.slice(0, 19);

/** Turn the input's local time into a timestamp in the case's zone. */
export function toCutoff(value: string, zone: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(value)) return null;
  return `${value.length === 16 ? `${value}:00` : value}${zone}`;
}

export function ReplayBar({ asOf, zone, isDefault, step, onGo }: Props) {
  const [value, setValue] = useState(localValue(asOf));
  const [seen, setSeen] = useState(asOf);
  const [message, setMessage] = useState("");
  const busy = useRef(false);
  const current = useRef(asOf);
  current.current = asOf;

  if (seen !== asOf) {
    setSeen(asOf);
    setValue(localValue(asOf));
    setMessage("");
  }

  async function move(direction: Direction) {
    if (busy.current) return;
    busy.current = true;
    const from = current.current;
    setMessage("");
    try {
      const target = await step(direction);
      // Ignore the answer if the reviewer has moved somewhere else meanwhile.
      if (current.current !== from) return;
      if (target) onGo(target);
      else setMessage(NOTHING[direction]);
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      busy.current = false;
    }
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    // The input holds whole seconds. Left as it is, it means the cutoff being shown.
    const target = value === localValue(asOf) ? asOf : toCutoff(value, zone);
    if (!target) return setMessage("Enter a full date and time.");
    setMessage("");
    onGo(target);
  }

  return (
    <section className="replay" aria-label="Replay">
      <p className="cutoff" role="status">
        Showing what was known at{" "}
        <strong>
          {day(asOf)} {clock(asOf)}
        </strong>{" "}
        {zoneLabel(zone)}
        {isDefault && <span className="muted"> · the case’s review time</span>}
      </p>
      <div className="replay-controls">
        <div className="actions" role="group" aria-label="Step through changes">
          <button type="button" onClick={() => move("start")}>
            <span aria-hidden="true">⏮ </span>Start
          </button>
          <button type="button" onClick={() => move("previous")}>
            <span aria-hidden="true">◀ </span>Previous change
          </button>
          <button type="button" onClick={() => move("next")}>
            Next change<span aria-hidden="true"> ▶</span>
          </button>
          <button type="button" onClick={() => onGo(null)}>
            Reset
          </button>
        </div>
        <form onSubmit={submit} noValidate>
          <label>
            Go to time
            <input
              type="datetime-local"
              step={1}
              value={value}
              onChange={(event) => setValue(event.target.value)}
            />
          </label>
          <button type="submit">Go</button>
        </form>
      </div>
      <p className="replay-message" role="status">
        {message}
      </p>
    </section>
  );
}
