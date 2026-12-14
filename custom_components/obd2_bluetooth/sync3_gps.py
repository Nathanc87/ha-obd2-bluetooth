"""Decoder for the Ford SYNC 3 APIM compound GPS response.

The byte layout is based on community-reported Mode 22 DID 8012 captures.
It is intentionally isolated so offsets/scales can be corrected easily after
a live capture from the target vehicle.
"""
from __future__ import annotations


def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 2], "big", signed=False)


def _i32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 4], "big", signed=True)


def decode_sync3_gps(data: bytes) -> dict[str, float | int | str]:
    """Decode the reported 15-byte APIM GPS payload into six sensor values."""
    if len(data) < 15:
        raise ValueError(f"SYNC 3 GPS response is {len(data)} bytes; expected at least 15")

    # Reported Torque App mapping:
    # AB altitude (m); CDEF latitude; GHIJ longitude; K fix;
    # LM speed; NO heading. Coordinates are signed arc-minutes / 60.
    altitude = _u16(data, 0)
    latitude = _i32(data, 2) / 60.0
    longitude = _i32(data, 6) / 60.0
    fix_code = data[10]
    speed = _u16(data, 11)
    heading = _u16(data, 13)

    if not -90 <= latitude <= 90:
        raise ValueError(f"SYNC 3 latitude out of range: {latitude}")
    if not -180 <= longitude <= 180:
        raise ValueError(f"SYNC 3 longitude out of range: {longitude}")
    if heading > 360:
        raise ValueError(f"SYNC 3 heading out of range: {heading}")

    return {
        "sync3_gps_altitude": altitude,
        "sync3_gps_latitude": round(latitude, 6),
        "sync3_gps_longitude": round(longitude, 6),
        "sync3_gps_fix": "Fix" if fix_code else "No fix",
        "sync3_gps_speed": speed,
        "sync3_gps_heading": heading,
    }
