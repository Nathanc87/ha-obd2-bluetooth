"""Sequential, engine-aware polling for standard OBD and Ford enhanced PIDs."""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .bluez import BluezClient, BluezError
from .const import DOMAIN, SENSOR_DEFAULT_INTERVALS, DETECT_RETRY
from .custom_pid import evaluate_formula
from .elm import ElmError, ElmLink, ElmTimeout
from .ford_pid_library import FORD_RANGER_PIDS
from .pids import PIDS, decode
from .sync3_gps import decode_sync3_gps

_LOGGER = logging.getLogger(__name__)
POLL_INTERVAL = 1
PID_TIME_BUDGET = 0.8  # Seconds per coordinator update, excluding engine probes.
RECONNECT_INTERVAL = 5
ENGINE_OFF_RPM_INTERVAL = 2
ENGINE_ON_RPM_INTERVAL = 1
ENGINE_RUNNING_RPM = 400
ENGINE_START_CONFIRMATIONS = 2
ENGINE_STOP_CONFIRMATIONS = 4
VOLTAGE_OFF_INTERVAL = 30
VOLTAGE_ON_INTERVAL = 10
VOLTAGE_PROBE_INTERVAL = 2
VOLTAGE_RUNNING_THRESHOLD = 13.5
VOLTAGE_STOPPED_THRESHOLD = 13.1
VOLTAGE_CONFIRMATIONS = 3
STANDARD_INTERVALS = {
    "coolant_temp": 5, "oil_temp": 5, "intake_temp": 10, "ambient_temp": 30,
    "fuel_level": 30, "engine_load": 2, "throttle": 2, "intake_pressure": 5,
    "baro_pressure": 30, "maf": 2, "speed": 1, "ecu_voltage": 10,
    "run_time": 10, "dtc_count": 30, "check_engine": 30,
}
STANDARD_PIDS = {
    "coolant_temp": 0x05, "intake_pressure": 0x0B, "speed": 0x0D,
    "intake_temp": 0x0F, "maf": 0x10, "engine_load": 0x04,
    "throttle": 0x11, "run_time": 0x1F, "fuel_level": 0x2F,
    "baro_pressure": 0x33, "ecu_voltage": 0x42, "ambient_temp": 0x46,
    "oil_temp": 0x5C, "fuel_rate": 0x5E, "dtc_count": 0x01,
    "check_engine": 0x01,
}
GPS_KEYS = {
    "sync3_gps_latitude", "sync3_gps_longitude", "sync3_gps_altitude",
    "sync3_gps_speed", "sync3_gps_heading", "sync3_gps_fix",
}


def _offline(values: dict[str, Any], running: bool, retry_in: int = 0,
             error: str | None = None, attempts: int = 0) -> dict[str, Any]:
    return {
        "connected": False,
        "engine_running": running,
        "retry_in": retry_in,
        "connection_error": error,
        "connect_attempts": attempts,
        "values": dict(values),
    }


class ObdCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Owns the Bluetooth session and schedules only enabled sensor requests."""

    def __init__(self, hass, entry: ConfigEntry, bluez: BluezClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=POLL_INTERVAL))
        self.address = entry.data[CONF_ADDRESS]
        self.identity = entry.data.get("identity", "ELM327 adapter")
        self.enabled_sensors = set(entry.options.get("enabled_sensors", [
            "adapter_voltage", "engine_rpm", "ford_odometer", "fuel_rate",
            *GPS_KEYS,
        ]))
        self.enabled_sensors.discard("turbo_boost")  # Retired experimental PID.
        self.enabled_sensors.update({"engine_rpm", "adapter_voltage"})
        self.poll_intervals = {
            **SENSOR_DEFAULT_INTERVALS,
            **entry.options.get("poll_intervals", {}),
        }
        self._bluez = bluez
        self._link: ElmLink | None = None
        self._next_attempt = 0.0
        self._connection_error: str | None = None
        self._connect_attempts = 0
        self._next_poll: dict[str, float] = {}
        self._pid_response_seconds: dict[str, float] = {}
        self._pid_last_success: dict[str, float] = {}
        self._engine_running = False
        self._running_samples = 0
        self._stopped_samples = 0
        self._voltage_high_samples = 0
        self._voltage_low_samples = 0
        self._rpm_status = "not_polled"
        self._supported_pids: set[int] | None = None
        self._next_detect = 0.0
        self._engine_detection_source = "unknown"
        self._bluez.profile.on_disconnect_request = lambda _device: self._close_fd()

    def _due(self, key: str, now: float) -> bool:
        return now >= self._next_poll.get(key, 0.0)

    def _schedule(self, key: str, interval: int) -> None:
        self._next_poll[key] = time.monotonic() + interval

    def _set_engine_state(self, running: bool) -> None:
        if self._engine_running != running:
            self._engine_running = running
            _LOGGER.info("Engine state changed: %s", "running" if running else "stopped")
            self._next_poll.clear()
        self._engine_detection_source = "rpm" if running else "rpm"

    def _process_voltage(self, voltage: float) -> None:
        """Fallback only when RPM has not established a valid engine state."""
        if voltage >= VOLTAGE_RUNNING_THRESHOLD:
            self._voltage_high_samples += 1
            self._voltage_low_samples = 0
            if not self._engine_running and self._voltage_high_samples >= VOLTAGE_CONFIRMATIONS:
                self._set_engine_state(True)
                self._engine_detection_source = "voltage_fallback"
        elif voltage <= VOLTAGE_STOPPED_THRESHOLD:
            self._voltage_low_samples += 1
            self._voltage_high_samples = 0
            if (self._engine_running and self._engine_detection_source == "voltage_fallback"
                    and self._voltage_low_samples >= VOLTAGE_CONFIRMATIONS):
                self._set_engine_state(False)
                self._engine_detection_source = "voltage_fallback"
        else:
            self._voltage_high_samples = 0
            self._voltage_low_samples = 0

    def _process_rpm(self, rpm: float | None) -> None:
        if rpm is None:
            self._running_samples = 0
            if self._engine_running and self._engine_detection_source == "rpm":
                self._stopped_samples += 1
                if self._stopped_samples >= ENGINE_STOP_CONFIRMATIONS:
                    self._set_engine_state(False)
            return
        self._stopped_samples = 0
        if rpm >= ENGINE_RUNNING_RPM:
            self._running_samples += 1
            if not self._engine_running and self._running_samples >= ENGINE_START_CONFIRMATIONS:
                self._set_engine_state(True)
                self._engine_detection_source = "rpm"
        else:
            self._running_samples = 0
            if self._engine_running:
                self._stopped_samples += 1
                if self._stopped_samples >= ENGINE_STOP_CONFIRMATIONS:
                    self._set_engine_state(False)
                    self._engine_detection_source = "rpm"

    async def _async_update_data(self) -> dict[str, Any]:
        values = dict((self.data or {}).get("values", {}))
        if self._link is None or self._link.closed:
            if time.monotonic() < self._next_attempt:
                retry_in = max(0, int(self._next_attempt - time.monotonic() + 0.999))
                _LOGGER.debug(
                    "OBD reconnect deferred for %s seconds (attempt %s); last error: %s",
                    retry_in, self._connect_attempts, self._connection_error or "none",
                )
                return _offline(values, self._engine_running, retry_in,
                                self._connection_error, self._connect_attempts)
            _LOGGER.debug("OBD reconnect timer expired; starting connection attempt")
            if not await self._connect():
                retry_in = max(0, int(self._next_attempt - time.monotonic() + 0.999))
                _LOGGER.debug(
                    "OBD reconnect attempt finished; next attempt in %s seconds",
                    retry_in,
                )
                return _offline(values, self._engine_running, retry_in,
                                self._connection_error, self._connect_attempts)
        link = self._link
        assert link is not None
        try:
            now = time.monotonic()
            # Reintroduce the original supported-PID discovery. A sleeping
            # ECU does not prevent adapter voltage or enhanced PID polling.
            if self._supported_pids is None and now >= self._next_detect:
                try:
                    supported = await link.supported_pids()
                except ElmTimeout:
                    supported = set()
                    _LOGGER.debug("Supported-PID discovery timed out")
                if supported:
                    self._supported_pids = supported
                    _LOGGER.info("Supported Mode 01 PIDs: %s",
                                 " ".join(f"{pid:02X}" for pid in sorted(supported)))
                else:
                    self._next_detect = time.monotonic() + DETECT_RETRY
                    _LOGGER.debug("No Mode 01 support response; retry in %ss", DETECT_RETRY)
            if self._due("engine_rpm", time.monotonic()):
                rpm = None
                try:
                    raw = (await link.query(0x0C, timeout=3)
                           if self._supported_pids is None or 0x0C in self._supported_pids
                           else None)
                    self._rpm_status = "ok" if raw and len(raw) >= 2 else "no_valid_response"
                    if raw and len(raw) >= 2:
                        rpm = (raw[0] * 256 + raw[1]) / 4
                        values["engine_rpm"] = rpm
                except ElmTimeout:
                    self._rpm_status = "timeout"
                    await link.command("AT", timeout=2)
                    _LOGGER.debug("No RPM response from ECU; ELM adapter remains responsive")
                if rpm is not None:
                    self._voltage_high_samples = 0
                    self._voltage_low_samples = 0
                self._process_rpm(rpm)
                rpm_interval = self.poll_intervals.get(
                    "engine_rpm_on" if self._engine_running else "engine_rpm_off",
                    ENGINE_ON_RPM_INTERVAL if self._engine_running else ENGINE_OFF_RPM_INTERVAL,
                )
                self._schedule("engine_rpm", rpm_interval)

            voltage_interval = self.poll_intervals.get(
                "adapter_voltage_on" if self._engine_running else "adapter_voltage_off",
                VOLTAGE_ON_INTERVAL if self._engine_running else VOLTAGE_OFF_INTERVAL,
            )
            if self._rpm_status != "ok":
                voltage_interval = min(voltage_interval, VOLTAGE_PROBE_INTERVAL)
            if self._due("adapter_voltage", time.monotonic()):
                voltage = await link.voltage()
                if voltage is not None:
                    values["adapter_voltage"] = voltage
                    if self._rpm_status != "ok":
                        self._process_voltage(voltage)
                self._schedule("adapter_voltage", voltage_interval)

            # While parked, retain the live SPP connection and use RPM only as
            # the ECU wake-up probe. Other PIDs start once the engine is running.
            if self._engine_running:
                due = [key for key in self.enabled_sensors
                       if key not in {"engine_rpm", "adapter_voltage"}
                       and key not in GPS_KEYS
                       and self._due(key, time.monotonic())]
                if self.enabled_sensors.intersection(GPS_KEYS) and self._due("sync3_gps", time.monotonic()):
                    due.append("sync3_gps")
                # Prioritise by how far past the requested interval each
                # sensor is, rather than by absolute deadline alone. This
                # keeps fast sensors responsive without starving slow ones.
                def requested_interval(key: str) -> float:
                    return max(1.0, float(self.poll_intervals.get(
                        key, STANDARD_INTERVALS.get(
                            key, FORD_RANGER_PIDS.get(key, {}).get("interval", 5)
                        ),
                    )))

                deadline = time.monotonic() + PID_TIME_BUDGET
                attempted = 0
                successful = 0
                selected: list[str] = []
                while due:
                    now = time.monotonic()
                    if attempted and now >= deadline:
                        break
                    due.sort(key=lambda key: (
                        -(now - self._next_poll.get(key, now)) /
                        requested_interval(key),
                        self._next_poll.get(key, 0.0), key,
                    ))
                    # Do not start a request that is predicted to exceed
                    # the remaining budget. Always allow the first request.
                    eligible = due if not attempted else [
                        key for key in due
                        if self._pid_response_seconds.get(key, 0.15)
                        <= deadline - now
                    ]
                    if not eligible:
                        break
                    key = eligible[0]
                    due.remove(key)
                    selected.append(key)
                    attempted += 1
                    request_started = time.monotonic()
                    request_succeeded = False
                    interval = self.poll_intervals.get(
                        key, STANDARD_INTERVALS.get(
                            key, FORD_RANGER_PIDS.get(key, {}).get("interval", 5)
                        ),
                    )
                    try:
                        if key in STANDARD_PIDS:
                            pid = STANDARD_PIDS[key]
                            if (self._supported_pids is not None and pid not in self._supported_pids
                                    and key != "oil_temp"):
                                _LOGGER.debug(
                                    "Skipping unsupported Mode 01 PID %02X (%s)",
                                    pid, key,
                                )
                                continue
                            raw = await link.query(pid, timeout=3)
                            decoded = decode(pid, raw or b"")
                            if key in decoded:
                                values[key] = decoded[key]
                                request_succeeded = True
                            else:
                                _LOGGER.debug(
                                    "No decodable response for Mode 01 PID %02X (%s)",
                                    pid, key,
                                )
                        elif key == "ford_odometer":
                            raw = await link.query_custom("22", "DD01", "7E0", timeout=5)
                            if raw and len(raw) >= 3:
                                values[key] = raw[0] * 65536 + raw[1] * 256 + raw[2]
                                request_succeeded = True
                            else:
                                _LOGGER.debug("No valid response for selected PID %s", key)
                        elif key in FORD_RANGER_PIDS:
                            spec = FORD_RANGER_PIDS[key]
                            raw = await link.query_custom(
                                spec["mode"], spec["pid"], spec["header"], timeout=3
                            )
                            if raw and len(raw) >= spec["response_bytes"]:
                                values[key] = evaluate_formula(
                                    spec["formula"], raw[:spec["response_bytes"]]
                                )
                                request_succeeded = True
                            else:
                                _LOGGER.debug("No valid response for selected PID %s", key)
                        elif key == "sync3_gps":
                            raw = await link.query_custom("22", "8012", "7D0", timeout=5)
                            if raw:
                                decoded = decode_sync3_gps(raw)
                                if decoded:
                                    values.update(decoded)
                                    request_succeeded = True
                                else:
                                    _LOGGER.debug("SYNC 3 GPS response could not be decoded")
                            else:
                                _LOGGER.debug("No valid response for SYNC 3 GPS")
                    except ElmTimeout:
                        _LOGGER.debug(
                            "No response for selected PID %s; will retry at next interval", key
                        )
                    except (ValueError, IndexError) as err:
                        _LOGGER.debug("Could not decode selected PID %s: %s", key, err)
                    finally:
                        # Always reschedule, including unsupported PIDs and
                        # timeouts, to avoid monopolising the request budget.
                        self._schedule(key, interval)
                        elapsed = time.monotonic() - request_started
                        previous = self._pid_response_seconds.get(key, elapsed)
                        self._pid_response_seconds[key] = (
                            0.7 * previous + 0.3 * elapsed
                        )
                        if request_succeeded:
                            successful += 1
                            self._pid_last_success[key] = time.monotonic()
                        _LOGGER.debug(
                            "OBD PID timing: key=%s duration=%.3fs success=%s "
                            "last_success_age=%.1fs",
                            key, elapsed, request_succeeded,
                            time.monotonic() - self._pid_last_success.get(
                                key, request_started
                            ),
                        )
                _LOGGER.debug(
                    "OBD polling: selected=%s requests=%d successful=%d "
                    "remaining_due=%d elapsed=%.3fs budget=%.3fs "
                    "gear_interval=%ss",
                    selected, attempted, successful, len(due),
                    time.monotonic() - (deadline - PID_TIME_BUDGET),
                    PID_TIME_BUDGET,
                    self.poll_intervals.get(
                        "transmission_gear",
                        FORD_RANGER_PIDS.get("transmission_gear", {}).get("interval", 5),
                    ),
                )

            return {"connected": True, "engine_running": self._engine_running,
                    "retry_in": 0, "connection_error": None,
                    "connect_attempts": self._connect_attempts,
                    "rpm_status": self._rpm_status,
                    "engine_detection_source": self._engine_detection_source,
                    "values": values}
        except ElmError as err:
            _LOGGER.warning("OBD session failed for %s: %s; dropping SPP session and reconnecting", self.address, err)
            await self._drop_link()
            self._connection_error = str(err)
            self._next_attempt = time.monotonic() + RECONNECT_INTERVAL
            _LOGGER.warning("Next OBD reconnect attempt in %s seconds", RECONNECT_INTERVAL)
            return _offline(values, self._engine_running, RECONNECT_INTERVAL,
                            self._connection_error, self._connect_attempts)

    async def _connect(self) -> bool:
        now = time.monotonic()
        if now < self._next_attempt:
            return False
        self._connect_attempts += 1
        _LOGGER.info("Attempting OBD Bluetooth connection (attempt %s)", self._connect_attempts)
        try:
            fd = await self._bluez.connect_spp(self.address)
            link = ElmLink(fd)
            try:
                await link.initialize()
            except ElmError:
                link.close()
                await self._bluez.disconnect_spp(self.address)
                raise
        except (BluezError, ElmError) as err:
            self._connection_error = str(err)
            self._next_attempt = time.monotonic() + RECONNECT_INTERVAL
            _LOGGER.warning(
                "Unable to connect to OBD adapter %s: %s; retrying in %s seconds",
                self.address, err, RECONNECT_INTERVAL,
            )
            return False
        self._link = link
        self._next_poll.clear()
        self._rpm_status = "not_polled"
        self._supported_pids = None
        self._next_detect = 0.0
        self._voltage_high_samples = 0
        self._voltage_low_samples = 0
        self._connection_error = None
        self._next_attempt = 0.0
        _LOGGER.info("Connected to OBD adapter %s (%s)", self.address, link.identity)
        return True

    def _close_fd(self) -> None:
        link, self._link = self._link, None
        if link is not None:
            link.close()

    async def _drop_link(self) -> None:
        self._close_fd()
        await self._bluez.disconnect_spp(self.address)

    async def async_close(self) -> None:
        await self._drop_link()
        await self._bluez.stop()
