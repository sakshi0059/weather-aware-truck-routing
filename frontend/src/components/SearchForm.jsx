import { useState } from "react";
import { defaultDeparture } from "../lib/format";

const LOAD_PRESETS = [
  { label: "Empty", value: 0 },
  { label: "25,000 lb", value: 25000 },
  { label: "35,000 lb", value: 35000 },
  { label: "45,000 lb", value: 45000 },
];

export default function SearchForm({ onSubmit, loading }) {
  const [origin, setOrigin] = useState("Dallas, TX");
  const [destination, setDestination] = useState("Denver, CO");
  const [departure, setDeparture] = useState(defaultDeparture());
  const [load, setLoad] = useState(42000);
  const [interval, setInterval] = useState(25);
  const [problem, setProblem] = useState("");

  function submit(e) {
    e.preventDefault();
    if (!origin.trim() || !destination.trim()) return setProblem("Enter an origin and a destination.");
    if (!departure) return setProblem("Pick a departure date and time.");
    const lb = Number(load);
    if (!Number.isFinite(lb) || lb < 0 || lb > 150000) return setProblem("Load must be 0 to 150,000 lb.");
    setProblem("");
    onSubmit({
      origin: origin.trim(),
      destination: destination.trim(),
      departure,
      load_lb: lb,
      interval_mi: Number(interval),
    });
  }

  return (
    <form className="search" onSubmit={submit}>
      <label>
        Origin
        <input value={origin} onChange={(e) => setOrigin(e.target.value)} placeholder="City, State" />
      </label>
      <label>
        Destination
        <input value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="City, State" />
      </label>
      <div className="row">
        <label>
          Departure (origin local time)
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} />
        </label>
        <label>
          Sample every
          <select value={interval} onChange={(e) => setInterval(e.target.value)}>
            <option value={10}>10 miles</option>
            <option value={25}>25 miles</option>
            <option value={50}>50 miles</option>
          </select>
        </label>
      </div>
      <label>
        Load weight (lb)
        <input type="number" min="0" max="150000" step="500" value={load} onChange={(e) => setLoad(e.target.value)} />
      </label>
      <div className="chips">
        {LOAD_PRESETS.map((p) => (
          <button type="button" key={p.value} className={Number(load) === p.value ? "chip on" : "chip"} onClick={() => setLoad(p.value)}>
            {p.label}
          </button>
        ))}
      </div>
      {problem && <p className="error">{problem}</p>}
      <button className="primary" disabled={loading}>
        {loading ? "Analysing routes and weather…" : "Find safest route"}
      </button>
    </form>
  );
}
