const paths = {
  queue: "M4 5h16v14H4z M4 10h16 M9 10v9 M4 14.5h16",
  compare: "M9 4v16 M15 4v16 M3 8h6 M15 16h6 M6 5 3 8l3 3 M18 13l3 3-3 3",
  policy: "M5 4h14 M5 12h14 M5 20h14 M9 2v4 M15 10v4 M8 18v4",
  capacity: "M3 20h18 M6 16V9 M12 16V4 M18 16v-5",
  upload: "M4 15v5h16v-5 M12 15V3 M7 8l5-5 5 5",
  time: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l4 2",
  check: "M4 12l5 5L20 6",
  file: "M5 3h10l4 4v14H5z M14 3v6h5 M9 13h6 M9 17h4",
  menu: "M4 6h16 M4 12h16 M4 18h16",
  panel: "M3 4h18v16H3z M10 4v16",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
  copy: "M9 9h11v12H9z M15 6V3H4v12h2",
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21a8 7 0 0 1 16 0",
  next: "m9 5 7 7-7 7",
  prev: "m15 5-7 7 7 7",
  reset: "M4 10a8 8 0 1 1 1 7 M4 4v6h6",
  start: "M5 5v14 M18 5l-9 7 9 7z",
  graph: "M14 5a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M7 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M21 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M12 7v4H5v5 M12 11h7v5",
};

export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}
