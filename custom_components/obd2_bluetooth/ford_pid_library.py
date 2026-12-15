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
        "formula": "((A*256+B)*3/61440-24576)/100",
        "unit": "°C", "interval": 5,
        "compatibility": "Functional Mode 22 request follows the Va&Cob ESP32 Ford gauge implementation; confirm response on this vehicle.",
        "confidence": "Request method demonstrated in a Ford-focused ELM327 project; exact PX3 response and scaling still require live validation.",
    },
    "transmission_gear": {
        "name": "Transmission Gear",
        "mode": "22", "pid": "5A7A", "header": "7E0",
        "response_bytes": 1, "formula": "A",
        "unit": "", "interval": 2,
        "compatibility": "Reported on PX2/PX3 Rangers; module response may vary.",
        "confidence": "Community-reported; experimental until verified on this vehicle.",
    },
    "exhaust_gas_temp": {
        "name": "Exhaust Gas Temperature",
        "mode": "22", "pid": "229F", "header": "7E0",
        "response_bytes": 1, "formula": "A*5",
        "unit": "°C", "interval": 5,
        "compatibility": "Reported on a 2019 PX3; exact sensor mapping may vary.",
        "confidence": "Community-reported; experimental until verified on this vehicle.",
    },
    "turbo_boost": {
        "name": "Turbo Boost Pressure",
        "mode": "22", "pid": "09DB", "header": "7E0",
        "response_bytes": 1, "formula": "A",
        "unit": "kPa", "interval": 2,
        "compatibility": "Reported in Ranger parameter lists; PX3 3.2 compatibility unconfirmed.",
        "confidence": "Experimental; verify raw response and scaling.",
    },
}
