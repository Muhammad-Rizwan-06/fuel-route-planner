# Fuel Route Optimizer API

A Django REST API that calculates the optimal (most cost-effective) fuel stops along a driving route within the USA, based on real truck stop fuel price data.

---

## Tech Stack

- **Django 5.x** + **Django REST Framework**
- **OpenRouteService API** (free) — routing & geocoding
- **Pandas** — fuel price CSV processing
- **Python 3.11**

---

## Setup Instructions

### 1. Clone & create virtual environment

```bash
git clone https://github.com/Muhammad-Rizwan-06/fuel-route-planner.git
cd fuel-route-api
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate   # Mac/Linux
```

### 2. Install dependencies

```bash
pip install django djangorestframework requests pandas
```

### 3. Add fuel prices CSV

Place `fuel_prices.csv` in the project root (same level as `manage.py`).

### 4. Configure settings

In `fuel_route/settings.py`, add at the bottom:

```python
ORS_API_KEY = 'your_openrouteservice_api_key'
FUEL_PRICES_CSV = BASE_DIR / 'fuel_prices.csv'
```

Get a free API key at: https://openrouteservice.org/dev/#/signup

### 5. Run the server

```bash
python manage.py migrate
python manage.py runserver
```

---

## API Reference

### `POST /api/route`

Returns an optimal fuel stop plan for a route between two US locations.

#### Request Body

```json
{
  "start": "New York, NY",
  "finish": "Los Angeles, CA"
}
```

| Field    | Type   | Required | Description                        |
|----------|--------|----------|------------------------------------|
| `start`  | string | Yes      | Starting location (city, state)    |
| `finish` | string | Yes      | Destination location (city, state) |

#### Example Response

```json
{
    "route": {
        "start": "New York, NY",
        "finish": "Los Angeles, CA",
        "total_distance_miles": 2797.3,
        "total_stops_needed": 5,
        "start_coords": [
            40.68295,
            -73.9708
        ],
        "finish_coords": [
            34.05513,
            -118.25703
        ],
        "map_url": "https://www.google.com/maps/dir/New+York,+NY/Youngstown,+OH/Utica,+IL/Waco,+NE/Palisade,+CO/Fillmore,+UT/Los+Angeles,+CA"
    },
    "fuel_stops": [
        {
            "name": "SHEETZ #639",
            "city": "Youngstown",
            "state": "OH",
            "address": "I-80 Exit 223",
            "price_per_gallon": 3.059,
            "lat": 41.0986,
            "lon": -80.6474,
            "distance_from_route_miles": 3.8
        },
        {
            "name": "CASEYS #3686",
            "city": "Utica",
            "state": "IL",
            "address": "I-80 EXIT 81",
            "price_per_gallon": 2.969,
            "lat": 41.363033,
            "lon": -89.000795,
            "distance_from_route_miles": 0.7
        },
        {
            "name": "AKAL TRAVEL CENTER",
            "city": "Waco",
            "state": "NE",
            "address": "I-80 EX 360",
            "price_per_gallon": 2.799,
            "lat": 40.919826,
            "lon": -97.453352,
            "distance_from_route_miles": 6.8
        },
        {
            "name": "PWI #535",
            "city": "Palisade",
            "state": "CO",
            "address": "I-70, EXIT 47",
            "price_per_gallon": 3.379,
            "lat": 39.103178,
            "lon": -108.367977,
            "distance_from_route_miles": 1.1
        },
        {
            "name": "Golden Gate Fillmore",
            "city": "Fillmore",
            "state": "UT",
            "address": "SR 99",
            "price_per_gallon": 3.297,
            "lat": 38.980539,
            "lon": -112.331321,
            "distance_from_route_miles": 18.7
        }
    ],
    "summary": {
        "total_stops_needed": 5,
        "total_gallons_needed": 279.73,
        "total_fuel_cost_usd": 867.33,
        "vehicle_mpg": 10,
        "tank_range_miles": 500
    }
}
```

#### Error Responses

| Status | Meaning                              |
|--------|--------------------------------------|
| 400    | Missing `start` or `finish` field, or location could not be geocoded |
| 502    | OpenRouteService API error           |

---

## How It Works

### 1. Geocoding & Routing (1 API call)
The start and finish locations are geocoded and a driving route is fetched from **OpenRouteService** in a single API call. The route geometry is decoded and sampled into waypoints every ~50 miles.

### 2. Fuel Stop Optimization
- The total route distance is divided into segments of max **500 miles** (vehicle tank range)
- For each required stop, the algorithm finds the waypoint at that distance mark
- It searches the fuel price dataset for the **cheapest station** within 50 miles of that waypoint (widens to 100 miles if none found)
- Among the cheapest candidates, it picks the one **closest to the route**

### 3. Cost Calculation
```
Total Gallons = Total Miles / 10 MPG
Total Cost    = Total Gallons × Average Price of Selected Stops
```

### 4. Map URL
A Google Maps directions link is generated with all fuel stops as waypoints, allowing visual verification of the route.

---

## Project Structure

```
fuel-route-api/
├── fuel_route/
│   ├── settings.py
│   └── urls.py
├── route_planner/
│   ├── utils/
│   │   ├── ors_client.py       # OpenRouteService integration
│   │   └── fuel_optimizer.py   # Fuel stop selection algorithm
│   ├── views.py                # API endpoint
│   └── urls.py
├── fuel_prices.csv
└── manage.py
```

---

## Design Decisions

- **Single external API call** — route + geocoding resolved in one ORS request, meeting the requirement of minimal external calls
- **CSV loaded once into memory** — Pandas DataFrame is cached on first request, keeping subsequent calls fast
- **State-center coordinates** — since the fuel CSV has no lat/lon, US state center coordinates are used as a proxy for station location matching. This is a practical tradeoff that keeps the solution self-contained without requiring a geocoding call per station
- **Cheapest-first, then closest** — among nearby stations, price is prioritized over distance since cost-effectiveness is the primary goal