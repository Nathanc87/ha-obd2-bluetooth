"""Bluetooth Classic setup and selectable sensor options for Ranger OBD-II."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers import selector
from homeassistant.helpers.device_registry import format_mac

from .bluez import BluezClient, BluezError, FoundDevice
from .const import CONF_IDENTITY, DISCOVERY_SECONDS, DOMAIN, SENSOR_DEFAULT_INTERVALS
from .elm import ElmError, ElmLink
from .ford_pid_library import FORD_RANGER_PIDS
from .pids import PIDS

_LOGGER = logging.getLogger(__name__)

# All sensor keys are stable entity identifiers. Definitions may be added
# without changing the options flow or coordinator.
SENSOR_LABELS = {
    "adapter_voltage": "Adapter voltage",
    "engine_rpm": "Engine RPM",
    "ford_odometer": "Odometer (Ford)",
    "fuel_rate": "Fuel rate",
    "speed": "Vehicle speed",
    "coolant_temp": "Coolant temperature",
    "oil_temp": "Engine oil temperature",
    "intake_temp": "Intake air temperature",
    "ambient_temp": "Outside temperature",
    "fuel_level": "Fuel level",
    "engine_load": "Engine load",
    "throttle": "Throttle position",
    "intake_pressure": "Intake manifold pressure",
    "baro_pressure": "Barometric pressure",
    "maf": "Mass air flow",
    "ecu_voltage": "ECU voltage",
    "run_time": "Engine run time",
    "dtc_count": "Diagnostic trouble code count",
    "check_engine": "Check engine light",
    "transmission_temp": "Transmission temperature (Ford)",
    "transmission_gear": "Transmission gear (Ford)",
    "battery_soc": "Battery state of charge (Ford)",
    "alternator_current": "Alternator current (Ford)",
    "battery_current": "Battery current (Ford)",
    "dpf_soot": "DPF soot blockage (Ford)",
    "egt_11": "EGT 11 — post turbo (Ford)",
    "egt_12": "EGT 12 — pre DPF (Ford)",
    "egt_13": "EGT 13 — post DPF (Ford)",
    "sync3_gps_latitude": "SYNC 3 GPS latitude",
    "sync3_gps_longitude": "SYNC 3 GPS longitude",
    "sync3_gps_altitude": "SYNC 3 GPS altitude",
    "sync3_gps_speed": "SYNC 3 GPS speed",
    "sync3_gps_heading": "SYNC 3 GPS heading",
    "sync3_gps_fix": "SYNC 3 GPS fix status",
}

DEFAULT_ENABLED = [
    "adapter_voltage", "engine_rpm", "ford_odometer", "fuel_rate",
    "sync3_gps_latitude", "sync3_gps_longitude", "sync3_gps_altitude",
    "sync3_gps_speed", "sync3_gps_heading", "sync3_gps_fix",
]


class ObdBluetoothConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._devices: dict[str, FoundDevice] = {}
        self._address: str | None = None
        self._detail = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return await self._scan()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))

    async def _scan(self) -> ConfigFlowResult:
        client = BluezClient()
        try:
            await client.start()
            devices = await client.discover(DISCOVERY_SECONDS)
        except BluezError as err:
            _LOGGER.error("Bluetooth scan failed: %s", err)
            return self.async_abort(reason="bluez_unavailable", description_placeholders={"error": str(err)})
        finally:
            await client.stop()
        self._devices = {device.address: device for device in devices}
        return await self.async_step_select()

    async def async_step_select(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input.get(CONF_ADDRESS)
            if not address:
                return await self._scan()
            await self.async_set_unique_id(format_mac(address))
            self._abort_if_unique_id_configured()
            self._address = address
            return await self.async_step_pair()
        if not self._devices:
            return self.async_show_form(step_id="select", data_schema=vol.Schema({}), errors={"base": "none_found"})
        choices = {address: f"{device.name} ({address})" for address, device in self._devices.items()}
        return self.async_show_form(step_id="select", data_schema=vol.Schema({vol.Optional(CONF_ADDRESS): vol.In(choices)}))

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._address is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            client = BluezClient()
            stage = "pair"
            try:
                await client.start()
                await client.pair(self._address)
                stage = "connect"
                fd = await client.connect_spp(self._address)
                stage = "talk"
                link = ElmLink(fd)
                try:
                    await link.initialize()
                    identity = link.identity
                finally:
                    link.close()
                    await client.disconnect_spp(self._address)
            except (BluezError, ElmError) as err:
                self._detail = str(err)
                _LOGGER.warning("Adapter setup failed at %s: %s", stage, err)
                errors["base"] = {"pair": "pair_failed", "connect": "connect_failed", "talk": "no_response"}[stage]
            finally:
                await client.stop()
            if not errors:
                return self.async_create_entry(
                    title=f"OBD-II adapter ({self._address})",
                    data={CONF_ADDRESS: self._address, CONF_IDENTITY: identity},
                )
        return self.async_show_form(
            step_id="pair", data_schema=vol.Schema({}), errors=errors,
            description_placeholders={"address": self._address, "detail": self._detail or "-"},
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return ObdBluetoothOptionsFlow()


class ObdBluetoothOptionsFlow(OptionsFlow):
    """Configure which OBD sensors are created and polled."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_show_menu(
                step_id="init",
                menu_options=["sensors", "polling", "doors"],
            )
        return self.async_show_menu(
            step_id="init",
            menu_options=["sensors", "polling"],
        )

    async def async_step_sensors(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    **self.config_entry.options,
                    "enabled_sensors": [key for key in user_input["enabled_sensors"]
                                        if key in SENSOR_LABELS],
                },
            )

        current = [key for key in self.config_entry.options.get("enabled_sensors", DEFAULT_ENABLED)
                   if key in SENSOR_LABELS]
        options = [
            selector.SelectOptionDict(value=key, label=label)
            for key, label in SENSOR_LABELS.items()
        ]
        schema = vol.Schema({
            vol.Required("enabled_sensors", default=current): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options,
                    multiple=True,
                    mode=selector.SelectSelectorMode.LIST,
                )
            )
        })
        return self.async_show_form(step_id="sensors", data_schema=schema)

    async def async_step_doors(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="", data={**self.config_entry.options,
                                "experimental_focus_doors": user_input["experimental_focus_doors"]}
            )
        schema = vol.Schema({
            vol.Required("experimental_focus_doors",
                         default=self.config_entry.options.get("experimental_focus_doors", False)):
                selector.BooleanSelector()
        })
        return self.async_show_form(step_id="doors", data_schema=schema)

    async def async_step_polling(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            intervals = {
                key.removeprefix("interval_"): value
                for key, value in user_input.items()
            }
            return self.async_create_entry(
                title="",
                data={**self.config_entry.options, "poll_intervals": intervals},
            )

        current = self.config_entry.options.get("poll_intervals", {})
        schema_fields = {}
        interval_labels = {
            "engine_rpm_off": "Engine RPM — engine off",
            "engine_rpm_on": "Engine RPM — engine running",
            "adapter_voltage_off": "Adapter voltage — engine off",
            "adapter_voltage_on": "Adapter voltage — engine running",
            "sync3_gps": "SYNC 3 GPS (all GPS values)",
        }
        for key, label in interval_labels.items():
            default = current.get(key, SENSOR_DEFAULT_INTERVALS[key])
            schema_fields[vol.Required(f"interval_{key}", default=default)] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=300, step=1, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            )

        for key, label in SENSOR_LABELS.items():
            if key in {"engine_rpm", "adapter_voltage"} or key.startswith("sync3_gps_"):
                continue
            default = current.get(
                key,
                SENSOR_DEFAULT_INTERVALS.get(key, FORD_RANGER_PIDS.get(key, {}).get("interval", 5)),
            )
            schema_fields[vol.Required(f"interval_{key}", default=default)] = selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1, max=300, step=1, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            )
        return self.async_show_form(step_id="polling", data_schema=vol.Schema(schema_fields))
