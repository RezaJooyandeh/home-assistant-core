"""Constants for the Govee BLE Plug integration."""

from govee_ble_plug import H5082AdvertisementLayout

DOMAIN = "govee_ble_plug"
CONF_KEY = "key"

# Verified on H5082 firmware 1.00.12.
H5082_LAYOUT = H5082AdvertisementLayout(manufacturer_id=0x8802, payload_length=5)
