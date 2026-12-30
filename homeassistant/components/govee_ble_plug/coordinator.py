"""Advertisement-driven state and outlet commands for one H5082."""

import asyncio
import logging
from typing import override

from bleak.backends.device import BLEDevice
from govee_ble_plug import H5082, H5082Outlet, decode_h5082_outlet_states

from homeassistant.components.bluetooth import (
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_clear_advertisement_history,
)
from homeassistant.components.bluetooth.passive_update_coordinator import (
    PassiveBluetoothDataUpdateCoordinator,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import H5082_LAYOUT

_LOGGER = logging.getLogger(__name__)

type GoveeBlePlugConfigEntry = ConfigEntry[GoveeBlePlugCoordinator]


class GoveeBlePlugCoordinator(PassiveBluetoothDataUpdateCoordinator):
    """Track outlet states from advertisements and send outlet commands."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: GoveeBlePlugConfigEntry,
        ble_device: BLEDevice,
        key: bytes,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            ble_device.address,
            BluetoothScanningMode.PASSIVE,
            connectable=True,
        )
        self.entry = entry
        self.states: dict[H5082Outlet, bool] = {}
        self._ble_device = ble_device
        self._key = key
        self._command_lock = asyncio.Lock()

    @callback
    @override
    def _async_handle_bluetooth_event(
        self, service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        """Update the device and, when reported, the outlet states."""
        self._ble_device = service_info.device
        if states := decode_h5082_outlet_states(
            service_info.advertisement, H5082_LAYOUT
        ):
            self.states = {
                H5082Outlet.LEFT: states.left,
                H5082Outlet.RIGHT: states.right,
            }
        super()._async_handle_bluetooth_event(service_info, change)

    async def async_set_outlet(self, outlet: H5082Outlet, on: bool) -> None:
        """Switch one outlet and assume the new state until the next report."""
        async with self._command_lock:
            await H5082(self._ble_device).set_outlet(outlet, on, self._key)
        self.states[outlet] = on
        # Identical advertisements are dropped, so a repeat of the previous
        # report could not otherwise replace the assumed state.
        async_clear_advertisement_history(self.hass, self.address)
        self.async_update_listeners()

    async def async_read_versions(self) -> tuple[str, str]:
        """Return the firmware and hardware versions; no key is needed."""
        async with self._command_lock:
            plug = H5082(self._ble_device)
            return await plug.firmware_version(), await plug.hardware_version()
