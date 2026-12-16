"""OBD sensor entities."""
from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import UnitOfElectricPotential, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ObdConfigEntry
from .entity import ObdEntity

SENSORS = (
    SensorEntityDescription(
        key="adapter_voltage",
        name="OBD voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="engine_rpm",
        name="Engine RPM",
        icon="mdi:engine",
        native_unit_of_measurement="rpm",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    SensorEntityDescription(
        key="ford_odometer",
        name="Odometer",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
    ),
    SensorEntityDescription(
        key="fuel_rate",
        name="Fuel rate",
        icon="mdi:fuel",
        native_unit_of_measurement="L/h",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ObdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([
        ObdSensor(entry.runtime_data, description) for description in SENSORS
    ])


class ObdSensor(RestoreEntity, ObdEntity, SensorEntity):
    """A retained sensor value from the OBD poller."""

    def __init__(self, coordinator, description: SensorEntityDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._restored_value = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._key != "ford_odometer":
            return
        last_state = await self.async_get_last_state()
        if last_state is not None:
            try:
                self._restored_value = int(float(last_state.state))
            except (TypeError, ValueError):
                pass

    @property
    def native_value(self):
        value = self._value
        if self._key == "ford_odometer" and value is None:
            return self._restored_value
        return value

    @property
    def available(self) -> bool:
        if self._key == "ford_odometer":
            return self._value is not None or self._restored_value is not None
        return super().available
