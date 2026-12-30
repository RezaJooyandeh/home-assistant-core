"""Tests for the pairing config flow."""

from unittest.mock import MagicMock, patch

from govee_ble_plug import PlugConnectionError, PlugTimeoutError, ProtocolError
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components.govee_ble_plug.const import CONF_KEY, DOMAIN
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from . import ADDRESS, KEY, NAME, inject, service_info

OTHER_MODEL = "ihoment_H5080_0001"


async def _finish_pairing(hass: HomeAssistant, flow_id: str) -> dict:
    """Let the pairing task run and follow the flow to its next step."""
    await hass.async_block_till_done()
    return await hass.config_entries.flow.async_configure(flow_id)


async def _discover(hass: HomeAssistant) -> dict:
    """Start the flow a Bluetooth discovery of the plug starts."""
    # Another model's name makes the address connectable without the manifest
    # matcher starting a second flow.
    await inject(hass, service_info(name=OTHER_MODEL))
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info()
    )


async def test_bluetooth_discovery_pairs(hass: HomeAssistant) -> None:
    """A discovered plug is confirmed, paired and stored with its key."""
    result = await _discover(hass)
    assert result["step_id"] == "bluetooth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["progress_action"] == "press_button"

    result = await _finish_pairing(hass, result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME
    assert result["data"] == {CONF_KEY: KEY.hex()}
    assert result["result"].unique_id == ADDRESS


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        pytest.param(PlugTimeoutError("no press"), "pairing_timeout", id="timeout"),
        pytest.param(PlugConnectionError("gone"), "cannot_connect", id="connection"),
        pytest.param(ProtocolError("bad key"), "pairing_failed", id="protocol"),
        pytest.param(RuntimeError("boom"), "unknown", id="unexpected"),
    ],
)
async def test_pairing_failure_can_retry(
    hass: HomeAssistant, mock_plug: MagicMock, error: Exception, reason: str
) -> None:
    """A failed pairing shows why and pairs on the next attempt."""
    mock_plug.pair.side_effect = [error, KEY]
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "pair_failed"
    assert result["errors"] == {"base": reason}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_KEY: KEY.hex()}


async def test_unreachable_plug_cannot_connect(
    hass: HomeAssistant, mock_plug: MagicMock
) -> None:
    """Without a connectable device the flow reports cannot_connect."""
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    with patch(
        "homeassistant.components.govee_ble_plug.config_flow.async_ble_device_from_address",
        return_value=None,
    ):
        result = await _finish_pairing(hass, result["flow_id"])
    assert result["errors"] == {"base": "cannot_connect"}
    mock_plug.pair.assert_not_called()

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_bluetooth_rejects_other_devices(hass: HomeAssistant) -> None:
    """A name that is not an H5082 is not set up."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_BLUETOOTH},
        data=service_info(name=OTHER_MODEL),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_supported"


async def test_bluetooth_already_configured(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """A plug that already has an entry is not offered again."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info()
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_picks_discovered_plug(
    hass: HomeAssistant, mock_plug: MagicMock
) -> None:
    """The user step lists discovered plugs and pairs the chosen one after a retry."""
    mock_plug.pair.side_effect = [PlugTimeoutError("no press"), KEY]
    await inject(hass, service_info())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["step_id"] == "pair_failed"
    assert result["errors"] == {"base": "pairing_timeout"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_KEY: KEY.hex()}
    assert result["result"].unique_id == ADDRESS


async def test_user_without_plugs(hass: HomeAssistant) -> None:
    """The user step aborts when no H5082 has been seen."""
    await inject(hass, service_info(name=OTHER_MODEL))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_reauth_stores_new_key(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_plug: MagicMock
) -> None:
    """Reauthentication pairs again after a retry and replaces the stored key."""
    mock_plug.pair.side_effect = [PlugTimeoutError("no press"), KEY]
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, data={CONF_KEY: "00" * 16}
    )
    await inject(hass, service_info())
    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["step_id"] == "pair_failed"
    assert result["errors"] == {"base": "pairing_timeout"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    result = await _finish_pairing(hass, result["flow_id"])
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data == {CONF_KEY: KEY.hex()}
