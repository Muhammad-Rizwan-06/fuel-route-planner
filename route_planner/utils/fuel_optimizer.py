import math
import csv
import io
import urllib.request
import pandas as pd
from django.conf import settings

TANK_RANGE_MILES = 500
MPG = 10
_df_cache = None
_city_coords_cache = None

CITIES_DB_URL = "https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv"


def _load_city_coords() -> dict:
    """
    Downloads US cities DB once, builds city|state -> (lat, lon) lookup.
    Cached in memory after first load.
    """
    global _city_coords_cache
    if _city_coords_cache is not None:
        return _city_coords_cache

    print("📍 Loading US cities coordinates database...")
    try:
        with urllib.request.urlopen(CITIES_DB_URL, timeout=15) as r:
            content = r.read().decode("utf-8")
        reader = csv.DictReader(io.StringIO(content))
        coords = {}
        for row in reader:
            key = f"{row['CITY'].strip().upper()}|{row['STATE_CODE'].strip().upper()}"
            coords[key] = (float(row["LATITUDE"]), float(row["LONGITUDE"]))
        _city_coords_cache = coords
        print(f"✅ Loaded {len(coords)} city coordinates")
    except Exception as e:
        print(f"⚠️  Could not load cities DB: {e} — falling back to state centers")
        _city_coords_cache = {}

    return _city_coords_cache


def _load_fuel_data() -> pd.DataFrame:
    global _df_cache
    if _df_cache is not None:
        return _df_cache

    df = pd.read_csv(settings.FUEL_PRICES_CSV)
    df.columns = df.columns.str.strip()
    df["City"]  = df["City"].str.strip()
    df["State"] = df["State"].str.strip()
    df = df.dropna(subset=["Retail Price", "City", "State"])
    df = df.sort_values("Retail Price").drop_duplicates(subset=["City", "State"])
    df = df.reset_index(drop=True)
    _df_cache = df
    return df


def _haversine(lat1, lon1, lat2, lon2) -> float:
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi    = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _min_distance_to_route(s_lat, s_lon, route_points, sample_every=5) -> float:
    """Minimum distance in miles from a point to any route point."""
    min_dist = float("inf")
    for i in range(0, len(route_points), sample_every):
        r_lat, r_lon = route_points[i]
        d = _haversine(s_lat, s_lon, r_lat, r_lon)
        if d < min_dist:
            min_dist = d
    return min_dist


def find_optimal_stops(waypoints: list, total_distance_miles: float, full_geometry: list = None) -> dict:
    df          = _load_fuel_data()
    city_coords = _load_city_coords()
    route_points = full_geometry if full_geometry else waypoints

    num_stops = math.ceil(total_distance_miles / TANK_RANGE_MILES) - 1

    if num_stops <= 0:
        avg_price = df["Retail Price"].mean()
        gallons   = total_distance_miles / MPG
        return {
            "stops": [],
            "total_fuel_cost": round(gallons * avg_price, 2),
            "total_gallons":   round(gallons, 2),
        }

    segment_size = total_distance_miles / (num_stops + 1)
    stops = []

    for i in range(1, num_stops + 1):
        fraction = (i * segment_size) / total_distance_miles
        wp_index = int(fraction * (len(waypoints) - 1))
        wp_index = max(0, min(wp_index, len(waypoints) - 1))
        ref_lat, ref_lon = waypoints[wp_index]

        best = _find_best_station(df, city_coords, route_points, ref_lat, ref_lon, max_route_dist=50)
        if best is None:
            best = _find_best_station(df, city_coords, route_points, ref_lat, ref_lon, max_route_dist=100)
        if best is None:
            best = _find_best_station(df, city_coords, route_points, ref_lat, ref_lon, max_route_dist=150)

        if best:
            stops.append(best)

    avg_price = (sum(s["price_per_gallon"] for s in stops) / len(stops)) if stops else df["Retail Price"].mean()
    gallons   = total_distance_miles / MPG

    return {
        "stops":           stops,
        "total_fuel_cost": round(gallons * avg_price, 2),
        "total_gallons":   round(gallons, 2),
    }


