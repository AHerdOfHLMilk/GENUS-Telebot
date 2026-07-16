import math

EARTH_RADIUS_M = 6371000.0


def haversine_distance_meters(lat_a: float, lng_a: float, lat_b: float, lng_b: float) -> float:
    lat_a_rad = math.radians(lat_a)
    lat_b_rad = math.radians(lat_b)
    delta_lat_rad = math.radians(lat_b - lat_a)
    delta_lng_rad = math.radians(lng_b - lng_a)
    half_chord = (
        math.sin(delta_lat_rad / 2) ** 2
        + math.cos(lat_a_rad) * math.cos(lat_b_rad) * math.sin(delta_lng_rad / 2) ** 2
    )
    angular_distance = 2 * math.atan2(math.sqrt(half_chord), math.sqrt(1 - half_chord))
    return EARTH_RADIUS_M * angular_distance
