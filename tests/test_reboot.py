import base64

from kasa import (
    Credentials,
    DeviceConnectionParameters,
    DeviceEncryptionType,
    DeviceFamily,
)
from kasa.transports import KlapTransportV2
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tapo_reboot import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr

from .fake_klap import start

CREDENTIALS = Credentials("user@example.com", "secret")
AUTH_HASH = KlapTransportV2.generate_auth_hash(CREDENTIALS)
STORED_HASH = base64.b64encode(AUTH_HASH).decode()
OTHER_HASH = base64.b64encode(
    KlapTransportV2.generate_auth_hash(Credentials("other@example.com", "x"))
).decode()
KLAP = DeviceConnectionParameters(DeviceFamily.SmartTapoPlug, DeviceEncryptionType.Klap)
MAC = "aa:bb:cc:dd:ee:ff"
OTHER_MAC = "aa:bb:cc:dd:ee:00"


@pytest.fixture
async def plug(socket_enabled):
    fake = await start(AUTH_HASH)
    yield fake
    await fake.runner.cleanup()


def tplink_entry(
    hass: HomeAssistant,
    port: int,
    state: ConfigEntryState,
    *,
    title: str = "Plug",
    mac: str = MAC,
    **overrides,
):
    data = {
        "host": "127.0.0.1",
        "port": port,
        "alias": "Plug",
        "model": "P100",
        "credentials_hash": STORED_HASH,
        "connection_parameters": KLAP.to_dict(),
        "uses_http": True,
    } | overrides
    data = {key: value for key, value in data.items() if value is not None}
    entry = MockConfigEntry(
        domain="tplink", title=title, data=data, unique_id=mac, version=1, minor_version=5
    )
    entry.add_to_hass(hass)
    entry.mock_state(hass, state)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, mac)},
        identifiers={("tplink", mac)},
    )
    return entry, device


async def call(hass: HomeAssistant, device_id: str | list[str]) -> None:
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.services.async_call(DOMAIN, "reboot", {"device_id": device_id}, blocking=True)


@pytest.mark.parametrize(
    "state", [ConfigEntryState.LOADED, ConfigEntryState.SETUP_RETRY]
)
async def test_reboot_uses_stored_hash(hass: HomeAssistant, plug, state) -> None:
    _, device = tplink_entry(hass, plug.port, state)

    await call(hass, device.id)

    assert [request["method"] for request in plug.requests] == ["device_reboot"]
    assert plug.requests[0]["params"] == {"delay": 1}
    assert plug.paths == ["/app/handshake1", "/app/handshake2", "/app/request"]


async def test_rejected_hash_points_to_reauth(hass: HomeAssistant, plug) -> None:
    _, device = tplink_entry(
        hass, plug.port, ConfigEntryState.SETUP_RETRY, credentials_hash=OTHER_HASH
    )

    with pytest.raises(HomeAssistantError, match="Re-authenticate"):
        await call(hass, device.id)
    assert plug.requests == []


async def test_missing_hash_points_to_reauth(hass: HomeAssistant, plug) -> None:
    _, device = tplink_entry(
        hass, plug.port, ConfigEntryState.SETUP_RETRY, credentials_hash=None
    )

    with pytest.raises(HomeAssistantError, match="Re-authenticate"):
        await call(hass, device.id)
    assert plug.paths == []


async def test_unknown_device_raises(hass: HomeAssistant) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, "nope")


async def test_foreign_device_raises(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain="other")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("other", "x")}
    )

    with pytest.raises(ServiceValidationError):
        await call(hass, device.id)


async def test_unreachable_plug_raises(hass: HomeAssistant, socket_enabled) -> None:
    _, device = tplink_entry(hass, 9, ConfigEntryState.SETUP_RETRY)

    with pytest.raises(HomeAssistantError, match="failed"):
        await call(hass, device.id)


async def test_unreachable_plug_does_not_block_others(hass: HomeAssistant, plug) -> None:
    _, unreachable = tplink_entry(
        hass, 9, ConfigEntryState.SETUP_RETRY, title="Unreachable", mac=OTHER_MAC
    )
    _, reachable = tplink_entry(hass, plug.port, ConfigEntryState.SETUP_RETRY)

    with pytest.raises(HomeAssistantError, match="Unreachable"):
        await call(hass, [unreachable.id, reachable.id])
    assert [request["method"] for request in plug.requests] == ["device_reboot"]


async def test_several_failures_are_reported_together(
    hass: HomeAssistant, socket_enabled
) -> None:
    _, first = tplink_entry(hass, 9, ConfigEntryState.SETUP_RETRY, title="First")
    _, second = tplink_entry(
        hass, 9, ConfigEntryState.SETUP_RETRY, title="Second", mac=OTHER_MAC
    )

    with pytest.raises(HomeAssistantError) as raised:
        await call(hass, [first.id, second.id])
    assert "First" in str(raised.value)
    assert "Second" in str(raised.value)


async def test_devices_of_one_entry_reboot_once(hass: HomeAssistant, plug) -> None:
    entry, device = tplink_entry(hass, plug.port, ConfigEntryState.SETUP_RETRY)
    child = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("tplink", "CHILD")}
    )

    await call(hass, [device.id, child.id])

    assert [request["method"] for request in plug.requests] == ["device_reboot"]
