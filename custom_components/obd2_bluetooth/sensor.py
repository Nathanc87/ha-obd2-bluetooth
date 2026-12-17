"""Selectable OBD sensor entities."""
from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import UnitOfElectricPotential, UnitOfLength, UnitOfTime, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ObdConfigEntry
from .config_flow import DEFAULT_ENABLED, SENSOR_LABELS
from .entity import ObdEntity

DESCRIPTIONS = {
    "adapter_voltage": SensorEntityDescription(key="adapter_voltage", name="OBD voltage", device_class=SensorDeviceClass.VOLTAGE, native_unit_of_measurement=UnitOfElectricPotential.VOLT, state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2),
    "engine_rpm": SensorEntityDescription(key="engine_rpm", name="Engine RPM", icon="mdi:engine", native_unit_of_measurement="rpm", state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0),
    "ford_odometer": SensorEntityDescription(key="ford_odometer", name="Odometer", native_unit_of_measurement=UnitOfLength.KILOMETERS, state_class=SensorStateClass.TOTAL_INCREASING, suggested_display_precision=0),
    "fuel_rate": SensorEntityDescription(key="fuel_rate", name="Fuel rate", icon="mdi:fuel", native_unit_of_measurement="L/h", state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2),
    "speed": SensorEntityDescription(key="speed", name="Vehicle speed", native_unit_of_measurement="km/h", state_class=SensorStateClass.MEASUREMENT),
    "coolant_temp": SensorEntityDescription(key="coolant_temp", name="Coolant temperature", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "oil_temp": SensorEntityDescription(key="oil_temp", name="Engine oil temperature", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "intake_temp": SensorEntityDescription(key="intake_temp", name="Intake air temperature", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "ambient_temp": SensorEntityDescription(key="ambient_temp", name="Outside temperature", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "fuel_level": SensorEntityDescription(key="fuel_level", name="Fuel level", native_unit_of_measurement="%", state_class=SensorStateClass.MEASUREMENT),
    "engine_load": SensorEntityDescription(key="engine_load", name="Engine load", native_unit_of_measurement="%", state_class=SensorStateClass.MEASUREMENT),
    "throttle": SensorEntityDescription(key="throttle", name="Throttle position", native_unit_of_measurement="%", state_class=SensorStateClass.MEASUREMENT),
    "intake_pressure": SensorEntityDescription(key="intake_pressure", name="Intake manifold pressure", native_unit_of_measurement="kPa", state_class=SensorStateClass.MEASUREMENT),
    "baro_pressure": SensorEntityDescription(key="baro_pressure", name="Barometric pressure", native_unit_of_measurement="kPa", state_class=SensorStateClass.MEASUREMENT),
    "maf": SensorEntityDescription(key="maf", name="Mass air flow", native_unit_of_measurement="g/s", state_class=SensorStateClass.MEASUREMENT),
    "ecu_voltage": SensorEntityDescription(key="ecu_voltage", name="ECU voltage", device_class=SensorDeviceClass.VOLTAGE, native_unit_of_measurement=UnitOfElectricPotential.VOLT, state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2),
    "run_time": SensorEntityDescription(key="run_time", name="Engine run time", native_unit_of_measurement="s", state_class=SensorStateClass.MEASUREMENT),
    "dtc_count": SensorEntityDescription(key="dtc_count", name="Diagnostic trouble codes", native_unit_of_measurement=""),
    "check_engine": SensorEntityDescription(key="check_engine", name="Check engine status"),
    "transmission_temp": SensorEntityDescription(key="transmission_temp", name="Transmission temperature", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "transmission_gear": SensorEntityDescription(key="transmission_gear", name="Transmission gear"),
    "battery_soc": SensorEntityDescription(key="battery_soc", name="Battery state of charge", native_unit_of_measurement="%", state_class=SensorStateClass.MEASUREMENT),
    "alternator_current": SensorEntityDescription(key="alternator_current", name="Alternator current", native_unit_of_measurement="A", state_class=SensorStateClass.MEASUREMENT),
    "battery_current": SensorEntityDescription(key="battery_current", name="Battery current", native_unit_of_measurement="A", state_class=SensorStateClass.MEASUREMENT),
    "dpf_soot": SensorEntityDescription(key="dpf_soot", name="DPF soot blockage", native_unit_of_measurement="%", state_class=SensorStateClass.MEASUREMENT),
    "egt_11": SensorEntityDescription(key="egt_11", name="EGT 11 post turbo", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "egt_12": SensorEntityDescription(key="egt_12", name="EGT 12 pre DPF", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "egt_13": SensorEntityDescription(key="egt_13", name="EGT 13 post DPF", device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT),
    "turbo_boost": SensorEntityDescription(key="turbo_boost", name="Turbo boost pressure", native_unit_of_measurement="kPa", state_class=SensorStateClass.MEASUREMENT),
    "sync3_gps_latitude": SensorEntityDescription(key="sync3_gps_latitude", name="SYNC 3 GPS latitude", native_unit_of_measurement="°", suggested_display_precision=6),
    "sync3_gps_longitude": SensorEntityDescription(key="sync3_gps_longitude", name="SYNC 3 GPS longitude", native_unit_of_measurement="°", suggested_display_precision=6),
    "sync3_gps_altitude": SensorEntityDescription(key="sync3_gps_altitude", name="SYNC 3 GPS altitude", native_unit_of_measurement="m"),
    "sync3_gps_speed": SensorEntityDescription(key="sync3_gps_speed", name="SYNC 3 GPS speed", native_unit_of_measurement="km/h"),
    "sync3_gps_heading": SensorEntityDescription(key="sync3_gps_heading", name="SYNC 3 GPS heading", native_unit_of_measurement="°"),
    "sync3_gps_fix": SensorEntityDescription(key="sync3_gps_fix", name="SYNC 3 GPS fix status"),
}


async def async_setup_entry(hass: HomeAssistant, entry: ObdConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    enabled = set(entry.options.get("enabled_sensors", DEFAULT_ENABLED))
    enabled.update({"adapter_voltage", "engine_rpm"})
    async_add_entities(
        [ObdSensor(entry.runtime_data, DESCRIPTIONS[key]) for key in DESCRIPTIONS if key in enabled]
        + [ReconnectInSensor(entry.runtime_data), ObdDiagnosticTextSensor(entry.runtime_data, "rpm_status", "RPM request status"), ObdDiagnosticTextSensor(entry.runtime_data, "engine_detection_source", "Engine detection source")]
    )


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


class ReconnectInSensor(ObdEntity, SensorEntity):
    """Seconds until the next Bluetooth reconnect attempt."""

    _attr_name = "Reconnect in"
    _attr_icon = "mdi:timer-refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "reconnect_in")

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        if data.get("connected"):
            return 0
        return data.get("retry_in", 0)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class ObdDiagnosticTextSensor(ObdEntity, SensorEntity):
    """Expose ECU response and engine detection diagnostics."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:information-outline"

    def __init__(self, coordinator, key: str, name: str) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self._key)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success
