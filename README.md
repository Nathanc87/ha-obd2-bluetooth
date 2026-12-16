# OBD-II Bluetooth (ELM327) for Home Assistant

[![hacs][hacs-badge]][hacs-url] [![Buy me a coffee][bmc-badge]][bmc-url]

Read live engine data from a **Bluetooth Classic ELM327-compatible OBD-II adapter** (OBDLink MX, Vgate, Veepeak and others) directly through Home Assistant's own Bluetooth radio. You don't need an extra bridge, add-on, MQTT or phone app.

Home Assistant's Bluetooth system (BlueZ) opens the adapter's serial (SPP/RFCOMM) link and hands it to the integration, so it works on Home Assistant OS, including on a Raspberry Pi.

> **Development status: work in progress.** Standard OBD-II Mode 01 data and the experimental SYNC 3 GPS path have been exercised, but manufacturer-specific enhanced PID support (including the Ford Ranger PID library and custom Mode 22 requests) is still under development and is **not currently confirmed to work reliably end-to-end**. Treat those enhanced sensors as experimental/unavailable until validated against a live vehicle capture. The integration is not yet considered feature-complete.

> Unofficial. Not affiliated with or endorsed by OBD Solutions, LLC, ELM Electronics or any adapter maker. OBDLink is a trademark of OBD Solutions, LLC.

## Fork and upstream project

