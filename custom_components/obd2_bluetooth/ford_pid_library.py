"""Curated Ford Ranger PID library.

Definitions marked as Torque App references are transcribed from the user's
supplied Torque PID reference screenshots. Vehicle-specific responses should
still be checked against the live ECU.
"""

FORD_RANGER_PIDS = {
    "odometer": {
        "name": "Odometer",
        "mode": "22", "pid": "DD01", "header": "7E0",
        "response_bytes": 3,
        "formula": "A*65536+B*256+C",
        "unit": "km", "interval": 30,
        "compatibility": "Ford-specific engine ECU odometer DID; reported for 2020–2025 Ranger applications.",
        "confidence": "Confirmed by a successful custom-PID test and live Home Assistant reading on the user's 2021 PX3 Ranger.",
    },
    "transmission_temp": {
        "name": "Transmission Temperature",
        "mode": "22", "pid": "1E1C", "header": "",
        "response_bytes": 2,
        "formula": "((A*256)+B)*1/16",
        "unit": "°C", "interval": 5,
        "compatibility": "Functional Mode 22 request; previously confirmed working on the user's vehicle.",
        "confidence": "Live response previously observed on the user's PX3 Ranger.",
    },
    "transmission_gear": {
        "name": "Transmission Gear Position",
        "mode": "22", "pid": "1E12", "header": "7E1",
        "response_bytes": 1, "formula": "A",
        "unit": "", "interval": 2,
        "compatibility": "Torque App PID reference supplied by the user; ECU header 7E1.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "battery_soc": {
        "name": "Battery State of Charge - Estimated",
        "mode": "22", "pid": "4028", "header": "726",
        "response_bytes": 1, "formula": "A",
        "unit": "%", "interval": 10,
        "compatibility": "Torque App PID reference supplied by the user; ECU header 726.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "alternator_current": {
        "name": "Alternator Current Output",
        "mode": "22", "pid": "0551", "header": "7E0",
        "response_bytes": 2, "formula": "((A*256)+B)/64",
        "unit": "A", "interval": 5,
        "compatibility": "Torque App PID reference supplied by the user; ECU header 7E0.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "battery_current": {
        "name": "Battery Current In / Out",
        "mode": "22", "pid": "402B", "header": "726",
        "response_bytes": 1, "formula": "A-127",
        "unit": "A", "interval": 5,
        "compatibility": "Torque App PID reference supplied by the user; ECU header 726.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "dpf_soot": {
        "name": "DPF Soot Blockage - Open Loop",
        "mode": "22", "pid": "057B", "header": "7E0",
        "response_bytes": 2, "formula": "A*256+B",
        "unit": "%", "interval": 10,
        "compatibility": "Torque App PID reference supplied by the user; ECU header 7E0.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "egt_11": {
        "name": "EGT 11 - Post Turbo",
        "mode": "22", "pid": "03F4", "header": "7E0",
        "response_bytes": 1, "formula": "A*5",
        "unit": "°C", "interval": 5,
        "compatibility": "Torque App PID reference supplied by the user; DPF models, 2.0L and 3.2L; ECU header 7E0.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "egt_12": {
        "name": "EGT 12 - Pre DPF",
        "mode": "22", "pid": "03F5", "header": "7E0",
        "response_bytes": 1, "formula": "A*5",
        "unit": "°C", "interval": 5,
        "compatibility": "Torque App PID reference supplied by the user; DPF models, 2.0L and 3.2L; ECU header 7E0.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "egt_13": {
        "name": "EGT 13 - Post DPF",
        "mode": "22", "pid": "03F6", "header": "7E0",
        "response_bytes": 1, "formula": "A*5",
        "unit": "°C", "interval": 5,
        "compatibility": "Torque App PID reference supplied by the user; DPF models, 2.0L and 3.2L; ECU header 7E0.",
        "confidence": "Source definition transcribed; live integration response not yet verified.",
    },
    "turbo_boost": {
        "name": "Turbo Boost Pressure",
        "mode": "22", "pid": "09DB", "header": "7E0",
        "response_bytes": 1, "formula": "A",
        "unit": "kPa", "interval": 2,
        "compatibility": "Previously experimental PID; no supporting definition in the supplied Torque screenshots.",
        "confidence": "Unverified candidate; not part of the supplied confirmed PID reference.",
    },
}
