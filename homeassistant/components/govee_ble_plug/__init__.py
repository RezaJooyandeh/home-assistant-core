"""The Govee BLE Plug integration."""

import logging
from typing import TYPE_CHECKING

from govee_ble_plug import GoveePlugError

from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from .const import CONF_KEY, DOMAIN
from .coordinator import GoveeBlePlugConfigEntry, GoveeBlePlugCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SWITCH]


async def async_setup_entry(
    hass: HomeAssistant, entry: GoveeBlePlugConfigEntry
) -> None:
    """Set up a paired plug."""
    address = entry.unique_id
    if TYPE_CHECKING:
        assert address is not None
    ble_device = async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="device_not_found",
            translation_placeholders={"address": address},
        )
    coordinator = GoveeBlePlugCoordinator(
        hass, entry, ble_device, bytes.fromhex(entry.data[CONF_KEY])
    )
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(coordinator.async_start())
    entry.async_create_background_task(
        hass, _async_record_versions(hass, entry), "govee_ble_plug versions"
    )


async def async_unload_entry(
    hass: HomeAssistant, entry: GoveeBlePlugConfigEntry
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def _async_record_versions(
    hass: HomeAssistant, entry: GoveeBlePlugConfigEntry
) -> None:
    """Add the plug's versions to its device; the plug works without them."""
    coordinator = entry.runtime_data
    try:
        firmware, hardware = await coordinator.async_read_versions()
    except GoveePlugError as err:
        _LOGGER.debug("Could not read versions from %s: %s", entry.title, err)
        return
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_BLUETOOTH, coordinator.address)},
        sw_version=firmware,
        hw_version=hardware,
    )
