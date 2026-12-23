# Tapo Reboot

A Home Assistant integration that restarts TP-Link Tapo plugs that are stuck.

## What it does

Tapo plugs occasionally get stuck. The plug then answers state queries with error -1004, and its entities become unavailable in Home Assistant. The built-in Restart button for these devices is disabled by default, and it becomes unavailable at the same moment.

This integration adds one action, `tapo_reboot.reboot`, that still works in this state. The device restarts and returns after about 15 to 30 seconds.

It also adds one trigger, `tapo_reboot.unavailable`, that fires when a device stays unavailable.

## Requirements

- Home Assistant 2026.8.0 or later.
- The TP-Link Smart Home integration, with your device already set up in it.

## Installation

1. In HACS, add `https://github.com/mp911de/HA-Tapo-Reboot` as a custom repository of type Integration.
2. Install Tapo Reboot.
3. Restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and select **Tapo Reboot**.

There are no fields to fill in. The integration can be added once.

## Usage

### Restart one plug

Replace the entity id with your own.

```yaml
alias: Restart stuck plug
mode: parallel
triggers:
  - trigger: state
    entity_id: switch.my_plug
    to: unavailable
    for:
      minutes: 5
actions:
  - action: tapo_reboot.reboot
    data:
      device_id: "{{ device_id(trigger.entity_id) }}"
```

You list one entity for each plug, and the automation does not fire for a plug that is already unavailable when Home Assistant starts.

### Restart any stuck device

```yaml
alias: Restart stuck Tapo devices
mode: parallel
triggers:
  - trigger: tapo_reboot.unavailable
actions:
  - action: tapo_reboot.reboot
    data:
      device_id: "{{ trigger.device_id }}"
```

The trigger fires once for each device when all its entities have been unavailable for 5 minutes. This includes devices that are already unavailable when Home Assistant starts. Disabled entities are ignored. Devices behind a hub and the sockets of a power strip do not fire on their own.

A plug that stays off gets one restart attempt. It gets another one after it comes back and becomes unavailable again, or after Home Assistant restarts.

## Authentication

The integration reuses the authentication that the TP-Link Smart Home integration already stores for the device. It never asks for credentials.

## Limitations

- The integration depends on internals of the TP-Link Smart Home integration. A Home Assistant update can break it.
- Devices that use the AES protocol are not tested.

## License

This project is licensed under the [Apache License 2.0](LICENSE).
