# OBD-II Bluetooth for Home Assistant

An independent Home Assistant integration for Bluetooth Classic (SPP/RFCOMM) ELM327-compatible OBD-II adapters.

This project is being developed around reliable, low-volume vehicle telemetry. It is not intended to expose every available OBD parameter by default.

## Initial sensor set

| Entity | Source | Notes |
|---|---|---|
| OBD voltage | ELM327 `ATRV` | Adapter-reported vehicle supply voltage. |
| Engine RPM | Standard Mode 01 PID `0C` | Used as the primary ECU and engine-running reference. |
| Odometer | Ford Mode 22 DID `DD01`, request header `7E0` | Three-byte kilometre value, confirmed on a 2021 PX3 Ford Ranger. |
| Fuel rate | Standard Mode 01 PID `5E` | Two-byte value scaled at 0.05 L/h per bit. Requires ECU support. |

## Engine-aware polling

- Keep the Bluetooth SPP session open while the adapter remains powered, including when the vehicle engine is off.
- Poll RPM every two seconds while parked to detect engine startup.
- Require consecutive valid RPM readings above 400 RPM before declaring the engine running.
- Once running, poll RPM every second and enable the odometer and fuel-rate polling schedules.
- When stopped RPM readings are confirmed, suspend trip-statistic polling and return to low-frequency engine detection.
- A missing ECU response while parked is not by itself treated as a Bluetooth disconnection.

The integration exposes separate diagnostic binary sensors for **Adapter connected** and **Engine running** so Bluetooth state and vehicle state can be distinguished.

## Communication recovery

- Bluetooth Classic connection through BlueZ D-Bus and the SPP profile.
- Sequential ELM commands; no concurrent requests on the serial session.
- A BlueZ remote-disconnect notification or a transport/ELM timeout invalidates the current session.
- On link failure, the integration closes the RFCOMM descriptor, asks BlueZ to disconnect the SPP profile, and reconnects using exponential backoff.
- After reconnecting, it resumes RPM detection first and only restarts trip-statistic polling after the engine is confirmed running.
- The last odometer reading is restored after a Home Assistant restart.

## Requirements

- Home Assistant OS or Supervised on Linux with BlueZ.
- A Bluetooth Classic OBD adapter supporting Serial Port Profile (SPP). BLE-only and Wi-Fi adapters are not supported.
- The adapter must be within Bluetooth range of the Home Assistant host.

## Installation

Install through HACS or copy `custom_components/obd2_bluetooth/` into `/config/custom_components/obd2_bluetooth/`, then restart Home Assistant.

## Setup

1. Turn the vehicle ignition on so the OBD adapter is awake.
2. Add **OBD-II Bluetooth (ELM327)** from Settings → Devices & services.
3. Scan for the adapter, select it, and complete pairing.

## Troubleshooting

Enable debug logging in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.obd2_bluetooth: debug
```

The initial sensor set is intentionally small while Bluetooth and ELM communication stability are validated during real-world driving. Additional sensors should be added only after the basic connection is reliable.

## Project status

This is an actively developed, early-stage integration. Vehicle-specific PID support and adapter compatibility vary. The fuel-rate sensor will only provide a value if the vehicle ECU supports standard Mode 01 PID 5E. The 30-second engine-start recording target is a design goal and needs to be validated with real vehicle startup logs.

## License

MIT
