import { useEffect } from "react";
import { fmtTime } from "../lib/format";

export default function ForecastSlider({ heatmap, timezone, hour, setHour, playing, setPlaying, visible, setVisible }) {
  useEffect(() => {
    if (!playing) return undefined;
    const id = setInterval(() => setHour((h) => (h >= heatmap.hours ? 0 : h + 1)), 450);
    return () => clearInterval(id);
  }, [playing, heatmap.hours, setHour]);

  const when = new Date(new Date(heatmap.start).getTime() + hour * 3600 * 1000).toISOString();

  return (
    <div className="slider">
      <div className="top">
        <label className="toggle">
          <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} />
          Weather heatmap
        </label>
        <span className="when">
          {hour === 0 ? "Departure" : `+${hour} h`} · {fmtTime(when, timezone)}
        </span>
        <button type="button" className="play" onClick={() => setPlaying((p) => !p)} disabled={!visible}>
          {playing ? "Pause" : "Play"}
        </button>
      </div>
      <input
        type="range"
        min={0}
        max={heatmap.hours}
        value={hour}
        disabled={!visible}
        onChange={(e) => {
          setPlaying(false);
          setHour(Number(e.target.value));
        }}
      />
      <div className="ticks">
        <span>0 h</span><span>12 h</span><span>24 h</span><span>36 h</span><span>48 h</span>
      </div>
    </div>
  );
}
