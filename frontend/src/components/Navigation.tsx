import { useRef, useState } from "react";
import type { Route } from "../route";
import mark from "../mark.svg";
import { Icon } from "./Icon";

export function Navigation({ view, queue }: { view: Route["view"]; queue: string }) {
  const [open, setOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const active = view === "case" || view === "relationships" ? "queue" : view;
  const groups = [
    ["Investigations", [["queue", "Queue", queue], ["compare", "Compare timelines", "#/compare"]]],
    ["Simulation", [["policy", "Experiments", "#/experiments"], ["capacity", "Capacity", "#/capacity"]]],
    ["Data", [["upload", "Evidence import", "#/import"]]],
  ] as const;

  return (
    <header className="rail" onKeyDown={(e) => {
      if (e.key === "Escape" && open) {
        setOpen(false);
        toggle.current?.focus();
      }
    }}>
      <div className="brand-row">
        <a className="brand" aria-label="Overstay" href={queue} onClick={() => setOpen(false)}>
          <img src={mark} width="32" height="32" alt="" /><span>Overstay</span>
        </a>
        <button ref={toggle} className="mobile-menu" aria-expanded={open} aria-controls="navigation"
          onClick={() => setOpen(!open)}><Icon name="menu" /> Menu</button>
      </div>
      <nav id="navigation" className={open ? "open" : ""} aria-label="Main">
        {groups.map(([group, items]) => (
          <div key={group}>
            <span className="eyebrow">{group}</span>
            {items.map(([icon, label, href]) => (
              <a key={href} href={href} title={label} aria-label={label}
                aria-current={(icon === "queue" ? active === "queue" : href === "#/" + active)
                  ? (view === active ? "page" : "location") : undefined}
                onClick={() => setOpen(false)}>
                <Icon name={icon} /><span>{label}</span>
              </a>
            ))}
          </div>
        ))}
      </nav>
      <div className="privacy"><Icon name="lock" /><span>Local workspace<small>Read-only access review</small></span></div>
    </header>
  );
}
