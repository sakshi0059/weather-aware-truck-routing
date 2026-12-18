import { useEffect, useMemo, useState } from "react";
import SearchForm from "./components/SearchForm";
import RouteCard from "./components/RouteCard";
import RouteMap from "./components/RouteMap";
import ForecastSlider from "./components/ForecastSlider";
import { analyzeTrip, warmUp } from "./services/api";
import { LEVELS, LEVEL_COLORS } from "./lib/risk";
import "./index.css";

const sec = (ms) => `${((ms ?? 0) / 1000).toFixed(1)} s`;

function routeTags(routes, recommendedId) {
  const fastest = routes.reduce((a, b) => (b.duration_h < a.duration_h ? b : a));
  const shortest = routes.reduce((a, b) => (b.distance_mi < a.distance_mi ? b : a));
  const tags = {};
  routes.forEach((r) => {
    tags[r.id] = [];
    if (r.id === recommendedId) tags[r.id].push("Recommended");
    if (r.id === fastest.id) tags[r.id].push("Fastest");
    if (r.id === shortest.id && shortest.id !== fastest.id) tags[r.id].push("Shortest");
  });
  return tags;
}

export default function App() {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [showHeat, setShowHeat] = useState(true);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    warmUp();
  }, []);

  async function run(values) {
    setLoading(true);
    setError("");
    setPlaying(false);
    try {
      const data = await analyzeTrip(values);
      setResult(data);
      setSelectedId(data.recommended_route_id);
      setHour(0);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  const tags = useMemo(() => (result ? routeTags(result.routes, result.recommended_route_id) : {}), [result]);
  const fastestHours = useMemo(
    () => (result ? Math.min(...result.routes.map((r) => r.duration_h)) : 0),
    [result],
  );
  const ordered = useMemo(
    () => (result ? [...result.routes].sort((a, b) => a.rank - b.rank) : []),
    [result],
  );

  return (
    <div className="app">
      <aside className="panel">
        <h1>Weather-aware truck routing</h1>
        <p className="sub">Compare three routes by wind, rain, snow, load weight and travel time.</p>
        <SearchForm onSubmit={run} loading={loading} />
        {error && <p className="error banner">{error}</p>}
        {loading && <p className="hint">Building routes and pulling the forecast. This usually takes a few seconds.</p>}

        {result && (
          <>
            <div className="legend">
              {LEVELS.map((l, i) => (
                <span key={l}><i style={{ background: LEVEL_COLORS[i] }} />{l}</span>
              ))}
            </div>
            {ordered.map((r) => (
              <RouteCard
                key={r.id}
                route={r}
                tags={tags[r.id]}
                selected={r.id === selectedId}
                timezone={result.timezone}
                extraHours={r.duration_h - fastestHours}
                onSelect={() => setSelectedId(r.id)}
              />
            ))}
            <p className="foot">
              Analysed in {(result.timing.total_ms / 1000).toFixed(1)} s (places {sec(result.timing.geocode_ms)}, routes{" "}
              {sec(result.timing.routing_ms)}, weather {sec(result.timing.weather_ms)}). Routes are ranked by Severe
              miles, then High miles, then average risk, then travel time (Severe counts No Travel, High counts Severe
              and No Travel). Weather from Open-Meteo, routes from OpenRouteService.
            </p>
          </>
        )}
      </aside>

      <main className="stage">
        <RouteMap result={result} selectedId={selectedId} onSelect={setSelectedId} showHeat={showHeat} hour={hour} />
        {result && (
          <ForecastSlider
            heatmap={result.heatmap}
            timezone={result.timezone}
            hour={hour}
            setHour={setHour}
            playing={playing}
            setPlaying={setPlaying}
            visible={showHeat}
            setVisible={setShowHeat}
          />
        )}
      </main>
    </div>
  );
}
