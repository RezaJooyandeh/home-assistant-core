"""Tests for setting up and unloading a plug."""

from unittest.mock import MagicMock

from govee_ble_plug import PlugTimeoutError
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from . import ADDRESS, FIRMWARE, HARDWARE, setup_integration


async def test_not_ready_without_device(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Setup waits until a connectable adapter has seen the plug."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass: HomeAssistant, mock_config_entry: MockConfigEntry) -> None:
    """A loaded entry unloads."""
    await setup_integration(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_device_versions(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The plug's firmware and hardware versions are added to its device."""
    await setup_integration(hass, mock_config_entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    device = device_registry.async_get_device_by_connection(
        (dr.CONNECTION_BLUETOOTH, ADDRESS), mock_config_entry.entry_id
    )
    assert device is not None
    assert (device.sw_version, device.hw_version) == (FIRMWARE, HARDWARE)


async def test_versions_unavailable(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_plug: MagicMock,
) -> None:
    """The plug loads without versions when they cannot be read."""
    mock_plug.firmware_version.side_effect = PlugTimeoutError("busy")
    await setup_integration(hass, mock_config_entry)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    device = device_registry.async_get_device_by_connection(
        (dr.CONNECTION_BLUETOOTH, ADDRESS), mock_config_entry.entry_id
    )
    assert device is not None
    assert device.sw_version is None
