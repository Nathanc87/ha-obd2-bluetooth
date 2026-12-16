"""Small, sequential OBD polling coordinator.

The first release intentionally polls only adapter voltage, Ford odometer,
and standard OBD-II fuel rate. Any transport/ELM timeout invalidates the
session so the next connection attempt starts with a clean adapter state.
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
from .elm import ElmError, ElmLink

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = 2
VOLTAGE_INTERVAL = 10
ODOMETER_INTERVAL = 30
FUEL_RATE_INTERVAL = 5


def _offline(values: dict[str, Any]) -> dict[str, Any]:
    return {"connected": False, "values": dict(values)}


class ObdCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Owns one ELM327 SPP session and polls three readings in sequence."""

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
        # BlueZ can independently report that the remote SPP profile closed.
        self._bluez.profile.on_disconnect_request = lambda _device: self._close_fd()

    def _due(self, key: str, now: float, interval: int) -> bool:
        return now >= self._next_poll.get(key, 0.0)

    def _schedule(self, key: str, interval: int) -> None:
        self._next_poll[key] = time.monotonic() + interval

    async def _async_update_data(self) -> dict[str, Any]:
        values = dict((self.data or {}).get("values", {}))
        if self._link is None or self._link.closed:
            if not await self._connect():
                return _offline(values)

        link = self._link
        assert link is not None
        try:
            now = time.monotonic()

            if self._due("voltage", now, VOLTAGE_INTERVAL):
                voltage = await link.voltage()
                if voltage is not None:
                    values["adapter_voltage"] = voltage
                self._schedule("voltage", VOLTAGE_INTERVAL)

            now = time.monotonic()
            if self._due("odometer", now, ODOMETER_INTERVAL):
                # Confirmed on the user's 2021 PX3 Ranger: Mode 22 DID DD01,
                # engine ECU request header 7E0, three-byte kilometre value.
                raw = await link.query_custom("22", "DD01", "7E0", timeout=8)
                if raw is not None and len(raw) >= 3:
                    values["ford_odometer"] = (
                        raw[0] * 65536 + raw[1] * 256 + raw[2]
                    )
                self._schedule("odometer", ODOMETER_INTERVAL)

            now = time.monotonic()
            if self._due("fuel_rate", now, FUEL_RATE_INTERVAL):
                # SAE J1979 Mode 01 PID 5E: 0.05 litres/hour per bit.
                raw = await link.query(0x5E, timeout=5)
                if raw is not None and len(raw) >= 2:
                    values["fuel_rate"] = (raw[0] * 256 + raw[1]) * 0.05
                else:
                    values.pop("fuel_rate", None)
                self._schedule("fuel_rate", FUEL_RATE_INTERVAL)

            return {"connected": True, "values": values}

        except ElmError as err:
            _LOGGER.warning("OBD session failed for %s: %s; reconnecting", self.address, err)
            await self._drop_link()
            self._next_attempt = time.monotonic() + self._backoff
            self._backoff = min(self._backoff * 2, BACKOFF_MAX)
            return _offline(values)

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
            _LOGGER.warning("Unable to connect to OBD adapter %s: %s", self.address, err)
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
