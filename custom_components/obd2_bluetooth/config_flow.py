"""Config flow: scan, pair, and configure standard/custom OBD-II sensors."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers import selector

from .bluez import BluezClient, BluezError, FoundDevice
from .const import (
    CONF_ENGINE_RUNNING_ENTITY,
    CONF_IDENTITY,
    DEFAULT_SCAN_INTERVAL,
    DISCOVERY_SECONDS,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    SENSOR_DEFAULT_INTERVALS,
)
from .custom_pid import FormulaError, validate_custom_pid
from .ford_pid_library import FORD_RANGER_PIDS
from .elm import ElmError, ElmLink

_LOGGER = logging.getLogger(__name__)

_RFCOMM_HINTS = ("NotAvailable", "not available", "Protocol not supported",
                 "NotSupported")


class ObdBluetoothConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._devices: dict[str, FoundDevice] = {}
        self._address: str | None = None
        self._detail = ""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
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
            return self.async_abort(
                reason="bluez_unavailable", description_placeholders={"error": str(err)}
            )
        finally:
            await client.stop()
        self._devices = {d.address: d for d in devices}
        return await self.async_step_select()

    async def async_step_select(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input.get(CONF_ADDRESS)
            if not address:
                return await self._scan()
            await self.async_set_unique_id(format_mac(address))
            self._abort_if_unique_id_configured()
            self._address = address
            return await self.async_step_pair()

        if not self._devices:
            return self.async_show_form(
                step_id="select", data_schema=vol.Schema({}),
                errors={"base": "none_found"},
            )
        options = {
            a: f"{d.name} ({a}){' · paired' if d.paired else ''}"
            for a, d in self._devices.items()
        }
        return self.async_show_form(
            step_id="select",
            data_schema=vol.Schema({vol.Optional(CONF_ADDRESS): vol.In(options)}),
        )

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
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
                _LOGGER.warning("OBD adapter setup failed at %s: %s", stage, err)
                if stage == "connect" and any(h in str(err) for h in _RFCOMM_HINTS):
                    errors["base"] = "rfcomm_missing"
                else:
                    errors["base"] = {
                        "pair": "pair_failed",
                        "connect": "connect_failed",
                        "talk": "no_response",
                    }[stage]
            finally:
                await client.stop()

            if not errors:
                return self.async_create_entry(
                    title=f"OBD-II adapter ({self._address})",
                    data={CONF_ADDRESS: self._address, CONF_IDENTITY: identity},
                )

        return self.async_show_form(
            step_id="pair",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders={
                "address": self._address,
                "detail": self._detail or "-",
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return ObdOptionsFlow()


class ObdOptionsFlow(OptionsFlow):
    """Options menu for polling rates and custom PID definitions."""

    def __init__(self) -> None:
        self._pending_custom_pid: dict[str, Any] | None = None
        self._editing_id: str | None = None
        self._test_raw = ""
        self._test_value = ""
        self._test_error = ""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["sensor_intervals", "custom_pids", "ford_pid_library", "sync3_gps", "engine_running"],
        )

    async def async_step_engine_running(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Select an optional binary sensor that gates all OBD polling."""
        if user_input is not None:
            options = dict(self.config_entry.options)
            entity_id = user_input.get(CONF_ENGINE_RUNNING_ENTITY)
            if entity_id:
                options[CONF_ENGINE_RUNNING_ENTITY] = entity_id
            else:
                options.pop(CONF_ENGINE_RUNNING_ENTITY, None)
            return self.async_create_entry(title="", data=options)

        current = self.config_entry.options.get(CONF_ENGINE_RUNNING_ENTITY)
        schema: dict[Any, Any] = {
            vol.Optional(CONF_ENGINE_RUNNING_ENTITY, default=current): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="binary_sensor")
            )
        }
        return self.async_show_form(
            step_id="engine_running",
            data_schema=vol.Schema(schema),
        )

    async def async_step_sync3_gps(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            options = dict(self.config_entry.options)
            options["sync3_gps_enabled"] = user_input["enabled"]
            return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="sync3_gps",
            data_schema=vol.Schema({
                vol.Required(
                    "enabled",
                    default=self.config_entry.options.get("sync3_gps_enabled", False),
                ): bool
            }),
        )


    async def async_step_ford_pid_library(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow users to add selected Ford Ranger library PIDs."""
        enabled = set(self.config_entry.options.get("ford_pids_enabled", FORD_RANGER_PIDS))
        if user_input is not None:
            options = dict(self.config_entry.options)
            selected = [
                library_id for library_id in FORD_RANGER_PIDS
                if user_input.get(library_id, False)
            ]
            options["ford_pids_enabled"] = selected
            _LOGGER.info("Enabled Ford Ranger built-in sensors: %s", ", ".join(selected) or "none")
            return self.async_create_entry(title="", data=options)

        schema: dict[Any, Any] = {}
        for library_id in FORD_RANGER_PIDS:
            schema[vol.Optional(library_id, default=library_id in enabled)] = bool
        return self.async_show_form(
            step_id="ford_pid_library",
            data_schema=vol.Schema(schema),
        )

    async def async_step_sensor_intervals(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            options = dict(self.config_entry.options)
            options[CONF_SCAN_INTERVAL] = user_input[CONF_SCAN_INTERVAL]
            options["sensor_intervals"] = {
                key: user_input[f"interval_{key}"]
                for key in SENSOR_DEFAULT_INTERVALS
            }
            return self.async_create_entry(title="", data=options)

        current = self.config_entry.options.get("sensor_intervals", {})
        schema: dict[Any, Any] = {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=self.config_entry.options.get(
                    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                ),
            ): vol.All(vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL))
        }
        for key, default in SENSOR_DEFAULT_INTERVALS.items():
            schema[vol.Required(
                f"interval_{key}", default=current.get(key, default)
            )] = vol.All(vol.Coerce(int), vol.Range(min=1, max=300))
        return self.async_show_form(step_id="sensor_intervals", data_schema=vol.Schema(schema))

    async def async_step_custom_pids(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        menu = ["custom_pid_add"]
        if self.config_entry.options.get("custom_pids"):
            menu.extend(["custom_pid_edit", "custom_pid_remove"])
        return self.async_show_menu(step_id="custom_pids", menu_options=menu)

    def _pid_schema(self, item: dict[str, Any] | None = None) -> vol.Schema:
        item = item or {}
        return vol.Schema({
            vol.Required("name", default=item.get("name", "")): str,
            vol.Required("mode", default=item.get("mode", "22")): str,
            vol.Required("pid", default=item.get("pid", "")): str,
            vol.Optional("header", default=item.get("header", "")): str,
            vol.Required("response_bytes", default=item.get("response_bytes", 2)):
                vol.All(vol.Coerce(int), vol.Range(min=1, max=32)),
            vol.Required("formula", default=item.get("formula", "A")): str,
            vol.Optional("unit", default=item.get("unit", "")): str,
            vol.Required("interval", default=item.get("interval", 5)):
                vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
            vol.Optional("enabled", default=item.get("enabled", True)): bool,
        })

    async def async_step_custom_pid_add(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            try:
                self._pending_custom_pid = validate_custom_pid(user_input)
                existing = self.config_entry.options.get("custom_pids", [])
                if any(
                    item["id"] == self._pending_custom_pid["id"]
                    and item["id"] != self._editing_id
                    for item in existing
                ):
                    raise FormulaError("A custom sensor with this name already exists")
            except (FormulaError, ValueError, TypeError) as err:
                return self.async_show_form(
                    step_id="custom_pid_add",
                    data_schema=self._pid_schema(user_input),
                    errors={"base": "invalid_pid"},
                    description_placeholders={"error": str(err)},
                )

            self._test_raw = ""
            self._test_value = ""
            self._test_error = ""
            try:
                raw, value = await self.config_entry.runtime_data.async_test_custom_pid(
                    self._pending_custom_pid
                )
                self._test_raw = raw or "(empty response)"
                self._test_value = f"{value} {self._pending_custom_pid['unit']}".strip()
            except Exception as err:  # test failure should not prevent saving a valid definition
                self._test_error = str(err)
            return await self.async_step_custom_pid_test()

        existing = next((
            item for item in self.config_entry.options.get("custom_pids", [])
            if item["id"] == self._editing_id
        ), None)
        return self.async_show_form(
            step_id="custom_pid_add",
            data_schema=self._pid_schema(existing),
        )

    async def async_step_custom_pid_test(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            if user_input.get("save", True) and self._pending_custom_pid is not None:
                options = dict(self.config_entry.options)
                items = list(options.get("custom_pids", []))
                if self._editing_id:
                    items = [p for p in items if p["id"] != self._editing_id]
                items.append(self._pending_custom_pid)
                options["custom_pids"] = items
                return self.async_create_entry(title="", data=options)
            return await self.async_step_custom_pids()

        return self.async_show_form(
            step_id="custom_pid_test",
            data_schema=vol.Schema({vol.Required("save", default=True): bool}),
            description_placeholders={
                "raw": self._test_raw or "-",
                "value": self._test_value or "-",
                "error": self._test_error or "PID test succeeded",
            },
        )

    async def async_step_custom_pid_edit(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        items = self.config_entry.options.get("custom_pids", [])
        if user_input is not None:
            self._editing_id = user_input["pid_id"]
            return await self.async_step_custom_pid_add()
        choices = {p["id"]: p["name"] for p in items}
        return self.async_show_form(
            step_id="custom_pid_edit",
            data_schema=vol.Schema({vol.Required("pid_id"): vol.In(choices)}),
        )

    async def async_step_custom_pid_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        options = dict(self.config_entry.options)
        items = list(options.get("custom_pids", []))
        if user_input is not None:
            options["custom_pids"] = [
                p for p in items if p["id"] != user_input["pid_id"]
            ]
            return self.async_create_entry(title="", data=options)
        choices = {p["id"]: p["name"] for p in items}
        return self.async_show_form(
            step_id="custom_pid_remove",
            data_schema=vol.Schema({vol.Required("pid_id"): vol.In(choices)}),
        )
