import math
import pandas as pd
from pathlib import Path
from django.conf import settings

TANK_RANGE_MILES = 500
MPG = 10
_df_cache = None  # in-memory cache so CSV loads only once


def _load_fuel_data() -> pd.DataFrame:
    global _df_cache
    if _df_cache is not None:
        return _df_cache

    df = pd.read_csv(settings.FUEL_PRICES_CSV)
    df.columns = df.columns.str.strip()
    df["City"] = df["City"].str.strip()
    df["State"] = df["State"].str.strip()

    # Drop rows missing price or location
    df = df.dropna(subset=["Retail Price", "City", "State"])

    # Keep cheapest price per city+state
    df = df.sort_values("Retail Price").drop_duplicates(subset=["City", "State"])
    df = df.reset_index(drop=True)

    _df_cache = df
    return df


def _haversine(lat1, lon1, lat2, lon2) -> float:
    """Distance in miles between two lat/lon points."""
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def find_optimal_stops(waypoints: list[tuple], total_distance_miles: float) -> dict:
    """
    Algorithm:
      - Divide route into segments of max 500 miles
      - For each segment boundary, find the cheapest fuel station
        within 50 miles of the nearest waypoint
      - Return list of stops + total fuel cost
    """
    df = _load_fuel_data()
    num_stops = math.ceil(total_distance_miles / TANK_RANGE_MILES) - 1

    stops = []
    total_fuel_cost = 0.0

    if num_stops <= 0:
        # No stop needed — just calculate cost for full trip
        avg_price = df["Retail Price"].mean()
        gallons = total_distance_miles / MPG
        total_fuel_cost = round(gallons * avg_price, 2)
        return {"stops": [], "total_fuel_cost": total_fuel_cost}

    # Pick waypoints evenly spread across the route for each stop
    # e.g., 1200 miles → 2 stops → at ~400 and ~800 mile marks
    segment_size = total_distance_miles / (num_stops + 1)

    for i in range(1, num_stops + 1):
        target_fraction = (i * segment_size) / total_distance_miles
        waypoint_index = int(target_fraction * (len(waypoints) - 1))
        waypoint_index = max(0, min(waypoint_index, len(waypoints) - 1))
        ref_lat, ref_lon = waypoints[waypoint_index]

        # Find cheapest station within 50 miles of this waypoint
        best = _find_cheapest_near(df, ref_lat, ref_lon, radius_miles=50)

        if best is None:
            # Widen search to 100 miles if nothing found
            best = _find_cheapest_near(df, ref_lat, ref_lon, radius_miles=100)

        if best is not None:
            stops.append(best)

    # Calculate total cost: (total miles / MPG) * weighted avg price of stops
    if stops:
        avg_price = sum(s["price_per_gallon"] for s in stops) / len(stops)
    else:
        avg_price = df["Retail Price"].mean()

    gallons_needed = total_distance_miles / MPG
    total_fuel_cost = round(gallons_needed * avg_price, 2)

    return {
        "stops": stops,
        "total_fuel_cost": total_fuel_cost,
        "total_gallons": round(gallons_needed, 2),
    }


def _find_cheapest_near(df, ref_lat, ref_lon, radius_miles=50):
    """Find the cheapest station within radius_miles of a point."""
    candidates = []

    for _, row in df.iterrows():
        # We don't have lat/lon in CSV — use state center as proxy
        state_lat, state_lon = _state_center(row["State"])
        if state_lat is None:
            continue
        dist = _haversine(ref_lat, ref_lon, state_lat, state_lon)
        # Filter by state proximity first (rough pass)
        if dist <= radius_miles * 3:
            candidates.append((dist, row))

    if not candidates:
        return None

    # Sort by price (cheapest first), then pick closest among cheapest 5
    candidates.sort(key=lambda x: x[1]["Retail Price"])
    top_cheap = candidates[:5]
    top_cheap.sort(key=lambda x: x[0])  # among cheapest, pick closest

    _, row = top_cheap[0]
    return {
        "name": row["Truckstop Name"],
        "city": row["City"],
        "state": row["State"],
        "address": row["Address"],
        "price_per_gallon": round(float(row["Retail Price"]), 3),
    }


# Approximate center lat/lon for each US state
STATE_CENTERS = {
    "AL": (32.7794, -86.8287), "AK": (64.0685, -153.3694), "AZ": (34.2744, -111.6602),
    "AR": (34.8938, -92.4426), "CA": (37.1841, -119.4696), "CO": (38.9972, -105.5478),
    "CT": (41.6219, -72.7273), "DE": (38.9896, -75.5050), "FL": (28.6305, -82.4497),
    "GA": (32.6415, -83.4426), "HI": (20.2927, -156.3737), "ID": (44.3509, -114.6130),
    "IL": (40.0417, -89.1965), "IN": (39.8942, -86.2816), "IA": (42.0751, -93.4960),
    "KS": (38.4937, -98.3804), "KY": (37.5347, -85.3021), "LA": (31.0689, -91.9968),
    "ME": (45.3695, -69.2428), "MD": (39.0550, -76.7909), "MA": (42.2596, -71.8083),
    "MI": (44.3467, -85.4102), "MN": (46.2807, -94.3053), "MS": (32.7364, -89.6678),
    "MO": (38.3566, -92.4580), "MT": (47.0527, -109.6333), "NE": (41.5378, -99.7951),
    "NV": (39.3289, -116.6312), "NH": (43.6805, -71.5811), "NJ": (40.1907, -74.6728),
    "NM": (34.4071, -106.1126), "NY": (42.9538, -75.5268), "NC": (35.5557, -79.3877),
    "ND": (47.4501, -100.4659), "OH": (40.2862, -82.7937), "OK": (35.5889, -97.4943),
    "OR": (43.9336, -120.5583), "PA": (40.8781, -77.7996), "RI": (41.6762, -71.5562),
    "SC": (33.9169, -80.8964), "SD": (44.4443, -100.2263), "TN": (35.8580, -86.3505),
    "TX": (31.4757, -99.3312), "UT": (39.3210, -111.0937), "VT": (44.0687, -72.6658),
    "VA": (37.5215, -78.8537), "WA": (47.3826, -120.4472), "WV": (38.6409, -80.6227),
    "WI": (44.6243, -89.9941), "WY": (42.9957, -107.5512), "DC": (38.9072, -77.0369),
}

def _state_center(state_abbr: str):
    coords = STATE_CENTERS.get(state_abbr.strip().upper())
    if coords:
        return coords
    return None, None