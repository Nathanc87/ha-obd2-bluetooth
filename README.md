# Ranger OBD-II Bluetooth for Home Assistant

A Home Assistant integration for Bluetooth Classic (SPP/RFCOMM) ELM327-compatible OBD-II adapters, developed for reliable vehicle telemetry with a focus on Ford Ranger support.

The integration provides a selectable sensor library. Choose which standard OBD-II, Ford-enhanced and SYNC 3 GPS readings to create and poll from the integration's Configure options.

## Selectable sensors

Open **Settings → Devices & services → Ranger OBD-II → Configure** to select sensors and configure their polling intervals. The Configure menu separates sensor selection from polling settings. Engine RPM and adapter voltage remain enabled because they support engine-state detection and connection monitoring. Other sensors are created and polled only when selected. Requests are sequential and limited to two additional readings per coordinator cycle to avoid flooding the adapter or vehicle bus. Polling intervals are configurable in seconds (1–300) for each reading. RPM and adapter voltage have separate engine-off and engine-running intervals; SYNC 3 GPS uses one shared interval because a single request supplies all six GPS values.

The library includes standard Mode 01 readings (fuel level, fuel rate, speed, coolant and oil temperatures, intake temperature, engine load, throttle, airflow, pressure, ECU voltage and engine runtime), Ford-enhanced readings (transmission temperature and gear, battery/alternator data, DPF soot and EGTs), and the compound SYNC 3 APIM GPS reading.

The SYNC 3 GPS values use Mode 22 DID `8012` through APIM header `7D0`. One response supplies latitude, longitude, altitude, speed, heading and fix status. The GPS fields are decoded together from a single request.

## Core readings

| Entity | Source | Notes |
|---|---|---|
| OBD voltage | ELM327 `ATRV` | Adapter-reported vehicle supply voltage. |
| Engine RPM | Standard Mode 01 PID `0C` | Primary ECU response and engine-running reference. |
| Odometer | Ford Mode 22 DID `DD01`, request header `7E0` | Three-byte kilometre value, confirmed on a 2021 PX3 Ford Ranger. |
| Fuel rate | Standard Mode 01 PID `5E` | Two-byte value scaled at 0.05 L/h per bit. Requires ECU support. |

## Engine-aware polling

- Keep the Bluetooth SPP session open while the adapter remains powered, including when the engine is off.
- RPM and adapter-voltage polling use configurable engine-off and engine-running intervals.
- Require consecutive valid RPM readings above 400 RPM before declaring the engine running.
- Once running, selected sensor polling begins using each sensor’s configured interval.
- When stopped RPM readings are confirmed, suspend trip-statistic polling and return to low-frequency engine detection.
- A missing ECU response while parked is not by itself treated as a Bluetooth disconnection.

Separate binary sensors report **Adapter connected** and **Engine running**, allowing Bluetooth state and vehicle state to be distinguished.

## Communication recovery

- Bluetooth Classic connection through BlueZ D-Bus and the SPP profile.
- Sequential ELM commands; no concurrent requests on the serial session.
- Remote-disconnect notifications and transport failures invalidate the current session.
- On link failure, the integration closes the RFCOMM descriptor, asks BlueZ to disconnect the SPP profile, and retries the connection every five seconds.
- After reconnecting, it resumes RPM detection first and restarts trip-statistic polling only after the engine is confirmed running.
- The last odometer reading is restored after a Home Assistant restart.

## Requirements

- Home Assistant OS or Supervised on Linux with BlueZ.
- A Bluetooth Classic OBD adapter supporting Serial Port Profile (SPP). BLE-only and Wi-Fi adapters are not supported.
- The adapter must be within Bluetooth range of the Home Assistant host.

## Installation

Install through HACS or copy `custom_components/obd2_bluetooth/` into `/config/custom_components/obd2_bluetooth/`, then restart Home Assistant.

## Setup

1. Turn the vehicle ignition on so the OBD adapter is awake.
2. Add **Ranger OBD-II Bluetooth (ELM327)** from Settings → Devices & services.
3. Scan for the adapter, select it, and complete pairing.

## Troubleshooting

Enable debug logging in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.obd2_bluetooth: debug
```

## Ford Ranger PID support

The integration includes a curated Ford Ranger PID library. Each entry records its request mode, PID/DID, ECU header, decoding formula, unit, polling interval, and confidence level. The odometer, SYNC 3 GPS and transmission-temperature requests have previously been observed working on the user's 2021 PX3 Ranger. Other Ford-specific definitions are reference-derived or experimental and must be validated against live ECU responses before being relied upon. Unsupported PIDs remain selectable for testing but will simply have no value when the vehicle does not respond.

## Project status

This is an actively developed integration. Vehicle-specific PID support and adapter compatibility vary. The fuel-rate sensor only provides a value when the vehicle ECU supports standard Mode 01 PID 5E. The 30-second engine-start recording target remains a design goal pending validation with real vehicle startup logs.

## License

MIT
