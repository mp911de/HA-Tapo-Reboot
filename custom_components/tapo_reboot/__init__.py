"""Reboot TP-Link devices that stopped answering state queries."""

import asyncio

from kasa import AuthenticationError, Device, DeviceConfig, KasaException
from kasa.device_factory import get_protocol
from kasa.protocols import SmartProtocol
import voluptuous as vol

from homeassistant.components.tplink.const import (
    CONF_AES_KEYS,
    CONF_CONNECTION_PARAMETERS,
    CONF_CREDENTIALS_HASH,
    DOMAIN as TPLINK_DOMAIN,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID, CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

DOMAIN = "tapo_reboot"
SERVICE_REBOOT = "reboot"
REBOOT_DELAY = 1
REAUTH_HINT = "Re-authenticate the device in the TP-Link Smart Home integration"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
SERVICE_SCHEMA = vol.Schema(
    {vol.Required(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string])}
)


def _tplink_entry(hass: HomeAssistant, device_id: str) -> ConfigEntry:
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        raise ServiceValidationError(f"Unknown device {device_id}")
    entry = hass.config_entries.async_get_entry(device.config_entry_id)
    if entry is None or entry.domain != TPLINK_DOMAIN:
        raise ServiceValidationError(f"Device {device_id} is not a TP-Link device")
    return entry


def _stored_protocol(entry: ConfigEntry) -> SmartProtocol:
    data = entry.data
    if not data.get(CONF_CREDENTIALS_HASH):
        raise HomeAssistantError(
            f"{entry.title} has no stored device authentication. {REAUTH_HINT}"
        )
    config = DeviceConfig(
        data[CONF_HOST],
        port_override=data.get(CONF_PORT),
        aes_keys=data.get(CONF_AES_KEYS),
        credentials_hash=data[CONF_CREDENTIALS_HASH],
        connection_type=Device.ConnectionParameters.from_dict(
            data[CONF_CONNECTION_PARAMETERS]
        ),
    )
    protocol = get_protocol(config)
    if type(protocol) is not SmartProtocol:
        raise HomeAssistantError(
            f"{entry.title} is not supported. It is not a Tapo SMART protocol device"
        )
    return protocol


async def _reboot(entry: ConfigEntry) -> None:
    try:
        protocol = _stored_protocol(entry)
        try:
            await protocol.query({"device_reboot": {"delay": REBOOT_DELAY}})
        finally:
            await protocol.close()
    except AuthenticationError as ex:
        raise HomeAssistantError(
            f"{entry.title} rejected the stored device authentication. {REAUTH_HINT}"
        ) from ex
    except KasaException as ex:
        raise HomeAssistantError(f"Reboot of {entry.title} failed: {ex}") from ex


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def reboot(call: ServiceCall) -> None:
        entries = dict.fromkeys(
            _tplink_entry(hass, device_id) for device_id in call.data[ATTR_DEVICE_ID]
        )
        results = await asyncio.gather(*map(_reboot, entries), return_exceptions=True)
        errors = [result for result in results if result is not None]
        for error in errors:
            if len(errors) == 1 or not isinstance(error, HomeAssistantError):
                raise error
        if errors:
            raise HomeAssistantError("\n".join(map(str, errors)))

    hass.services.async_register(DOMAIN, SERVICE_REBOOT, reboot, schema=SERVICE_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return True
