"""Sensors for the OBD-II adapter."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfLength,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ObdConfigEntry
from .entity import ObdEntity
from .ford_pid_library import FORD_RANGER_PIDS

M = SensorStateClass.MEASUREMENT


def _temp(key: str, name: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, name=name, device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=M,
    )


def _pct(key: str, name: str, icon: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, name=name, icon=icon, native_unit_of_measurement=PERCENTAGE,
        state_class=M, suggested_display_precision=0,
    )


def _kpa(key: str, name: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, name=name, device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.KPA, state_class=M,
    )


def _current(key: str, name: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, name=name, device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=M, suggested_display_precision=1,
    )


SENSORS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="adapter_voltage", name="Starter battery voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=M, suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="ecu_voltage", name="ECU voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=M, suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="rpm", name="Engine RPM", icon="mdi:engine",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE, state_class=M,
    ),
    SensorEntityDescription(
        key="speed", name="Vehicle speed", device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR, state_class=M,
    ),
    _temp("coolant_temp", "Coolant temperature"),
    _temp("oil_temp", "Oil temperature"),
    _temp("intake_temp", "Intake air temperature"),
    _temp("ambient_temp", "Ambient temperature"),
    SensorEntityDescription(
        key="ford_odometer", name="Odometer",
        native_unit_of_measurement=UnitOfLength.KILOMETERS, state_class=M,
        suggested_display_precision=1,
    ),
    _temp("ford_transmission_temp", "Transmission temperature"),
    SensorEntityDescription(
        key="ford_transmission_gear", name="Transmission gear position",
        icon="mdi:car-shift-pattern", state_class=M,
    ),
    _pct("ford_battery_soc", "Battery state of charge - estimated", "mdi:battery"),
    _current("ford_alternator_current", "Alternator current output"),
    _current("ford_battery_current", "Battery current in / out"),
    _pct("ford_dpf_soot", "DPF soot blockage - open loop", "mdi:air-filter"),
    _temp("ford_egt_11", "EGT 11 - post turbo"),
    _temp("ford_egt_12", "EGT 12 - pre DPF"),
    _temp("ford_egt_13", "EGT 13 - post DPF"),
    SensorEntityDescription(
        key="ford_turbo_boost", name="Turbo boost pressure",
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.KPA, state_class=M,
    ),
    _pct("fuel_level", "Fuel level", "mdi:gas-station"),
    _pct("engine_load", "Engine load", "mdi:engine"),
    _pct("throttle", "Throttle position", "mdi:speedometer"),
    _kpa("intake_pressure", "Intake manifold pressure"),
    _kpa("baro_pressure", "Barometric pressure"),
    SensorEntityDescription(
        key="sync3_gps_latitude", name="SYNC 3 GPS Latitude",
        icon="mdi:latitude", native_unit_of_measurement="°", state_class=M,
        suggested_display_precision=6,
    ),
    SensorEntityDescription(
        key="sync3_gps_longitude", name="SYNC 3 GPS Longitude",
        icon="mdi:longitude", native_unit_of_measurement="°", state_class=M,
        suggested_display_precision=6,
    ),
    SensorEntityDescription(
        key="sync3_gps_altitude", name="SYNC 3 GPS Altitude",
        icon="mdi:altimeter", native_unit_of_measurement=UnitOfLength.METERS,
        state_class=M, suggested_display_precision=0,
    ),
    SensorEntityDescription(
        key="sync3_gps_speed", name="SYNC 3 GPS Speed",
        icon="mdi:speedometer", native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=M, suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="sync3_gps_heading", name="SYNC 3 GPS Heading",
        icon="mdi:compass", native_unit_of_measurement="°", state_class=M,
        suggested_display_precision=0,
    ),
    SensorEntityDescription(
        key="sync3_gps_fix", name="SYNC 3 GPS Fix",
        icon="mdi:satellite-variant",
    ),
    SensorEntityDescription(
        key="maf", name="Mass air flow", icon="mdi:weather-windy",
        native_unit_of_measurement="g/s", state_class=M,
    ),
    SensorEntityDescription(
        key="fuel_rate", name="Fuel rate", icon="mdi:fuel",
        native_unit_of_measurement="L/h", state_class=M,
    ),
    SensorEntityDescription(
        key="run_time", name="Run time since start",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS, state_class=M,
    ),
    SensorEntityDescription(
        key="dtc_count", name="Stored trouble codes", icon="mdi:car-wrench",
        state_class=M, entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ObdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    enabled_ford = entry.options.get("ford_pids_enabled", list(FORD_RANGER_PIDS))
    entities = [
        ObdSensor(coordinator, d) for d in SENSORS
        if not d.key.startswith("ford_")
        or d.key.removeprefix("ford_") in enabled_ford
    ]
    entities.extend(
        ObdCustomSensor(coordinator, item)
        for item in entry.options.get("custom_pids", [])
        if item.get("enabled", True)
    )
    async_add_entities(entities)


class ObdSensor(RestoreEntity, ObdEntity, SensorEntity):
    def __init__(self, coordinator, description: SensorEntityDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._restored_value = None

    async def async_added_to_hass(self) -> None:
        """Restore retained fuel-level and odometer readings after restart."""
        await super().async_added_to_hass()
        if self._key not in ("fuel_level", "ford_odometer"):
            return
        last_state = await self.async_get_last_state()
        if last_state is None:
            return
        try:
            self._restored_value = float(last_state.state)
        except (TypeError, ValueError):
            self._restored_value = None

    @property
    def native_value(self):
        value = self._value
        if self._key in ("fuel_level", "ford_odometer") and value is None:
            return self._restored_value
        return value

    @property
    def available(self) -> bool:
        if self._key in ("fuel_level", "ford_odometer"):
            return self._value is not None or self._restored_value is not None
        return super().available


class ObdCustomSensor(ObdEntity, SensorEntity):
    """A sensor created from a user-defined OBD PID."""

    def __init__(self, coordinator, item: dict) -> None:
        key = f"custom_{item['id']}"
        super().__init__(coordinator, key)
        self._attr_name = item["name"]
        self._attr_native_unit_of_measurement = item.get("unit") or None
        self._attr_icon = "mdi:car-info"
        self._attr_suggested_display_precision = 2
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        return self._value
