"""Engine-aware, sequential OBD polling coordinator.

Keep the Bluetooth SPP session open while the vehicle is parked. Use RPM as
the lightweight ECU/engine detector, and only poll trip statistics once the
engine is confirmed running.
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .bluez import BluezClient, BluezError
from .const import BACKOFF_MAX, BACKOFF_MIN, DOMAIN
from .elm import ElmError, ElmLink, ElmTimeout

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = 1
ENGINE_OFF_RPM_INTERVAL = 2
ENGINE_ON_RPM_INTERVAL = 1
VOLTAGE_OFF_INTERVAL = 30
VOLTAGE_ON_INTERVAL = 10
ODOMETER_INTERVAL = 30
FUEL_RATE_INTERVAL = 5

ENGINE_RUNNING_RPM = 400
ENGINE_START_CONFIRMATIONS = 2
ENGINE_STOP_CONFIRMATIONS = 4


def _offline(values: dict[str, Any], engine_running: bool) -> dict[str, Any]:
    return {
        "connected": False,
        "engine_running": engine_running,
        "values": dict(values),
    }


class ObdCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Owns one ELM327 SPP session and manages engine-aware polling."""

    def __init__(self, hass, entry: ConfigEntry, bluez: BluezClient) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN,
            update_interval=timedelta(seconds=POLL_INTERVAL),
        )
        self.address = entry.data[CONF_ADDRESS]
        self.identity = entry.data.get("identity", "ELM327 adapter")
        self._bluez = bluez
        self._link: ElmLink | None = None
        self._next_attempt = 0.0
        self._backoff = BACKOFF_MIN
        self._next_poll: dict[str, float] = {}
        self._engine_running = False
        self._running_samples = 0
        self._stopped_samples = 0
        self._no_rpm_samples = 0
        # BlueZ can independently report that the remote SPP profile closed.
        self._bluez.profile.on_disconnect_request = lambda _device: self._close_fd()

    def _due(self, key: str, now: float) -> bool:
        return now >= self._next_poll.get(key, 0.0)

    def _schedule(self, key: str, interval: int) -> None:
        self._next_poll[key] = time.monotonic() + interval

    def _set_engine_state(self, running: bool) -> None:
        if self._engine_running != running:
            self._engine_running = running
            _LOGGER.info(
                "Engine state changed: %s",
                "running" if running else "stopped",
            )
            if running:
                # Begin all trip sensors immediately after RPM confirms start.
                self._next_poll.clear()
            else:
                # Avoid carrying a due-now burst into the parked state.
                self._next_poll = {}

    def _process_rpm(self, rpm: float | None) -> None:
        if rpm is None:
            self._no_rpm_samples += 1
            self._running_samples = 0
            if self._engine_running and self._no_rpm_samples >= ENGINE_STOP_CONFIRMATIONS:
                self._stopped_samples += 1
                if self._stopped_samples >= ENGINE_STOP_CONFIRMATIONS:
                    self._set_engine_state(False)
            return

        self._no_rpm_samples = 0
        if rpm >= ENGINE_RUNNING_RPM:
            self._running_samples += 1
            self._stopped_samples = 0
            if not self._engine_running and self._running_samples >= ENGINE_START_CONFIRMATIONS:
                self._set_engine_state(True)
        else:
            self._running_samples = 0
            if self._engine_running:
                self._stopped_samples += 1
                if self._stopped_samples >= ENGINE_STOP_CONFIRMATIONS:
                    self._set_engine_state(False)

    async def _async_update_data(self) -> dict[str, Any]:
        values = dict((self.data or {}).get("values", {}))
        if self._link is None or self._link.closed:
            if not await self._connect():
                return _offline(values, self._engine_running)

        link = self._link
        assert link is not None
        try:
            now = time.monotonic()

            # RPM is always first and is the only ECU PID polled while parked.
            rpm_interval = (
                ENGINE_ON_RPM_INTERVAL if self._engine_running
                else ENGINE_OFF_RPM_INTERVAL
            )
            if self._due("rpm", now):
                rpm = None
                try:
                    raw_rpm = await link.query(0x0C, timeout=5)
                except ElmTimeout:
                    # With the engine off, the ECU may not answer at all.
                    # Check the adapter itself before deciding the SPP link
                    # has failed; an ELM response keeps the session alive.
                    await link.command("AT", timeout=2)
                    raw_rpm = None
                    _LOGGER.debug(
                        "No RPM response from ECU; ELM adapter is still responsive"
                    )
                if raw_rpm is not None and len(raw_rpm) >= 2:
                    rpm = ((raw_rpm[0] * 256) + raw_rpm[1]) / 4
                    values["engine_rpm"] = rpm
                self._process_rpm(rpm)
                self._schedule("rpm", rpm_interval)

            # Re-evaluate after RPM in case this tick detected engine start.
            now = time.monotonic()
            voltage_interval = (
                VOLTAGE_ON_INTERVAL if self._engine_running
                else VOLTAGE_OFF_INTERVAL
            )
            if self._due("voltage", now):
                voltage = await link.voltage()
                if voltage is not None:
                    values["adapter_voltage"] = voltage
                self._schedule("voltage", voltage_interval)

            if self._engine_running:
                now = time.monotonic()
                if self._due("odometer", now):
                    # Confirmed on the user's 2021 PX3 Ranger: Mode 22 DID DD01,
                    # engine ECU request header 7E0, three-byte kilometre value.
                    raw = await link.query_custom("22", "DD01", "7E0", timeout=8)
                    if raw is not None and len(raw) >= 3:
                        values["ford_odometer"] = (
                            raw[0] * 65536 + raw[1] * 256 + raw[2]
                        )
                    self._schedule("odometer", ODOMETER_INTERVAL)

                now = time.monotonic()
                if self._due("fuel_rate", now):
                    # SAE J1979 Mode 01 PID 5E: 0.05 litres/hour per bit.
                    raw = await link.query(0x5E, timeout=5)
                    if raw is not None and len(raw) >= 2:
                        values["fuel_rate"] = (raw[0] * 256 + raw[1]) * 0.05
                    else:
                        values.pop("fuel_rate", None)
                    self._schedule("fuel_rate", FUEL_RATE_INTERVAL)

            return {
                "connected": True,
                "engine_running": self._engine_running,
                "values": values,
            }

        except ElmError as err:
            _LOGGER.warning(
                "OBD session failed for %s: %s; dropping SPP session and reconnecting",
                self.address, err,
            )
            await self._drop_link()
            self._next_attempt = time.monotonic() + self._backoff
            self._backoff = min(self._backoff * 2, BACKOFF_MAX)
            return _offline(values, self._engine_running)

    async def _connect(self) -> bool:
        now = time.monotonic()
        if now < self._next_attempt:
            return False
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
            _LOGGER.warning(
                "Unable to connect to OBD adapter %s: %s", self.address, err
            )
            self._next_attempt = now + self._backoff
            self._backoff = min(self._backoff * 2, BACKOFF_MAX)
            return False

        self._link = link
        self._next_poll.clear()
        self._backoff = BACKOFF_MIN
        self._next_attempt = 0.0
        _LOGGER.info("Connected to OBD adapter %s (%s)", self.address, link.identity)
        return True

    def _close_fd(self) -> None:
        """Handle a remote BlueZ profile-disconnect notification."""
        link, self._link = self._link, None
        if link is not None:
            link.close()

    async def _drop_link(self) -> None:
        self._close_fd()
        await self._bluez.disconnect_spp(self.address)

    async def async_close(self) -> None:
        await self._drop_link()
        await self._bluez.stop()
