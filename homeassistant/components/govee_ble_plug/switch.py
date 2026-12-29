"""Switch entities for the two H5082 outlets."""

from typing import Any, override

from govee_ble_plug import AuthenticationError, GoveePlugError, H5082Outlet

from homeassistant.components.bluetooth.passive_update_coordinator import (
    PassiveBluetoothCoordinatorEntity,
)
from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import GoveeBlePlugConfigEntry, GoveeBlePlugCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoveeBlePlugConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one switch per outlet."""
    async_add_entities(
        GoveeBlePlugOutlet(entry.runtime_data, outlet) for outlet in H5082Outlet
    )


class GoveeBlePlugOutlet(
    PassiveBluetoothCoordinatorEntity[GoveeBlePlugCoordinator], SwitchEntity
):
    """One outlet of an H5082."""

    _attr_has_entity_name = True
    _attr_device_class = SwitchDeviceClass.OUTLET

    def __init__(
        self, coordinator: GoveeBlePlugCoordinator, outlet: H5082Outlet
    ) -> None:
        """Initialize the outlet."""
        super().__init__(coordinator)
        self._outlet = outlet
        self._attr_translation_key = outlet.value
        self._attr_unique_id = f"{coordinator.address}-{outlet.value}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            manufacturer="Govee",
            model="H5082",
        )

    @property
    @override
    def is_on(self) -> bool | None:
        """Return the last reported or commanded state."""
        return self.coordinator.states.get(self._outlet)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the outlet on."""
        await self._async_set(True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the outlet off."""
        await self._async_set(False)

    async def _async_set(self, on: bool) -> None:
        try:
            await self.coordinator.async_set_outlet(self._outlet, on)
        except AuthenticationError as err:
            self.coordinator.entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="authentication_failed"
            ) from err
        except GoveePlugError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
            ) from err
