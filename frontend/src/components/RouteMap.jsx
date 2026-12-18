import { useEffect, useMemo } from "react";
import L from "leaflet";
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import WeatherHeatmap from "./WeatherHeatmap";
import { color, LEVELS } from "../lib/risk";
import { riskSegments } from "../lib/segments";
import { fmtTime } from "../lib/format";

const pin = (label) =>
  L.divIcon({ className: "pin", html: `<span>${label}</span>`, iconSize: [28, 28], iconAnchor: [14, 14] });

function FitBounds({ routes }) {
  const map = useMap();
  useEffect(() => {
    if (!routes.length) return;
    const pts = routes.flatMap((r) => r.path);
    map.fitBounds(L.latLngBounds(pts), { padding: [40, 40] });
  }, [routes, map]);
  return null;
}

function SelectedRoute({ route }) {
  const segments = useMemo(() => riskSegments(route), [route]);
  return (
    <>
      <Polyline positions={route.path} pathOptions={{ color: "#fff", weight: 10, opacity: 0.95 }} interactive={false} />
      {segments.map((s, i) => (
        <Polyline key={i} positions={s.positions} pathOptions={{ color: color(s.level), weight: 6, opacity: 1, lineCap: "butt" }} />
      ))}
    </>
  );
}

export default function RouteMap({ result, selectedId, onSelect, showHeat, hour }) {
  const routes = result?.routes ?? [];
  const selected = routes.find((r) => r.id === selectedId);
  const tz = result?.timezone;

  return (
    <MapContainer center={[39.5, -98.35]} zoom={4} preferCanvas className="map">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <FitBounds routes={routes} />

      {result && showHeat && <WeatherHeatmap heatmap={result.heatmap} hour={hour} />}

      {routes
        .filter((r) => r.id !== selectedId)
        .map((r) => (
          <Polyline
            key={r.id}
            positions={r.path}
            pathOptions={{ color: "#7b8794", weight: 4, opacity: 0.8, dashArray: "8 8" }}
            eventHandlers={{ click: () => onSelect(r.id) }}
          >
            <Popup>Route {r.id}. Click the card or the line to select it.</Popup>
          </Polyline>
        ))}

      {selected && <SelectedRoute route={selected} />}

      {selected &&
        selected.checkpoints.map((c) => (
          <CircleMarker
            key={c.mile}
            center={[c.lat, c.lon]}
            radius={6}
            pathOptions={{ color: "#fff", weight: 2, fillColor: color(c.level), fillOpacity: 1 }}
          >
            <Popup>
              <b>Mile {Math.round(c.mile)}</b>
              <br />
              ETA {fmtTime(c.eta, tz)}
              <br />
              Wind {c.wind_mph} mph · Rain {c.rain_in_hr} in/hr · Snow {c.snow_in_hr} in/hr
              <br />
              <b style={{ color: color(c.level) }}>{LEVELS[c.level]}</b>
            </Popup>
          </CircleMarker>
        ))}

      {result && <Marker position={[result.origin.lat, result.origin.lon]} icon={pin("A")} />}
      {result && <Marker position={[result.destination.lat, result.destination.lon]} icon={pin("B")} />}
    </MapContainer>
  );
}