def _find_best_station(df, city_coords, route_points, ref_lat, ref_lon, max_route_dist=50):
    candidates = []

    for _, row in df.iterrows():
        key = f"{row['City'].upper()}|{row['State'].upper()}"
        coords = city_coords.get(key)

        if coords:
            s_lat, s_lon = coords
        else:
            # Fallback to state center for unmatched cities
            s_lat, s_lon = _state_center(row["State"])
            if s_lat is None:
                continue

        # Fast pre-filter: skip if too far from target waypoint
        rough_dist = _haversine(ref_lat, ref_lon, s_lat, s_lon)
        if rough_dist > max_route_dist * 2:
            continue

        # Precise: distance from nearest route point
        route_dist = _min_distance_to_route(s_lat, s_lon, route_points)

        if route_dist <= max_route_dist:
            candidates.append((float(row["Retail Price"]), route_dist, s_lat, s_lon, row))

    if not candidates:
        return None

    # Cheapest first, then closest as tiebreaker
    candidates.sort(key=lambda x: (x[0], x[1]))
    price, route_dist, s_lat, s_lon, row = candidates[0]

    return {
        "name":                      row["Truckstop Name"],
        "city":                      row["City"],
        "state":                     row["State"],
        "address":                   row["Address"],
        "price_per_gallon":          round(price, 3),
        "lat":                       s_lat,
        "lon":                       s_lon,
        "distance_from_route_miles": round(route_dist, 1),
    }


STATE_CENTERS = {
    "AL": (32.7794, -86.8287), "AK": (64.0685, -153.3694), "AZ": (34.2744, -111.6602),
    "AR": (34.8938, -92.4426), "CA": (37.1841, -119.4696), "CO": (38.9972, -105.5478),
    "CT": (41.6219, -72.7273), "DE": (38.9896, -75.5050),  "FL": (28.6305, -82.4497),
    "GA": (32.6415, -83.4426), "HI": (20.2927, -156.3737), "ID": (44.3509, -114.6130),
    "IL": (40.0417, -89.1965), "IN": (39.8942, -86.2816),  "IA": (42.0751, -93.4960),
    "KS": (38.4937, -98.3804), "KY": (37.5347, -85.3021),  "LA": (31.0689, -91.9968),
    "ME": (45.3695, -69.2428), "MD": (39.0550, -76.7909),  "MA": (42.2596, -71.8083),
    "MI": (44.3467, -85.4102), "MN": (46.2807, -94.3053),  "MS": (32.7364, -89.6678),
    "MO": (38.3566, -92.4580), "MT": (47.0527, -109.6333), "NE": (41.5378, -99.7951),
    "NV": (39.3289, -116.6312),"NH": (43.6805, -71.5811),  "NJ": (40.1907, -74.6728),
    "NM": (34.4071, -106.1126),"NY": (42.9538, -75.5268),  "NC": (35.5557, -79.3877),
    "ND": (47.4501, -100.4659),"OH": (40.2862, -82.7937),  "OK": (35.5889, -97.4943),
    "OR": (43.9336, -120.5583),"PA": (40.8781, -77.7996),  "RI": (41.6762, -71.5562),
    "SC": (33.9169, -80.8964), "SD": (44.4443, -100.2263), "TN": (35.8580, -86.3505),
    "TX": (31.4757, -99.3312), "UT": (39.3210, -111.0937), "VT": (44.0687, -72.6658),
    "VA": (37.5215, -78.8537), "WA": (47.3826, -120.4472), "WV": (38.6409, -80.6227),
    "WI": (44.6243, -89.9941), "WY": (42.9957, -107.5512), "DC": (38.9072, -77.0369),
}

def _state_center(state_abbr: str):
    coords = STATE_CENTERS.get(state_abbr.strip().upper())
    return coords if coords else (None, None)