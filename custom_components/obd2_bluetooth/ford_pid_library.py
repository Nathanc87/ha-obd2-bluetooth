"""Curated Ford Ranger PID library.

Entries are community-documented candidates, not guaranteed for every ECU.
Users must test each request on their vehicle before relying on its value.
"""

FORD_RANGER_PIDS = {
    "odometer": {
        "name": "Odometer",
        "mode": "01", "pid": "A6", "header": "",
        "response_bytes": 4,
        "formula": "(A*16777216+B*65536+C*256+D)/10",
        "unit": "km", "interval": 30,
        "compatibility": "Standard OBD-II PID; ECU support varies.",
        "confidence": "Standard PID; vehicle response must be verified.",
    },
    "transmission_temp": {
        "name": "Transmission Temperature",
        "mode": "22", "pid": "1E1C", "header": "",
        "response_bytes": 2,
        "formula": "((A*256)+B)*1/16",
        "unit": "°C", "interval": 5,
        "compatibility": "Functional Mode 22 request follows the Va&Cob ESP32 Ford gauge implementation; confirm response on this vehicle.",
        "confidence": "Request method demonstrated in a Ford-focused ELM327 project; exact PX3 response and scaling still require live validation.",
    },
    "transmission_gear": {
        "name": "Transmission Gear",
        "mode": "22", "pid": "5A7A", "header": "",
        "response_bytes": 1, "formula": "A",
        "unit": "", "interval": 2,
        "compatibility": "Functional Mode 22 request; response must be verified on this vehicle.",
        "confidence": "Experimental; previous physical request to ECU 7E0 returned request-out-of-range. Functional addressing is being tested.",
    },
    "exhaust_gas_temp": {
        "name": "Exhaust Gas Temperature",
        "mode": "22", "pid": "229F", "header": "",
        "response_bytes": 1, "formula": "A*5",
        "unit": "°C", "interval": 5,
        "compatibility": "Functional Mode 22 request; response must be verified on this vehicle.",
        "confidence": "Experimental; previous physical request to ECU 7E0 returned request-out-of-range. Functional addressing is being tested.",
    },
    "turbo_boost": {
        "name": "Turbo Boost Pressure",
        "mode": "22", "pid": "09DB", "header": "",
        "response_bytes": 1, "formula": "A",
        "unit": "kPa", "interval": 2,
        "compatibility": "Functional Mode 22 request; response must be verified on this vehicle.",
        "confidence": "Experimental; previous physical request to ECU 7E0 returned request-out-of-range. Functional addressing is being tested.",
    },
}
