import { amount } from "../experiment";
import type { Measure } from "../types";

/** One dimension per plot. Compare approaches within a measure, never across units. */
export function MetricPlot({ metrics, series, selected }: {
  metrics: Measure[];
  series: { id: string; name: string }[];
  selected: string[];
}) {
  return (
    <div className="plots">
      {selected.map((id) => {
        const metric = metrics.find((m) => m.id === id);
        if (!metric) return null;
        const end = metric.unit === "%" ? 100 : Math.max(1, ...Object.values(metric.values).map(v => v ?? 0));
        return (
          <figure className="plot" key={id}>
            <figcaption>{metric.label}
              <span className="sub">0 – {amount(end)} {metric.unit}</span>
            </figcaption>
            {series.map((s) => {
              const value = metric.values[s.id]!;
              return (
                <div className="series" key={s.id} title={metric.definition}>
                  <span>{s.name}</span><strong>{amount(value)}</strong>
                  {value !== null && <div aria-hidden="true"><span style={{ width: value / end * 100 + "%" }} /></div>}
                </div>
              );
            })}
          </figure>
        );
      })}
    </div>
  );
}
