"""Connection management and per-sensor polling for the OBD-II adapter."""

from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, CONF_SCAN_INTERVAL
from homeassistant.core import Event, EventStateChangedData, HomeAssistant
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .bluez import BluezClient, BluezError
from .const import (
    BACKOFF_MAX,
    BACKOFF_MIN,
    CONF_ENGINE_RUNNING_ENTITY,
    CONF_IDENTITY,
    DEFAULT_SCAN_INTERVAL,
    DETECT_RETRY,
    DOMAIN,
    MAX_REQUESTS_PER_UPDATE,
    SENSOR_DEFAULT_INTERVALS,
)
from .custom_pid import evaluate_formula
from .ford_pid_library import FORD_RANGER_PIDS
from .elm import ElmError, ElmLink, ElmTimeout
from .pids import PIDS, PROBE_PID, decode
from .sync3_gps import decode_sync3_gps

_LOGGER = logging.getLogger(__name__)

# A single Mode 01 request can provide more than one sensor value.
PID_KEYS: dict[int, tuple[str, ...]] = {
    0x01: ("check_engine", "dtc_count"),
    0x04: ("engine_load",),
    0x05: ("coolant_temp",),
    0x0B: ("intake_pressure",),
    0x0C: ("rpm",),
    0x0D: ("speed",),
    0x0F: ("intake_temp",),
    0x10: ("maf",),
    0x11: ("throttle",),
    0x1F: ("run_time",),
    0x2F: ("fuel_level",),
    0x33: ("baro_pressure",),
    0x42: ("ecu_voltage",),
    0x46: ("ambient_temp",),
    0x5C: ("oil_temp",),
    0x5E: ("fuel_rate",),
}


