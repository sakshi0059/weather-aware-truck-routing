import { color, LEVELS } from "../lib/risk";
import { fmtDuration, fmtMiles, fmtShort, fmtTime } from "../lib/format";

function RiskStrip({ checkpoints }) {
  return (
    <div className="strip" title="Risk along the route, start to finish">
      {checkpoints.map((c) => (
        <span key={c.mile} style={{ flex: c.segment_mi || 1, background: color(c.level) }} />
      ))}
    </div>
  );
}

export default function RouteCard({ route, tags, selected, timezone, extraHours = 0, onSelect }) {
  const s = route.summary;
  const clear = s.moderate_miles === 0;
  return (
    <article className={selected ? "card selected" : "card"} onClick={onSelect}>
      <header>
        <h3>Route {route.id}</h3>
        <div className="tags">
          {tags.map((t) => (
            <span key={t} className={t === "Recommended" ? "tag good" : "tag"}>
              {t}
            </span>
          ))}
        </div>
      </header>

      <div className="facts">
        <div><b>{fmtMiles(route.distance_mi)}</b><small>distance</small></div>
        <div><b>{fmtDuration(route.duration_h)}</b><small>drive time</small>
          {extraHours > 0.02 && <small className="delta">+{fmtDuration(extraHours)} vs fastest</small>}</div>
        <div><b>{fmtTime(route.arrival, timezone, false)}</b><small>arrives</small></div>
      </div>

      <RiskStrip checkpoints={route.checkpoints} />

      {clear ? (
        <p className="clear">No weather risk found along this route.</p>
      ) : (
        <ul className="miles">
          {[4, 3, 2, 1].map((i) => {
            const m = s.miles_by_level[LEVELS[i]];
            return m > 0 ? (
              <li key={i}>
                <i style={{ background: color(i) }} />
                {LEVELS[i]} {fmtMiles(m)}
              </li>
            ) : null;
          })}
          <li className="avg">Avg risk {s.avg_risk} / 4</li>
        </ul>
      )}

      {route.reason && <p className="reason">{route.reason}</p>}

      {selected && (
        <details onClick={(e) => e.stopPropagation()}>
          <summary>Checkpoints ({route.checkpoints.length})</summary>
          <div className="tablewrap">
            <table>
              <thead>
                <tr><th>Mile</th><th>ETA</th><th>Wind mph</th><th>Rain in/hr</th><th>Snow in/hr</th><th>Risk</th></tr>
              </thead>
              <tbody>
                {route.checkpoints.map((c) => (
                  <tr key={c.mile}>
                    <td>{Math.round(c.mile)}</td>
                    <td>{fmtShort(c.eta, timezone)}</td>
                    <td>{c.wind_mph}</td>
                    <td>{c.rain_in_hr}</td>
                    <td>{c.snow_in_hr}</td>
                    <td><span className="pill" style={{ background: color(c.level) }}>{LEVELS[c.level]}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </article>
  );
}
