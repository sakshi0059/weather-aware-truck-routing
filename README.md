# Weather-Aware Truck Routing

A React and Django app that helps a truck driver pick the safest of three routes, based on weather along the way, the weight of the load, and travel time.

Live app: _add the Vercel link here_
Walkthrough video: _add the Loom link here_

## What it does

The driver enters an origin, a destination, a departure date and time, and a load weight. The app then:

1. Builds 3 truck routes between the two places.
2. Places a checkpoint every 10, 25 or 50 miles and works out when the truck will reach each one.
3. Looks up the forecast at each checkpoint for the hour the truck arrives there.
4. Classifies each checkpoint (Low, Moderate, High, Severe, No Travel) using the wind, rain, snow and load rules.
5. Ranks the routes and recommends the safest one.
6. Shows everything on a map: routes coloured by risk, checkpoints with ETAs and weather, route cards with a summary, and a weather heatmap with a 0 to 48 hour slider.

## Stack

| Layer | Choice |
| --- | --- |
| Frontend | React 19, Vite, Leaflet and react-leaflet, plain CSS |
| Backend | Django 6, Django REST Framework, gunicorn |
| Routing and geocoding | OpenRouteService (driving-hgv truck profile), served from api.heigit.org |
| Weather | Open-Meteo hourly forecast (no key needed) |
| Hosting | Render (API) and Vercel (frontend) |

## How the logic works

### Routes

The public OpenRouteService alternative-routes option only works for trips under 100 km, which is no use for long-haul trucking. So:

- Route 1 is the direct truck route.
- Routes 2 and 3 are forced through a via point to the left and right of the trip. Near-copies of an existing route are rejected, and dead-end spurs caused by a via point are trimmed out.
- All three requests go out at the same time, and finished route sets are cached for an hour.

### Checkpoints and ETA

A checkpoint is placed every N miles along the route, plus one at the destination. The ETA at a checkpoint is the departure time plus the route duration scaled by the distance travelled (constant average speed).

A departure time without a UTC offset is read as local time at the origin. The origin timezone comes from Open-Meteo.

### Risk rules

Thresholds from the assessment, applied per checkpoint:

| Condition | Low | Moderate | High | Severe | No Travel |
| --- | --- | --- | --- | --- | --- |
| Wind (mph) | below 25 | 25 to 34 | 35 to 44 | 45 to 54 | 55 or more |
| Rain (in/hr) | below 0.10 | 0.10 to 0.25 | 0.25 to 0.50 | 0.50 to 1.00 | above 1.00 |
| Snow (in/hr) | below 0.5 | 0.5 to 1.0 | 1.0 to 2.0 | 2.0 to 3.0 | above 3.0 |

Load rules (strictly greater than the limit):

- Wind 55 mph or more: No Travel for any load.
- Wind 45 to 54 mph and load above 30,000 lb: No Travel.
- Wind 35 to 44 mph and load above 40,000 lb: Severe.

Boundary choices, since the table ranges touch at their edges:

- A value equal to a lower bound belongs to the higher category (35 mph is High, 0.25 in/hr rain is High).
- Rain of exactly 1.00 in/hr and snow of exactly 3.0 in/hr are Severe, because No Travel is "above" those values.
- A checkpoint's level is the worst of its wind, rain and snow levels, after the load rules are applied.

All of this lives in `backend/routing/risk.py` as plain functions with unit tests for every boundary.

### Choosing the best route

Each checkpoint stands for the miles halfway to its neighbours, so the checkpoints add up to the full route length. Miles are then totalled per risk tier. Routes are ranked in the order given in the assessment:

1. Fewest Severe miles
2. Fewest High miles
3. Lowest average risk
4. Shortest travel time

Choices made:

- Severe miles include No Travel miles, and High miles include Severe and No Travel miles. Without this, a stretch marked No Travel could look better than a Severe one.
- Average risk is the mile-weighted mean of the level (Low is 0, No Travel is 4).
- Because this follows the assessment order strictly, the recommended route can be slower than the fastest one. The route cards show how much longer each route takes than the fastest.

### Heatmap

The heatmap uses the same checkpoint locations. For each point the backend returns the risk level, wind, rain and snow for every hour from departure to 48 hours later, using the same load rules. Moving the slider only changes which hour is drawn, so it makes no network calls.

## API

`POST /api/analyze/`

```json
{
  "origin": "Dallas, TX",
  "destination": "Denver, CO",
  "departure": "2026-12-19T03:00",
  "load_lb": 42000,
  "interval_mi": 25
}
```

The response has the geocoded places, the departure in UTC, the origin timezone, three routes (simplified path, checkpoints with ETA and weather, summary, rank and reason), the recommended route id, the heatmap data, and timings in milliseconds.

Other endpoints: `GET /api/routes/` (routes only, for debugging) and `GET /api/health/`.

## Run it locally

You need Python 3.12 or newer, Node 18 or newer, and a free OpenRouteService key from https://account.heigit.org.

Backend:

```
cd backend
python -m venv .venv
.venv\Scripts\activate          # Mac and Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # Mac and Linux: cp .env.example .env
# put your key in ORS_API_KEY inside .env
python manage.py test
python manage.py runserver
```

Frontend, in a second terminal:

```
cd frontend
npm install
copy .env.example .env          # Mac and Linux: cp .env.example .env
npm run dev
```

Open http://localhost:5173.

To find a good trip for testing, run `python scripts/find_bad_weather.py` from the backend folder. It lists the roughest forecast wind and snow at 20 known spots for the next 7 days.

## Deploy

Backend on Render:

1. Push the repo to GitHub.
2. In Render choose New, then Blueprint, and select the repo. It reads `render.yaml`.
3. Set `ORS_API_KEY` and `CORS_ALLOWED_ORIGINS` (your Vercel address, for example `https://your-app.vercel.app`, with no trailing slash).

Frontend on Vercel:

1. Import the repo and set the root directory to `frontend`.
2. Add the environment variable `VITE_API_URL` with the value `https://your-render-service.onrender.com/api`.
3. Deploy, then put the Vercel address into `CORS_ALLOWED_ORIGINS` on Render.

The free Render plan puts the server to sleep after a while. The page pings the server when it loads so it wakes up before the first search.

## Limits and assumptions

- Open-Meteo forecasts reach about 15 days ahead, and about 90 days of past data can be used.
- OpenRouteService free keys allow roughly 40 route requests per minute, and Open-Meteo free use is limited per minute and per day. Route sets are cached for an hour and weather for 15 minutes to stay within this. A 10 mile sample spacing uses more weather requests than 25 miles.
- Weather uses sustained wind at 10 m, rain plus showers, and snowfall, from the model grid. A mountain pass can be rougher than the grid value.
- Constant average speed. Rest stops and hours-of-service rules are not modelled.
- Weather is read at the nearest forecast hour to the ETA.

## Project layout

```
backend/
  config/            Django settings and root urls
  routing/
    risk.py          threshold and load rules
    geo.py           distance, checkpoints, path simplification, spur trimming
    services.py      geocoding and route building (OpenRouteService)
    weather.py       Open-Meteo lookups, caching, timezone
    recommendation.py  mile totals and ranking
    views.py         API endpoints
    tests.py         unit and endpoint tests
  scripts/           helper to find rough weather for demos
frontend/
  src/components/    SearchForm, RouteMap, RouteCard, WeatherHeatmap, ForecastSlider
  src/lib/           risk colours, formatting, risk-coloured path segments
  src/services/      API client
render.yaml          Render service definition
```