def _offline(values: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return offline status while retaining the last known sensor values."""
    return {"connected": False, "values": dict(values or {})}


class ObdCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keeps one SPP link open and schedules each PID independently."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, bluez: BluezClient
    ) -> None:
        # A one-second scheduler tick permits fast sensors while slower sensors
        # retain their own cadence. ELM requests are still sequential.
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=1),
        )
        self.address: str = entry.data[CONF_ADDRESS]
        self.identity: str = entry.data.get(CONF_IDENTITY) or "ELM327 adapter"
        self._entry = entry
        self._bluez = bluez
        self._link: ElmLink | None = None
        self._supported: set[int] | None = None
        self._next_attempt = 0.0
        self._next_detect = 0.0
        self._backoff = BACKOFF_MIN
        self._next_poll: dict[str, float] = {}
        self._engine_entity = entry.options.get(CONF_ENGINE_RUNNING_ENTITY)
        self._unsub_engine_listener = (
            async_track_state_change_event(
                hass, self._engine_entity, self._async_engine_state_changed
            )
            if self._engine_entity
            else None
        )
        if self._engine_entity and not self._engine_running():
            self.update_interval = None
        bluez.profile.on_disconnect_request = lambda _dev: self._close_fd()

    def _interval(self, key: str, fallback: int | None = None) -> int:
        configured = self._entry.options.get("sensor_intervals", {})
        if key in configured:
            return max(1, min(300, int(configured[key])))
        return max(1, min(300, int(
            fallback
            or SENSOR_DEFAULT_INTERVALS.get(
                key, self._entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            )
        )))

    def _due(self, key: str, now: float, interval: int) -> bool:
        return now >= self._next_poll.get(key, 0.0)

    def _scheduled(self, key: str, now: float, interval: int) -> None:
        self._next_poll[key] = now + interval

    def _engine_running(self) -> bool:
        """Return whether the optional configured binary sensor is on."""
        entity_id = self._entry.options.get(CONF_ENGINE_RUNNING_ENTITY)
        if not entity_id:
            return True
        state = self.hass.states.get(entity_id)
        return state is not None and state.state == "on"

    def _async_engine_state_changed(self, event: Event[EventStateChangedData]) -> None:
        """Pause periodic coordinator updates while the engine gate is off."""
        if self._engine_running():
            self.update_interval = timedelta(seconds=1)
            self.hass.async_create_task(self.async_request_refresh())
        else:
            self.update_interval = None

    async def _async_update_data(self) -> dict[str, Any]:
        # Fail closed when a configured gate is off, missing, or unavailable.
        # Avoid connecting/initializing the adapter while the vehicle is stopped.
        if not self._engine_running():
            return {
                "connected": self._link is not None and not self._link.closed,
                "values": dict((self.data or {}).get("values", {})),
            }

        if (self._link is None or self._link.closed) and not await self._connect():
            return _offline((self.data or {}).get("values", {}))
        link = self._link
        assert link is not None
        now = time.monotonic()
        values = dict((self.data or {}).get("values", {}))
        try:
            adapter_interval = self._interval("adapter_voltage", 10)
            if self._due("adapter_voltage", now, adapter_interval):
                try:
                    values["adapter_voltage"] = await link.voltage()
                except ElmTimeout:
                    _LOGGER.debug("Adapter voltage query timed out")
                self._scheduled("adapter_voltage", time.monotonic(), adapter_interval)

            if self._supported is None and now >= self._next_detect:
                found = await link.supported_pids()
                if found:
                    self._supported = found
                    _LOGGER.debug(
                        "Supported PIDs: %s",
                        " ".join(f"{p:02X}" for p in sorted(found)),
                    )
                else:
                    self._next_detect = time.monotonic() + DETECT_RETRY

            if self._supported:
                await self._poll(link, self._supported, values)
            return {"connected": True, "values": values}
        except ElmError as err:
            _LOGGER.debug("Lost link to %s: %s", self.address, err)
            await self._drop_link()
            self._next_attempt = time.monotonic() + BACKOFF_MIN
            return _offline(values)

    async def _poll(
        self, link: ElmLink, supported: set[int], values: dict[str, Any]
    ) -> None:
        now = time.monotonic()
        requests = 0
        order = [PROBE_PID] + sorted(p for p in PIDS if p != PROBE_PID)
        gps_enabled = self._entry.options.get("sync3_gps_enabled", False)
        custom_items = [
            item for item in self._entry.options.get("custom_pids", [])
            if item.get("enabled", True)
        ]
        ford_items = [
            FORD_RANGER_PIDS[key]
            for key in self._entry.options.get("ford_pids_enabled", FORD_RANGER_PIDS)
            if key in FORD_RANGER_PIDS
        ]
        # Reserve request capacity for enhanced PIDs and GPS so standard
        # Mode 01 polling cannot starve these separately scheduled requests.
        reserved_requests = int(gps_enabled) + int(bool(custom_items or ford_items))
        standard_request_limit = max(1, MAX_REQUESTS_PER_UPDATE - reserved_requests)
        for pid in order:
            if requests >= standard_request_limit:
                break
            if pid not in supported:
                continue
            keys = PID_KEYS.get(pid, ())
            intervals = [self._interval(key) for key in keys]
            interval = min(intervals, default=self._interval("rpm"))
            schedule_key = f"mode01_{pid:02X}"
            if not self._due(schedule_key, now, interval):
                continue
            requests += 1
            try:
                raw = await link.query(pid)
            except ElmTimeout:
                _LOGGER.debug("PID %02X timed out", pid)
                raw = None
            self._scheduled(schedule_key, time.monotonic(), interval)
            if raw is None:
                # Keep the last valid fuel level: many vehicles stop reporting
                # this PID when the ignition is off or the ECU goes to sleep.
                for key in keys:
                    if key != "fuel_level":
                        values.pop(key, None)
                if pid == PROBE_PID:
                    break
                continue
            values.update(decode(pid, raw))

        if gps_enabled:
            # SYNC 3 APIM GPS data is one compound Mode 22 response.
            gps_interval = 5
            gps_key = "sync3_gps"
            if requests < MAX_REQUESTS_PER_UPDATE and self._due(gps_key, time.monotonic(), gps_interval):
                requests += 1
                try:
                    raw_gps = await link.query_custom("22", "8012", "7D0", timeout=8)
                    if raw_gps is not None:
                        values.update(decode_sync3_gps(raw_gps))
                    else:
                        for gps_sensor in (
                            "sync3_gps_altitude", "sync3_gps_latitude",
                            "sync3_gps_longitude", "sync3_gps_fix",
                            "sync3_gps_speed", "sync3_gps_heading",
                        ):
                            values.pop(gps_sensor, None)
                except (ElmTimeout, ValueError) as err:
                    _LOGGER.debug("SYNC 3 GPS query failed: %s", err)
                    for gps_sensor in (
                        "sync3_gps_altitude", "sync3_gps_latitude",
                        "sync3_gps_longitude", "sync3_gps_fix",
                        "sync3_gps_speed", "sync3_gps_heading",
                    ):
                        values.pop(gps_sensor, None)
                self._scheduled(gps_key, time.monotonic(), gps_interval)

        for item in ford_items:
            if requests >= MAX_REQUESTS_PER_UPDATE:
                break
            key = f"ford_{next(k for k, v in FORD_RANGER_PIDS.items() if v is item)}"
            interval = self._interval(key, item.get("interval", DEFAULT_SCAN_INTERVAL))
            if not self._due(key, time.monotonic(), interval):
                continue
            requests += 1
            try:
                raw = await link.query_custom(item["mode"], item["pid"], item.get("header", ""))
                needed = int(item.get("response_bytes", 1))
                if raw is not None and len(raw) >= needed:
                    values[key] = evaluate_formula(item["formula"], raw[:needed])
                elif key != "ford_odometer":
                    values.pop(key, None)
            except ElmTimeout:
                if key != "ford_odometer":
                    values.pop(key, None)
                _LOGGER.debug("Ford PID %s timed out", item.get("name"))
            except (ValueError, KeyError) as err:
                values.pop(key, None)
                _LOGGER.warning("Ford PID %s failed to decode: %s", item.get("name"), err)
            self._scheduled(key, time.monotonic(), interval)

        for item in custom_items:
            if requests >= MAX_REQUESTS_PER_UPDATE:
                break
            key = f"custom_{item['id']}"
            interval = self._interval(key, item.get("interval", DEFAULT_SCAN_INTERVAL))
            if not self._due(key, time.monotonic(), interval):
                continue
            requests += 1
            try:
                raw = await link.query_custom(
                    item["mode"], item["pid"], item.get("header", "")
                )
                if raw is not None and len(raw) >= int(item.get("response_bytes", 1)):
                    values[key] = evaluate_formula(
                        item["formula"], raw[: int(item.get("response_bytes", 1))]
                    )
                else:
                    values.pop(key, None)
            except ElmTimeout:
                values.pop(key, None)
                _LOGGER.debug("Custom PID %s timed out", item.get("name"))
            except (ValueError, KeyError) as err:
                values.pop(key, None)
                _LOGGER.warning("Custom PID %s failed to decode: %s", item.get("name"), err)
            self._scheduled(key, time.monotonic(), interval)

    async def async_test_custom_pid(self, item: dict[str, Any]) -> tuple[str, Any]:
        """Test a custom PID over the active adapter connection."""
        link = self._link
        if link is None or link.closed:
            raise ElmError("Adapter is not connected; turn the ignition on and retry")
        raw = await link.query_custom(item["mode"], item["pid"], item.get("header", ""))
        if raw is None:
            raise ElmTimeout("The ECU did not return this PID")
        needed = int(item.get("response_bytes", 1))
        if len(raw) < needed:
            raise ElmError(f"ECU returned {len(raw)} data bytes; {needed} required")
        return raw.hex(" ").upper(), evaluate_formula(item["formula"], raw[:needed])

    async def _connect(self) -> bool:
        now = time.monotonic()
        if now < self._next_attempt:
            return False
        try:
            fd = await self._bluez.connect_spp(self.address)
        except BluezError as err:
            self._schedule_retry(now, err)
            return False
        link = ElmLink(fd)
        try:
            await link.initialize()
        except ElmError as err:
            link.close()
            await self._bluez.disconnect_spp(self.address)
            self._schedule_retry(now, err)
            return False
        self._link = link
        self._supported = None
        self._next_poll.clear()
        self._backoff = BACKOFF_MIN
        _LOGGER.info("Connected to %s (%s)", self.address, link.identity)
        return True

    def _schedule_retry(self, now: float, err: Exception) -> None:
        self._next_attempt = now + self._backoff
        _LOGGER.debug(
            "Connect to %s failed (%s); retry in %ss",
            self.address, err, self._backoff,
        )
        self._backoff = min(self._backoff * 2, BACKOFF_MAX)

    def _close_fd(self) -> None:
        if self._link is not None:
            self._link.close()
            self._link = None

    async def _drop_link(self) -> None:
        had_link = self._link is not None
        self._close_fd()
        if had_link:
            await self._bluez.disconnect_spp(self.address)

    async def async_close(self) -> None:
        if self._unsub_engine_listener is not None:
            self._unsub_engine_listener()
            self._unsub_engine_listener = None
        await self._drop_link()
        await self._bluez.stop()
