import requests
from django.conf import settings

ORS_BASE_URL = "https://api.openrouteservice.org"

def geocode_location(place: str) -> tuple[float, float]:
    """Convert a place name to (longitude, latitude)."""
    url = f"{ORS_BASE_URL}/geocode/search"
    params = {
        "api_key": settings.ORS_API_KEY,
        "text": place,
        "boundary.country": "US",
        "size": 1,
    }
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    if not data["features"]:
        raise ValueError(f"Could not geocode location: {place}")

    coords = data["features"][0]["geometry"]["coordinates"]
    return coords[0], coords[1]  # lon, lat


def get_route(start_place: str, finish_place: str) -> dict:
    """
    Returns:
      - total_distance_miles: float
      - waypoints: list of (lon, lat) sampled every ~50 miles along the route
    """
    start_lon, start_lat = geocode_location(start_place)
    finish_lon, finish_lat = geocode_location(finish_place)

    url = f"{ORS_BASE_URL}/v2/directions/driving-car"
    headers = {"Authorization": settings.ORS_API_KEY}
    body = {
        "coordinates": [[start_lon, start_lat], [finish_lon, finish_lat]],
        "instructions": False,
        "geometry": True,
    }

    resp = requests.post(url, json=body, headers=headers, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    route = data["routes"][0]
    total_meters = route["summary"]["distance"]
    total_miles = total_meters * 0.000621371

    # Decode geometry — ORS returns encoded polyline
    encoded = route["geometry"]
    coords = _decode_polyline(encoded)  # list of (lat, lon)

    # Sample waypoints roughly every 50 miles for station matching
    waypoints = _sample_waypoints(coords, total_meters)

    return {
        "total_distance_miles": round(total_miles, 2),
        "start_coords": [start_lat, start_lon],
        "finish_coords": [finish_lat, finish_lon],
        "waypoints": waypoints,  # [(lat, lon), ...]
        "full_geometry": coords,
    }


def _decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode Google-style encoded polyline into list of (lat, lon)."""
    coords = []
    index, lat, lng = 0, 0, 0
    while index < len(encoded):
        for is_lng in (False, True):
            shift, result = 0, 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append((lat / 1e5, lng / 1e5))
    return coords


def _sample_waypoints(coords: list, total_meters: float) -> list[tuple[float, float]]:
    """Sample coordinates every ~50 miles (80,000 meters) along the route."""
    if not coords:
        return []

    sample_interval = 80_000  # meters
    sampled = [coords[0]]
    accumulated = 0.0
    prev = coords[0]

    step = total_meters / len(coords)  # approximate meters per coord point

    for coord in coords[1:]:
        accumulated += step
        if accumulated >= sample_interval:
            sampled.append(coord)
            accumulated = 0.0
        prev = coord

    sampled.append(coords[-1])
    return sampled