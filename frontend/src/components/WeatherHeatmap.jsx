import { memo } from "react";
import { Circle, Pane, Tooltip } from "react-leaflet";
import { color, LEVELS } from "../lib/risk";

function Point({ p, hour, radius }) {
  const level = p.levels[hour];
  return (
    <Circle
      center={[p.lat, p.lon]}
      radius={radius}
      pathOptions={{
        stroke: false,
        fillColor: color(level),
        fillOpacity: level === 0 ? 0.18 : 0.42,
      }}
    >
      <Tooltip sticky>
        <b>{LEVELS[level]}</b>
        <br />
        Wind {p.wind_mph[hour]} mph
        <br />
        Rain {p.rain_in_hr[hour]} in/hr
        <br />
        Snow {p.snow_in_hr[hour]} in/hr
      </Tooltip>
    </Circle>
  );
}

const MemoPoint = memo(Point);

export default function WeatherHeatmap({ heatmap, hour }) {
  // circles are sized from the spacing so neighbours overlap into a continuous corridor
  const radius = Math.max(15000, heatmap.spacing_mi * 1000);
  return (
    <Pane name="heat" style={{ zIndex: 350 }}>
      {heatmap.points.map((p) => (
        <MemoPoint key={`${p.lat},${p.lon}`} p={p} hour={hour} radius={radius} />
      ))}
    </Pane>
  );
}
