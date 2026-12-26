import { useState } from "react";
import { Icon } from "./Icon";

export function CopyButton({ value, label }: { value: string; label: string }) {
  const [message, setMessage] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setMessage("Copied");
    } catch {
      setMessage("Select the text to copy it manually.");
    }
  }
  return (
    <span className="copy">
      <button type="button" onClick={copy} aria-label={label} title={label} onBlur={() => setMessage("")}>
        <Icon name="copy" />
      </button>
      <span role="status">{message}</span>
    </span>
  );
}
