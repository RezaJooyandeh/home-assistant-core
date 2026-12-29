"""Tests for the Govee BLE Plug integration."""

from bluetooth_data_tools import monotonic_time_coarse
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.bluetooth import (
    generate_advertisement_data,
    generate_ble_device,
    inject_bluetooth_service_info_bleak,
)

from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.core import HomeAssistant

ADDRESS = "02:00:00:00:00:01"
NAME = "ihoment_H5082_0001"
KEY = bytes(range(16))
FIRMWARE = "9.99.01"
HARDWARE = "9.99.02"


def service_info(
    *, name: str = NAME, flags: int | None = None
) -> BluetoothServiceInfoBleak:
    """Build an H5082 advertisement; flags bit 0x02 is left, 0x01 right."""
    manufacturer_data = {} if flags is None else {0x8802: bytes([0xEC, 0, 1, 1, flags])}
    return BluetoothServiceInfoBleak(
        name=name,
        address=ADDRESS,
        rssi=-60,
        manufacturer_data=manufacturer_data,
        service_data={},
        service_uuids=[],
        source="local",
        device=generate_ble_device(address=ADDRESS, name=name),
        advertisement=generate_advertisement_data(
            local_name=name, manufacturer_data=manufacturer_data
        ),
        connectable=True,
        time=monotonic_time_coarse(),
        tx_power=None,
    )


async def inject(hass: HomeAssistant, info: BluetoothServiceInfoBleak) -> None:
    """Deliver an advertisement from a connectable local adapter."""
    inject_bluetooth_service_info_bleak(hass, info)
    await hass.async_block_till_done()


async def setup_integration(
    hass: HomeAssistant, entry: MockConfigEntry, flags: int | None = None
) -> None:
    """Advertise the plug, then set up its entry."""
    await inject(hass, service_info(flags=flags))
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
