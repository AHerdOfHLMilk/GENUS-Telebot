from app.services.geo import haversine_distance_meters


def test_same_point_is_zero_distance():
    assert haversine_distance_meters(1.30684, 103.77268, 1.30684, 103.77268) == 0.0


def test_known_distance_ucc_to_central_library():
    distance_m = haversine_distance_meters(1.30684, 103.77268, 1.29639, 103.77236)
    assert 1130 < distance_m < 1190


def test_small_offset_within_checkin_radius():
    # ~50 m north of UCC
    distance_m = haversine_distance_meters(1.30684, 103.77268, 1.30729, 103.77268)
    assert 40 < distance_m < 60
