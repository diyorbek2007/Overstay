export const recordId = (ref: string) => `record-${ref}`;

export function showRecord(ref: string) {
  const target = document.getElementById(recordId(ref));
  if (!target) return;
  target.focus();
  target.scrollIntoView?.({ block: "center" });
  target.classList.add("highlight");
  window.setTimeout(() => target.classList.remove("highlight"), 2100);
}

export function RecordLink({ value }: { value: string }) {
  return (
    <button type="button" className="chip" aria-label={`Show record ${value}`} onClick={() => showRecord(value)}>
      {value}
    </button>
  );
}
