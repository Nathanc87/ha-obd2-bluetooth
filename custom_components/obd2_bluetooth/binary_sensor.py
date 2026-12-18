"""Diagnostic and engine-state binary sensors."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass, BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ObdConfigEntry
from .entity import ObdEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ObdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([
        AdapterConnected(entry.runtime_data),
        EngineRunning(entry.runtime_data),
    ])


class AdapterConnected(ObdEntity, BinarySensorEntity):
    """On while the ELM SPP session is active and responding."""

    _attr_name = "Adapter connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "connected")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        return bool((self.coordinator.data or {}).get("connected"))


class EngineRunning(ObdEntity, BinarySensorEntity):
    """Engine state inferred from consecutive valid RPM readings."""

    _attr_name = "Engine running"
    _attr_icon = "mdi:engine"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "engine_running")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        return bool((self.coordinator.data or {}).get("engine_running"))


class ExperimentalDoor(ObdEntity, BinarySensorEntity):
    """Unverified Focus 0x360 mapping; unknown without a received frame."""

    _attr_device_class = BinarySensorDeviceClass.DOOR

    def __init__(self, coordinator, key: str, name: str) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name + " (experimental)"

    @property
    def available(self) -> bool:
        data = self.coordinator.data or {}
        return bool(data.get("connected")) and self._key in data.get("values", {})

    @property
    def is_on(self) -> bool | None:
        return (self.coordinator.data or {}).get("values", {}).get(self._key)
