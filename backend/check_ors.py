import os

import requests
from dotenv import load_dotenv

load_dotenv()
key = os.getenv("ORS_API_KEY", "")
print("key length:", len(key))

GEOCODE = "https://api.heigit.org/pelias/v1/search"
DIRECTIONS = "https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/geojson"


def show(label, r):
    print(f"--- {label} ---")
    print("status:", r.status_code)
    print("content-type:", r.headers.get("content-type"))
    print("body:", r.text[:250].replace("\n", " "))


params = {"text": "Dallas, TX", "boundary.country": "US", "size": 1}
show("geocode, key in url", requests.get(GEOCODE, params={**params, "api_key": key}, timeout=30))
show("geocode, key in header", requests.get(GEOCODE, params=params, headers={"Authorization": key}, timeout=30))

body = {"coordinates": [[-96.797, 32.7767], [-104.9903, 39.7392]], "instructions": False}
show(
    "directions, key in header",
    requests.post(DIRECTIONS, json=body, headers={"Authorization": key}, timeout=60),
)
