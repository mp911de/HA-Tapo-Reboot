import asyncio
from datetime import timedelta
from pathlib import Path
import re

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.components import automation
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import parse_yaml

README = Path(__file__).parent.parent / "README.md"
SIMPLE, ADVANCED = map(
    parse_yaml, re.findall(r"```yaml\n(.*?)```", README.read_text(), re.DOTALL)
)


class Home:
    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass = hass
        self.freezer = freezer
        self.reboots: list[str] = []
        hass.services.async_register("tapo_reboot", "reboot", self._reboot)

    async def _reboot(self, call: ServiceCall) -> None:
        self.reboots.append(call.data["device_id"])
        await asyncio.sleep(0)

    def device(
        self,
        name: str,
        *,
        entities: int = 3,
        disabled: int = 0,
        via: dr.DeviceEntry | None = None,
    ) -> tuple[dr.DeviceEntry, list[str]]:
        if via:
            entry = self.hass.config_entries.async_get_entry(via.config_entry_id)
        else:
            entry = MockConfigEntry(domain="tplink")
            entry.add_to_hass(self.hass)
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("tplink", name)},
            name=name,
            **({"via_device_id": via.id} if via else {}),
        )
        entity_ids = [
            er.async_get(self.hass)
            .async_get_or_create(
                "switch",
                "tplink",
                f"{name}_{index}",
                suggested_object_id=f"{name}_{index}" if index else name,
                config_entry=entry,
                device_id=device.id,
                disabled_by=None if index < entities else er.RegistryEntryDisabler.USER,
            )
            .entity_id
            for index in range(entities + disabled)
        ][:entities]
        self.set(entity_ids, "on")
        return device, entity_ids

    def set(self, entity_ids: list[str], state: str, **attributes) -> None:
        for entity_id in entity_ids:
            self.hass.states.async_set(entity_id, state, attributes)

    async def automate(self, config: dict) -> None:
        assert await async_setup_component(
            self.hass, automation.DOMAIN, {automation.DOMAIN: config}
        )
        await self.hass.async_block_till_done()
        assert self.hass.states.async_all("automation")[0].state == "on"

    async def advance(self, seconds: int) -> None:
        self.freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(self.hass)
        await self.hass.async_block_till_done()


@pytest.fixture
def home(hass: HomeAssistant, freezer) -> Home:
    return Home(hass, freezer)


async def test_each_device_fires_after_its_own_hold(home: Home) -> None:
    first, first_entities = home.device("first")
    second, second_entities = home.device("second")
    await home.automate(ADVANCED)

    home.set(first_entities, "unavailable")
    await home.advance(10)
    home.set(second_entities, "unavailable")
    await home.advance(289)
    assert home.reboots == []
    await home.advance(2)
    assert home.reboots == [first.id]
    await home.advance(10)
    assert home.reboots == [first.id, second.id]


async def test_devices_at_the_same_moment_run_in_parallel(home: Home) -> None:
    first, first_entities = home.device("first")
    second, second_entities = home.device("second")
    await home.automate(ADVANCED)

    home.set(first_entities + second_entities, "unavailable")
    await home.advance(301)

    assert sorted(home.reboots) == sorted([first.id, second.id])


async def test_recovery_restarts_the_hold(home: Home) -> None:
    device, entities = home.device("plug")
    await home.automate(ADVANCED)

    home.set(entities, "unavailable")
    await home.advance(120)
    home.set(entities[:1], "on")
    await home.advance(600)
    assert home.reboots == []

    home.set(entities[:1], "unavailable")
    await home.advance(301)
    assert home.reboots == [device.id]


async def test_one_of_three_entities_does_not_fire(home: Home) -> None:
    _, entities = home.device("plug")
    await home.automate(ADVANCED)

    home.set(entities[:1], "unavailable")
    await home.advance(600)

    assert home.reboots == []


async def test_child_behind_hub_does_not_fire(home: Home) -> None:
    hub, _ = home.device("hub")
    _, sensor_entities = home.device("sensor", via=hub)
    await home.automate(ADVANCED)

    home.set(sensor_entities, "unavailable")
    await home.advance(600)

    assert home.reboots == []


async def test_power_strip_fires_once_for_the_parent(home: Home) -> None:
    strip, entities = home.device("strip")
    for name in ("socket1", "socket2"):
        entities += home.device(name, via=strip)[1]
    await home.automate(ADVANCED)

    home.set(entities, "unavailable")
    await home.advance(600)

    assert home.reboots == [strip.id]


async def test_already_unavailable_fires_after_the_hold(home: Home) -> None:
    device, entities = home.device("plug")
    home.set(entities, "unavailable")
    await home.automate(ADVANCED)

    await home.advance(299)
    assert home.reboots == []
    await home.advance(2)
    assert home.reboots == [device.id]


async def test_staying_unavailable_fires_once(home: Home) -> None:
    device, entities = home.device("plug")
    await home.automate(ADVANCED)

    home.set(entities, "unavailable")
    for hour in range(3):
        await home.advance(3600)
        home.set(entities, "unavailable", hour=hour)

    assert home.reboots == [device.id]


async def test_disabled_entities_are_ignored(home: Home) -> None:
    device, entities = home.device("plug", disabled=2)
    await home.automate(ADVANCED)

    home.set(entities, "unavailable")
    await home.advance(301)

    assert home.reboots == [device.id]


async def test_for_option_changes_the_hold(home: Home) -> None:
    device, entities = home.device("plug")
    trigger = {"trigger": "tapo_reboot.unavailable", "options": {"for": {"minutes": 10}}}
    await home.automate(ADVANCED | {"triggers": [trigger]})

    home.set(entities, "unavailable")
    await home.advance(599)
    assert home.reboots == []
    await home.advance(2)
    assert home.reboots == [device.id]


async def test_simple_automation_fires_for_its_entity(home: Home) -> None:
    device, entities = home.device("my_plug", entities=1)
    await home.automate(SIMPLE)

    home.set(entities, "unavailable")
    await home.advance(299)
    assert home.reboots == []
    await home.advance(2)
    assert home.reboots == [device.id]


async def test_simple_automation_skips_already_unavailable(home: Home) -> None:
    _, entities = home.device("my_plug", entities=1)
    home.set(entities, "unavailable")
    await home.automate(SIMPLE)

    await home.advance(600)

    assert home.reboots == []
