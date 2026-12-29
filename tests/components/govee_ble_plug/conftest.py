"""Fixtures for the Govee BLE Plug tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components.bluetooth import DOMAIN as BLUETOOTH_DOMAIN
from homeassistant.components.govee_ble_plug.const import CONF_KEY, DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from . import ADDRESS, FIRMWARE, HARDWARE, KEY, NAME


@pytest.fixture(autouse=True)
async def mock_bluetooth(hass: HomeAssistant, enable_bluetooth: None) -> None:
    """Load Bluetooth on a mocked Bluetooth stack."""
    assert await async_setup_component(hass, BLUETOOTH_DOMAIN, {})
    await hass.async_block_till_done()


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a paired plug's config entry."""
    return MockConfigEntry(
        domain=DOMAIN, unique_id=ADDRESS, title=NAME, data={CONF_KEY: KEY.hex()}
    )


@pytest.fixture(autouse=True)
def mock_plug() -> Generator[MagicMock]:
    """Replace the library's H5082 class wherever the integration uses it."""
    plug = MagicMock()
    plug.pair = AsyncMock(return_value=KEY)
    plug.set_outlet = AsyncMock()
    plug.firmware_version = AsyncMock(return_value=FIRMWARE)
    plug.hardware_version = AsyncMock(return_value=HARDWARE)
    with (
        patch(
            "homeassistant.components.govee_ble_plug.config_flow.H5082",
            return_value=plug,
        ),
        patch(
            "homeassistant.components.govee_ble_plug.coordinator.H5082",
            return_value=plug,
        ),
    ):
        yield plug
