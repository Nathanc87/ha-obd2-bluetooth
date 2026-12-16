# OBD-II Bluetooth (ELM327)

A minimal Home Assistant integration for Bluetooth Classic (SPP/RFCOMM) ELM327-compatible OBD adapters.

## Initial sensor set

This first rewrite deliberately polls only three values:

| Entity | Source | Notes |
|---|---|---|
| OBD voltage | ELM327 `ATRV` | Adapter-reported vehicle supply voltage. |
| Odometer | Ford Mode 22 DID `DD01`, request header `7E0` | Three-byte kilometre value, confirmed on a 2021 PX3 Ford Ranger. |
| Fuel rate | Standard Mode 01 PID `5E` | Two-byte value scaled at 0.05 L/h per bit. Requires ECU support. |

No automatic PID capability scan, custom PID manager, GPS polling, or broad sensor catalogue is used by this version.

## Communication design

- Bluetooth Classic connection is managed through BlueZ D-Bus and the SPP profile.
- One ELM command is executed at a time.
- The three requests are polled sequentially at independent intervals.
- Any ELM/transport timeout invalidates the current session. The integration closes the RFCOMM descriptor, asks BlueZ to disconnect the profile, and reconnects with exponential backoff.
- The last odometer reading is restored after a Home Assistant restart.
- The Adapter connected diagnostic entity indicates whether the most recent poll completed over a live session.

## Requirements

- Home Assistant OS or Supervised on Linux with BlueZ.
- A Bluetooth Classic OBD adapter supporting Serial Port Profile (SPP). BLE-only and Wi-Fi adapters are not supported.
- The adapter must be within Bluetooth range of the Home Assistant host.

## Install

Install through HACS or copy `custom_components/obd2_bluetooth/` into `/config/custom_components/obd2_bluetooth/`, then restart Home Assistant.

## Setup

1. Turn the vehicle ignition on so the OBD adapter is awake.
2. Add **OBD-II Bluetooth (ELM327)** from Settings → Devices & services.
3. Scan for the adapter, select it, and complete pairing/connection.

## Troubleshooting

Enable debug logging in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.obd2_bluetooth: debug
```

The integration is intentionally kept small while the Bluetooth and ELM communication path is validated. Additional sensors should only be added after the basic connection remains stable during real driving.

## License

MIT
