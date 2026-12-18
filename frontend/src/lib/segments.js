const R = 3958.8;
const rad = (d) => (d * Math.PI) / 180;

function haversineMi(a, b) {
  const dLat = rad(b[0] - a[0]);
  const dLon = rad(b[1] - a[1]);
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/**
 * Split a route's path into runs of the same risk level.
 * Each checkpoint covers the miles halfway to its neighbours, same as the backend.
 * Returns [{ level, positions: [[lat, lon], ...] }]
 */
export function riskSegments(route) {
  const path = route.path;
  const cps = route.checkpoints;
  if (path.length < 2 || cps.length === 0) return [];

  const cum = [0];
  for (let i = 1; i < path.length; i++) cum.push(cum[i - 1] + haversineMi(path[i - 1], path[i]));
  const total = cps[cps.length - 1].mile || cum[cum.length - 1];
  const scale = total / cum[cum.length - 1];

  const bounds = cps.map((cp, i) =>
    i === cps.length - 1 ? Infinity : (cp.mile + cps[i + 1].mile) / 2,
  );

  const groups = [];
  let ci = 0;
  let cur = null;
  for (let i = 1; i < path.length; i++) {
    const mid = ((cum[i - 1] + cum[i]) / 2) * scale;
    while (ci < cps.length - 1 && mid > bounds[ci]) ci++;
    const level = cps[ci].level;
    if (cur && cur.level === level) {
      cur.positions.push(path[i]);
    } else {
      cur = { level, positions: [path[i - 1], path[i]] };
      groups.push(cur);
    }
  }
  return groups;
}
