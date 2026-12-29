"""Config flow that pairs a Govee BLE plug."""

import asyncio
from collections.abc import Mapping
import logging
from typing import TYPE_CHECKING, Any, override

from govee_ble_plug import (
    H5082,
    GoveePlugError,
    PlugConnectionError,
    PlugModel,
    PlugTimeoutError,
    detect_model,
)
import probatio

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_ble_device_from_address,
    async_discovered_service_info,
)
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import CONF_KEY, DOMAIN

_LOGGER = logging.getLogger(__name__)

PAIRING_TIMEOUT = 60


class GoveeBlePlugConfigFlow(ConfigFlow, domain=DOMAIN):
    """Discover a plug and pair it."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._name = ""
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}
        self._pair_task: asyncio.Task[bytes] | None = None
        self._pair_error = ""
        self._key = b""

    @override
    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a plug found by Bluetooth discovery."""
        if detect_model(discovery_info.advertisement) is not PlugModel.H5082:
            return self.async_abort(reason="not_supported")
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._name = discovery_info.name
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm before contacting the plug."""
        if user_input is not None:
            return await self.async_step_pair()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": self._name},
        )

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one of the discovered plugs."""
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            self._name = self._discovered[address].name
            return await self.async_step_pair()

        configured = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass):
            if (
                info.address not in configured
                and detect_model(info.advertisement) is PlugModel.H5082
            ):
                self._discovered[info.address] = info
        if not self._discovered:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ADDRESS): probatio.In(
                        {
                            address: f"{info.name} ({address})"
                            for address, info in self._discovered.items()
                        }
                    )
                }
            ),
        )

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Request a key while the user presses a button on the plug."""
        if self._pair_task is None:
            # Not eager: a task that fails at once would skip the progress step
            # and pair_failed would retry it in a loop.
            self._pair_task = self.hass.async_create_task(
                self._async_pair(), eager_start=False
            )
        if not self._pair_task.done():
            return self.async_show_progress(
                step_id="pair",
                progress_action="press_button",
                description_placeholders={"name": self._name},
                progress_task=self._pair_task,
            )
        try:
            key = self._pair_task.result()
        except PlugTimeoutError:
            self._pair_error = "pairing_timeout"
        except PlugConnectionError:
            self._pair_error = "cannot_connect"
        except GoveePlugError:
            self._pair_error = "pairing_failed"
        except Exception:
            _LOGGER.exception("Unexpected error while pairing")
            self._pair_error = "unknown"
        else:
            self._key = key
            return self.async_show_progress_done(next_step_id="finish")
        finally:
            self._pair_task = None
        return self.async_show_progress_done(next_step_id="pair_failed")

    async def async_step_pair_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Explain why pairing failed and offer to try again."""
        if user_input is not None:
            return await self.async_step_pair()
        return self.async_show_form(
            step_id="pair_failed",
            errors={"base": self._pair_error},
            description_placeholders={"name": self._name},
        )

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Store the key in a new entry, or in the entry being reauthenticated."""
        data = {CONF_KEY: self._key.hex()}
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data_updates=data
            )
        return self.async_create_entry(title=self._name, data=data)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Pair again after the plug rejected the stored key."""
        entry = self._get_reauth_entry()
        await self.async_set_unique_id(entry.unique_id, raise_on_progress=False)
        self._name = entry.title
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm before contacting the plug."""
        if user_input is not None:
            return await self.async_step_pair()
        return self.async_show_form(
            step_id="reauth_confirm", description_placeholders={"name": self._name}
        )

    async def _async_pair(self) -> bytes:
        if TYPE_CHECKING:
            assert self.unique_id is not None
        ble_device = async_ble_device_from_address(
            self.hass, self.unique_id, connectable=True
        )
        if ble_device is None:
            raise PlugConnectionError("The plug is not reachable")
        return await H5082(ble_device, pairing_timeout=PAIRING_TIMEOUT).pair()