This repository is a fork of [shelhart/ha-obd2-bluetooth](https://github.com/shelhart/ha-obd2-bluetooth), the original OBD-II Bluetooth integration for Home Assistant. The upstream project provides the foundation for this work; this fork extends it with additional functionality and vehicle-specific support.

Please refer to the upstream repository for the original project history and contributions. Changes and additions in this fork are documented below.

## How this differs

Most other ways to get OBD-II data into Home Assistant need something in between:

| Approach | What it needs |
|---|---|
| BLE integrations | A Bluetooth LE adapter, often plus an ESPHome Bluetooth proxy |
| Phone app bridges (Torque and similar) | A phone left in the vehicle running the app |
| Hardware bridges (WiCAN, ESP32 firmware) | A dedicated Wi-Fi/MQTT dongle or board |

This integration talks to **Bluetooth Classic** adapters (the OBDLink MX and LX, and most low-cost ELM327 adapters) directly from the Home Assistant host's own Bluetooth. No proxy, phone, MQTT broker or extra hardware.

## What you get

| Entity | Notes |
|---|---|
| Starter battery voltage | The adapter's own reading (`ATRV`). Works whenever the adapter is awake, even if the engine computer isn't answering. |
| Engine running | On when RPM > 0. Goes **unavailable** (not off) when the adapter can't be reached, so a dropped link never reads as "engine off". |
| Check engine light, stored trouble codes | From mode 01 PID 01. |
| Engine RPM, vehicle speed, engine load, throttle | |
| Coolant, oil, intake air and ambient temperature | |
| Fuel level, fuel rate | |
| Intake manifold and barometric pressure, mass air flow | |
| ECU voltage, run time since start | |
| Adapter connected | Diagnostic. |

The integration asks the vehicle which standard readings it supports and only polls those. On vehicles with several control modules (engine and transmission), it merges every module's answer. Readings your vehicle doesn't report stay unavailable; disable them if you like.

You can also create **custom PID sensors** from the integration's Configure menu. Define the OBD mode, PID, optional ECU CAN header, response byte count (up to 32 bytes, including ISO-TP multi-frame replies), formula, unit and update interval. The integration tests the request and displays the raw response and calculated value before you save. Custom sensors can be edited, removed or disabled without editing YAML or Python.

Custom requests support read-only OBD modes 01, 06, 09 and 22. Mode 22 is useful for manufacturer-specific data such as Ford enhanced PIDs. Responses can include ISO-TP multi-frame data (up to 32 bytes). Formula variables A-H refer to response bytes; arithmetic and the abs, round, min and max functions are supported. Examples: `A-40` for a temperature offset, `A*256+B` for a 16-bit value, or `A*10/16` for scaling. The integration validates formulas using a restricted evaluator rather than executing arbitrary Python.

### Ford SYNC 3 GPS (experimental)

For vehicles with a compatible Ford SYNC 3 APIM, enable **SYNC 3 GPS** in the integration's Configure menu. The integration polls Mode 22 DID `8012` using APIM request header `7D0` and exposes GPS latitude, longitude, altitude, speed, heading and fix status. All six values are decoded from one compound response. Polling is disabled by default and should only be enabled on vehicles fitted with compatible SYNC 3 hardware.

This feature is experimental: the DID and field layout are based on community-reported Torque App definitions and have not yet been verified against every APIM firmware or vehicle. Coordinate ranges are validated and invalid packets are discarded. A live capture from the target vehicle is still needed to confirm scaling, signs and field offsets.

### Ford Ranger PID library (work in progress)

The Configure menu also includes a **Ford Ranger PID library**. The enhanced Mode 22 request/response path is still being debugged; these entries are not currently confirmed to work reliably from Home Assistant, even where the PID definitions have been verified in another scan tool. The transmission-temperature entry now uses functional addressing (no fixed CAN header), following the request method in [Va&Cob ESP32 Bluetooth OBD2 Gauge](https://github.com/VaAndCob/ESP32-Bluetooth-OBD2-Gauge), which sends `221E1C` directly through an ELM327 adapter. The adapter is also initialised with `ATAT2` adaptive timing, matching that project. Physical addressing remains available for entries that specify an ECU header, including the SYNC 3 APIM GPS request. It provides ready-made custom PID definitions that can be added without manually entering the mode, PID, CAN header, response length, formula and polling interval.

The initial catalogue includes the Ford-specific odometer request (Mode 22 DID `DD01`, header `7E0`, three response bytes, decoded as kilometres). This definition has been confirmed by a successful custom-PID test and a live Home Assistant reading on a 2021 PX3 Ranger. Standard engine oil temperature is already available separately through Mode 01 PID `5C` when the ECU reports support.

| Sensor | Notes |
|---|---|
| Odometer | Ford Mode 22 DID `DD01`, engine ECU header `7E0`, three-byte kilometre value; confirmed on a 2021 PX3 Ranger. |
| Transmission temperature | Community-documented for five-cylinder PX Ranger applications; confirm the responding module and scaling. |
| Transmission gear | Community-reported enhanced PID; experimental. |
| Exhaust gas temperature | Community-reported enhanced PID; experimental. |
| Turbo boost pressure | Experimental candidate; compatibility and scaling are unconfirmed. |

The Ford library polls its definitions directly and exposes dedicated Ford sensor entities; it does not copy them into or replace manually configured custom PIDs. The odometer entry uses the Ford-specific `22DD01` request and is confirmed on a 2021 PX3 Ranger. Transmission temperature uses functional addressing (no fixed CAN header). Other enhanced definitions should still be checked against live responses and a known-good diagnostic tool before being relied upon.

## Requirements

- Home Assistant OS or Supervised on Linux with BlueZ, and a working local Bluetooth adapter. The built-in Raspberry Pi Bluetooth works.
- A **Bluetooth Classic** (SPP) ELM327-compatible adapter. BLE-only and Wi-Fi adapters are not supported.
- The host's Bluetooth stack must support RFCOMM. The setup flow checks this and tells you if it doesn't.
- The adapter must be within Bluetooth range of the Home Assistant host itself. This integration was built for Home Assistant running in the vehicle (an RV or camper van, for example), where the host is always a few feet from the OBD-II port. It can also work with a vehicle parked close to your house, but range depends on walls, the vehicle's body and your Bluetooth hardware.

### ESPHome Bluetooth proxies are not supported

ESPHome Bluetooth proxies only relay Bluetooth LE. The adapters this integration supports (OBDLink MX and similar) use Bluetooth Classic serial (SPP/RFCOMM), which a proxy can't carry. That holds whether or not the adapter is paired. The integration always talks to the adapter through the Home Assistant host's own Bluetooth.

If your vehicle parks out of range, you can put a USB Bluetooth adapter on an extension cable closer to it, or use a Wi-Fi OBD-II bridge with a different integration.

## Install

### HACS

1. In HACS, search for **OBD-II Bluetooth (ELM327)**.
2. Install it and restart Home Assistant.

### Manual

Copy `custom_components/obd2_bluetooth/` to `/config/custom_components/obd2_bluetooth/` and restart Home Assistant.

## Set up

1. Turn the vehicle's ignition **on** so the adapter wakes up.
2. If your adapter has a pairing button, press it.
3. Go to **Settings → Devices & services → Add integration → OBD-II Bluetooth (ELM327)** and submit. Home Assistant scans for about 12 seconds.
4. Pick your adapter and submit. Home Assistant pairs with it, opens the serial link and checks that it answers.

You only pair once. After that, Home Assistant reconnects whenever the adapter wakes up.

## Behavior

- **Sensor intervals**: each standard sensor has its own configurable interval (1–300 s), and every custom PID has its own interval. Suggested defaults are faster for RPM and speed and slower for fuel level and ambient temperature. Requests are still sent one at a time over the ELM327 connection, so actual updates can be slower when many sensors are due.
- **Adapter asleep**: reconnect attempts back off from 15 s up to 5 min. Each failed attempt ties up the radio for about 5 s, which would otherwise disrupt Bluetooth LE scanning for your other devices.
- **One connection at a time**: while Home Assistant holds the link, phone apps can't connect to the adapter. Disable the integration entry to free it.

## Security

- **Read-only.** Standard polling and custom PID requests are restricted to read-only OBD modes. The integration does not provide ECU write, clear-code, reset or coding commands.
- **Nothing secret is stored.** The config entry holds the adapter's Bluetooth address and model only. No passwords, tokens or cloud accounts.
- **Cheap ELM327 clones are open to anyone nearby.** Many stay discoverable and use a fixed PIN such as `1234` or `0000`, so anyone in Bluetooth range can connect while the ignition is on. Unplug the adapter when the vehicle is parked somewhere public, or use one that only pairs after a button press (the OBDLink MX and MX+ do this).

## Troubleshooting

| Setup error | Meaning |
|---|---|
| Can't open serial (RFCOMM) links | The host's kernel or BlueZ lacks RFCOMM. A direct connection isn't possible on that install. |
| Pairing failed | The adapter's pairing window closed. Put it back in pairing mode and try again. |
| Paired, link didn't open | The adapter is asleep. Turn the ignition on and retry. |

For more detail, add this to `configuration.yaml`, restart, and check the log:

```yaml
logger:
  logs:
    custom_components.obd2_bluetooth: debug
```

## Support

If this is useful to you, you can [buy me a coffee][bmc-url]. Bug reports and pull requests are welcome.

## License

MIT

[hacs-badge]: https://img.shields.io/badge/HACS-Custom-41BDF5.svg
[hacs-url]: https://hacs.xyz
[bmc-badge]: https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?logo=buymeacoffee&logoColor=black
[bmc-url]: https://www.buymeacoffee.com/shelhart
