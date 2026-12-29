"""Interrupteurs : « Réglage automatique » de la régulation ; pour un groupe,
« Une seule batterie à faible puissance » (Z7, v1.8.0)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ZendureConfigEntry
from .entity import ZendureEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ZendureConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    entities: list[SwitchEntity] = [ZendureAutoTuneSwitch(c)]
    if getattr(c, "is_group", False):
        entities.append(ZendureSingleBatterySwitch(c))
    async_add_entities(entities)


class ZendureAutoTuneSwitch(ZendureEntity, SwitchEntity, RestoreEntity):
    """Activé : la régulation s'adapte seule à l'installation. Désactivé : valeurs de « Configurer »."""

    _attr_translation_key = "auto_tune"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "auto_tune")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self.coordinator.regulator.auto = not (last is not None and last.state == STATE_OFF)

    @property
    def is_on(self) -> bool:
        return self.coordinator.regulator.auto

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.regulator.auto = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.regulator.auto = False
        self.async_write_ha_state()


class ZendureSingleBatterySwitch(ZendureEntity, SwitchEntity, RestoreEntity):
    """Z7 : à faible puissance, une seule batterie du groupe travaille (désactivé par défaut)."""

    _attr_translation_key = "single_battery_low_power"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "single_battery_low_power")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self.coordinator.single_low_power = last is not None and last.state == STATE_ON

    @property
    def is_on(self) -> bool:
        return self.coordinator.single_low_power

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        c = self.coordinator
        if not c.single_low_power or c.single_member is None:
            return None
        return {"active_battery": c.member_name(c.single_member)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.coordinator.single_low_power = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.coordinator.single_low_power = False
        self.coordinator.single_member = None
        self.async_write_ha_state()
