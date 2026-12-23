from custom_components.tapo_reboot import DOMAIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType


async def add_integration(hass: HomeAssistant):
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "user"
    assert form["data_schema"] is None
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    await hass.async_block_till_done()
    return result


async def test_user_flow_creates_empty_entry_and_registers_action(hass: HomeAssistant) -> None:
    assert not hass.services.has_service(DOMAIN, "reboot")

    result = await add_integration(hass)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Tapo Reboot"
    assert result["data"] == {}
    assert result["options"] == {}
    assert result["result"].state is ConfigEntryState.LOADED
    assert hass.services.has_service(DOMAIN, "reboot")


async def test_second_flow_aborts(hass: HomeAssistant) -> None:
    await add_integration(hass)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
