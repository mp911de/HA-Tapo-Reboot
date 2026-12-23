"""Trigger for TP-Link devices that stay unavailable."""

from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.components.tplink.const import DOMAIN as TPLINK_DOMAIN
from homeassistant.const import (
    ATTR_DEVICE_ID,
    CONF_FOR,
    CONF_OPTIONS,
    EVENT_STATE_CHANGED,
    STATE_UNAVAILABLE,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.trigger import Trigger, TriggerActionRunner, TriggerConfig
from homeassistant.helpers.typing import ConfigType

_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_OPTIONS, default=dict): {
            vol.Optional(
                CONF_FOR, default=timedelta(minutes=5)
            ): cv.positive_time_period
        }
    }
)


class UnavailableTrigger(Trigger):
    @classmethod
    async def async_validate_config(
        cls, hass: HomeAssistant, config: ConfigType
    ) -> ConfigType:
        return _SCHEMA(config)

    def __init__(self, hass: HomeAssistant, config: TriggerConfig) -> None:
        super().__init__(hass, config)
        self._for: timedelta = config.options[CONF_FOR]

    async def async_attach_runner(
        self, run_action: TriggerActionRunner, did_not_trigger: Any = None
    ) -> CALLBACK_TYPE:
        hass = self._hass
        entities = er.async_get(hass)
        devices = dr.async_get(hass)
        timers: dict[str, CALLBACK_TYPE] = {}

        def check(entity_id: str) -> None:
            entity = entities.async_get(entity_id)
            if entity is None or entity.platform != TPLINK_DOMAIN:
                return
            device = devices.async_get(entity.device_id or "")
            if device is None or device.via_device_id:
                return

            states = {
                state.state
                for sibling in er.async_entries_for_device(entities, device.id)
                if (state := hass.states.get(sibling.entity_id))
            }
            if states != {STATE_UNAVAILABLE}:
                if cancel := timers.pop(device.id, None):
                    cancel()
                return
            if device.id in timers:
                return

            @callback
            def fire(_: Any) -> None:
                run_action(
                    {ATTR_DEVICE_ID: device.id, CONF_FOR: self._for},
                    f"{device.name_by_user or device.name} unavailable",
                )

            timers[device.id] = async_call_later(hass, self._for, fire)

        @callback
        def state_changed(event: Event) -> None:
            check(event.data["entity_id"])

        unsubscribe = hass.bus.async_listen(EVENT_STATE_CHANGED, state_changed)
        for entity_id in hass.states.async_entity_ids():
            check(entity_id)

        @callback
        def detach() -> None:
            unsubscribe()
            for cancel in timers.values():
                cancel()

        return detach


async def async_get_triggers(hass: HomeAssistant) -> dict[str, type[Trigger]]:
    return {"unavailable": UnavailableTrigger}
