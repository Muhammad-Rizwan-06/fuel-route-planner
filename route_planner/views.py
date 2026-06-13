from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .utils.ors_client import get_route
from .utils.fuel_optimizer import find_optimal_stops


# Build a Google Maps directions URL with fuel stops as waypoints
def build_maps_url(start, finish, stops):
    base = "https://www.google.com/maps/dir/"
    locations = [start] + [f"{s['city']}, {s['state']}" for s in stops] + [finish]
    return base + "/".join(loc.replace(" ", "+") for loc in locations)


class RoutePlannerView(APIView):

    def post(self, request):
        start = request.data.get("start", "").strip()
        finish = request.data.get("finish", "").strip()

        if not start or not finish:
            return Response(
                {"error": "Both 'start' and 'finish' fields are required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            route_data = get_route(start, finish)
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response(
                {"error": f"Routing API error: {str(e)}"},
                status=status.HTTP_502_BAD_GATEWAY
            )

        fuel_data = find_optimal_stops(
            waypoints=route_data["waypoints"],
            total_distance_miles=route_data["total_distance_miles"],
            full_geometry=route_data["full_geometry"],   # ← add this
        )
       

        return Response({
            "route": {
                "start": start,
                "finish": finish,
                "total_distance_miles": route_data["total_distance_miles"],
                "total_stops_needed": len(fuel_data["stops"]),
                "start_coords": route_data["start_coords"],
                "finish_coords": route_data["finish_coords"],
                "map_url": build_maps_url(start, finish, fuel_data["stops"]), 
            },
            "fuel_stops": fuel_data["stops"],
            "summary": {
                "total_stops_needed": len(fuel_data["stops"]),
                "total_gallons_needed": fuel_data.get("total_gallons"),
                "total_fuel_cost_usd": fuel_data["total_fuel_cost"],
                "vehicle_mpg": 10,
                "tank_range_miles": 500,
            }
        })