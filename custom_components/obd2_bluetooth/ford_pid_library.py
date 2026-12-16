"""Curated Ford Ranger PID library.

Confidence describes the provenance of each definition, not guaranteed support
on every Ranger. Validate live responses before relying on a value.
"""

FORD_RANGER_PIDS = {
    "ford_odometer": {
        "name": "Odometer", "mode": "22", "pid": "DD01", "header": "7E0",
        "response_bytes": 3, "formula": "A*65536+B*256+C", "unit": "km",
        "interval": 30, "confidence": "Confirmed live on the user's 2021 PX3 Ranger.",
    },
    "transmission_temp": {
        "name": "Transmission temperature", "mode": "22", "pid": "1E1C", "header": "",
        "response_bytes": 2, "formula": "((A*256)+B)/16", "unit": "°C",
        "interval": 5, "confidence": "Previously observed working on the user's PX3 Ranger.",
    },
    "transmission_gear": {
        "name": "Transmission gear", "mode": "22", "pid": "1E12", "header": "7E1",
        "response_bytes": 1, "formula": "A", "unit": "",
        "interval": 2, "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "battery_soc": {
        "name": "Battery state of charge (estimated)", "mode": "22", "pid": "4028", "header": "726",
        "response_bytes": 1, "formula": "A", "unit": "%", "interval": 10,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "alternator_current": {
        "name": "Alternator current", "mode": "22", "pid": "0551", "header": "7E0",
        "response_bytes": 2, "formula": "((A*256)+B)/64", "unit": "A", "interval": 5,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "battery_current": {
        "name": "Battery current", "mode": "22", "pid": "402B", "header": "726",
        "response_bytes": 1, "formula": "A-127", "unit": "A", "interval": 5,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "dpf_soot": {
        "name": "DPF soot blockage", "mode": "22", "pid": "057B", "header": "7E0",
        "response_bytes": 2, "formula": "A*256+B", "unit": "%", "interval": 10,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "egt_11": {
        "name": "EGT 11 — post turbo", "mode": "22", "pid": "03F4", "header": "7E0",
        "response_bytes": 1, "formula": "A*5", "unit": "°C", "interval": 5,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "egt_12": {
        "name": "EGT 12 — pre DPF", "mode": "22", "pid": "03F5", "header": "7E0",
        "response_bytes": 1, "formula": "A*5", "unit": "°C", "interval": 5,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "egt_13": {
        "name": "EGT 13 — post DPF", "mode": "22", "pid": "03F6", "header": "7E0",
        "response_bytes": 1, "formula": "A*5", "unit": "°C", "interval": 5,
        "confidence": "Transcribed from user-supplied Torque PID reference; not live-verified.",
    },
    "turbo_boost": {
        "name": "Turbo boost pressure", "mode": "22", "pid": "09DB", "header": "7E0",
        "response_bytes": 1, "formula": "A", "unit": "kPa", "interval": 2,
        "confidence": "Experimental candidate; not from the supplied Torque reference.",
    },
}
