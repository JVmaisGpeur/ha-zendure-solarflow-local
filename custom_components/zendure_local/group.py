"""Groupe de batteries : un seul régulateur au compteur, consigne répartie entre 2 à 4 batteries.

Le hub expose la même interface qu'une batterie (ZendureCoordinator) pour le régulateur :
feasible, async_set_power, battery_ac_power, fresh_since, set_fast_polling, …
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import dispatch as dsp
from .const import (
    CONF_CIRCUIT_A_CHARGE_LIMIT,
    CONF_CIRCUIT_A_LIMIT,
    CONF_CIRCUIT_A_MEMBERS,
    CONF_CIRCUIT_B_CHARGE_LIMIT,
    CONF_CIRCUIT_B_LIMIT,
    CONF_CIRCUIT_B_MEMBERS,
    CONF_ENTRY_TYPE,
    CONF_MEMBERS,
    CONF_PRIORITY,
    DEFAULT_STRATEGY,
    DOMAIN,
    ENTRY_TYPE_GROUP,
    MODE_GROUP,
    SIGNAL_BATTERY_UPDATE,
    STATE_SOC_MAX,
    STATE_SOC_MIN,
    STATE_TARGET_REACHED,
)

_LOGGER = logging.getLogger(__name__)

REDISPATCH_TOLERANCE = 50  # W : écart entre la part prévue et la consigne d'un membre
STARTUP_GRACE = 90  # s : pas d'alerte pendant le démarrage (les batteries se chargent)
# Z7 (v1.8.0) : une seule batterie pour les petites puissances
# v1.10.0 : seuils et choix de la batterie comme l'intégration officielle Zendure-HA
SINGLE_ON_SHARE = 0.15  # une seule batterie si chacune travaillait sous 15 % de sa puissance maximale
SINGLE_OFF_SHARE = 0.5  # toutes à partir de 50 % de la puissance maximale d'une batterie
SINGLE_SOC_GAP = 3.0  # points : au-delà, l'autre batterie prend la place
SINGLE_GAP_S = 150.0  # s minimum entre deux changements (sauf puissance hors de portée d'une seule)


def group_members(entry: ConfigEntry) -> list[str]:
    return list(entry.options.get(CONF_MEMBERS) or entry.data.get(CONF_MEMBERS) or [])


def find_group_entry(hass: HomeAssistant, battery_entry_id: str) -> ConfigEntry | None:
    """Le groupe dont une batterie fait partie (une batterie n'appartient qu'à un groupe)."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_GROUP and battery_entry_id in group_members(entry):
            return entry
    return None


def member_coordinator(hass: HomeAssistant, entry_id: str):
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return None
    coord = getattr(entry, "runtime_data", None)
    return coord if coord is not None and not getattr(coord, "is_group", False) else None


class ZendureGroupHub:
    """Cible de régulation pour un groupe de batteries."""

    is_group = True

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.config_entry = entry
        self.power_setpoint: float = 0
        self._setting = 0  # commandes de répartition en cours
        self.regulator = None
        self.strategy: str = DEFAULT_STRATEGY
        self._listeners: list[Callable[[], None]] = []
        self._fast: timedelta | None = None
        self._unsub_signal: Callable[[], None] | None = None
        self._started = time.monotonic()
        self._redispatch_lock = asyncio.Lock()
        self._last_redispatch = 0.0
        self._issues: set[str] = set()
        # v1.8.0 : réserve d'écrêtage (points de SOC) et parts minimales par phase,
        # posées par le régulateur du groupe avant chaque commande
        self.discharge_reserve: float = 0.0
        self.part_floors: dict[str, float] | None = None
        # Z7 : une seule batterie à faible puissance (interrupteur du groupe)
        self.single_low_power = False
        self.single_member: str | None = None
        self._single_sign = 0
        self._single_switch = -1e9

    # ------------------------------------------------------------ cycle de vie
    def start(self) -> None:
        self._unsub_signal = async_dispatcher_connect(self.hass, SIGNAL_BATTERY_UPDATE, self._on_member_update)

    def shutdown(self) -> None:
        if self._unsub_signal:
            self._unsub_signal()
        for issue in list(self._issues):
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        self._issues.clear()
        for c in self._coordinators().values():
            c.set_fast_polling(None)

    @property
    def name(self) -> str:
        return self.config_entry.title

    @property
    def member_ids(self) -> list[str]:
        return group_members(self.config_entry)

    def member_name(self, entry_id: str) -> str:
        entry = self.hass.config_entries.async_get_entry(entry_id)
        return entry.title if entry else entry_id

    def _coordinators(self) -> dict[str, Any]:
        out = {}
        for eid in self.member_ids:
            c = member_coordinator(self.hass, eid)
            if c is not None:
                out[eid] = c
        return out

    def is_active(self, c) -> bool:
        """G8 : une batterie injoignable, en défaut ou sortie du pilotage quitte la répartition."""
        return (
            c is not None
            and c.available
            and not c.in_fault
            and c.regulator is not None
            and c.regulator.mode == MODE_GROUP
        )

    def active(self) -> dict[str, Any]:
        return {eid: c for eid, c in self._coordinators().items() if self.is_active(c)}

    def calibrating_members(self) -> list[str]:
        """Noms des batteries du groupe qui calibrent leur SOC."""
        return [self.member_name(eid) for eid, c in self._coordinators().items() if c.calibrating]

    @property
    def degraded(self) -> bool:
        return len(self.active()) < len(self.member_ids)

    # ------------------------------------------------------------ écouteurs (comme un coordinateur)
    def async_add_listener(self, cb: Callable[[], None], context: Any = None) -> Callable[[], None]:
        self._listeners.append(cb)

        def remove() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return remove

    def async_update_listeners(self) -> None:
        for cb in list(self._listeners):
            cb()

    @callback
    def _on_member_update(self, entry_id: str) -> None:
        if entry_id not in self.member_ids:
            return
        c = member_coordinator(self.hass, entry_id)
        if c is not None and self._fast is not None and c.update_interval != self._fast:
            c.set_fast_polling(self._fast)  # batterie rechargée entre-temps
        self._update_issues()
        self.async_update_listeners()
        self._maybe_redispatch()

    # ------------------------------------------------------------ alertes Réparations (G4, G8)
    def _update_issues(self) -> None:
        if time.monotonic() - self._started < STARTUP_GRACE:
            return
        wanted: dict[str, tuple[str, dict[str, str]]] = {}
        coords = self._coordinators()
        for eid in self.member_ids:
            c = coords.get(eid)
            placeholders = {"group": self.name, "battery": self.member_name(eid)}
            if c is not None and c.available and c.regulator is not None and c.regulator.mode != MODE_GROUP:
                wanted[f"left_{self.config_entry.entry_id}_{eid}"] = ("member_left_group", placeholders)
            elif not self.is_active(c):
                wanted[f"unavailable_{self.config_entry.entry_id}_{eid}"] = ("member_unavailable", placeholders)
        for issue_id, (key, ph) in wanted.items():
            if issue_id not in self._issues:
                ir.async_create_issue(
                    self.hass, DOMAIN, issue_id, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key=key, translation_placeholders=ph,
                )
                self._issues.add(issue_id)
        for issue_id in list(self._issues - set(wanted)):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            self._issues.discard(issue_id)

    # ------------------------------------------------------------ valeurs agrégées
    @property
    def available(self) -> bool:
        return bool(self.active())

    @property
    def last_update_success(self) -> bool:
        return self.available

    @property
    def soc(self) -> float | None:
        """SOC global, pondéré par la capacité de chaque batterie."""
        num = den = 0.0
        for c in self.active().values():
            if c.soc is None:
                continue
            w = c.usable_capacity or 1.0
            num += c.soc * w
            den += w
        return round(num / den, 1) if den else None

    def _sum(self, attr: str) -> float | None:
        values = [getattr(c, attr) for c in self.active().values()]
        values = [v for v in values if v is not None]
        return round(sum(values), 3) if values else None

    @property
    def usable_capacity(self) -> float | None:
        return self._sum("usable_capacity")

    @property
    def available_energy(self) -> float | None:
        return self._sum("available_energy")

    @property
    def missing_energy(self) -> float | None:
        return self._sum("missing_energy")

    @property
    def battery_power(self) -> float | None:
        return self._sum("battery_power")

    @property
    def battery_ac_power(self) -> float | None:
        return self._sum("battery_ac_power")

    @property
    def max_power(self) -> float:
        coords = self._coordinators().values()
        return float(sum(c.max_power for c in coords)) or 3000.0

    def _circuits(self) -> list[dsp.Circuit]:
        opts = self.config_entry.options
        out = []
        for mkey, lkey, ckey in (
            (CONF_CIRCUIT_A_MEMBERS, CONF_CIRCUIT_A_LIMIT, CONF_CIRCUIT_A_CHARGE_LIMIT),
            (CONF_CIRCUIT_B_MEMBERS, CONF_CIRCUIT_B_LIMIT, CONF_CIRCUIT_B_CHARGE_LIMIT),
        ):
            members = set(opts.get(mkey) or [])
            try:
                limit = float(opts.get(lkey) or 0)
                charge = float(opts.get(ckey) or 0) or None
            except (TypeError, ValueError):
                limit, charge = 0.0, None
            if len(members) >= 2 and limit > 0:
                out.append(dsp.Circuit(members, limit, charge))
        return out

    def _priority(self) -> list[str]:
        order = [e for e in (self.config_entry.options.get(CONF_PRIORITY) or []) if e in self.member_ids]
        return order + [e for e in self.member_ids if e not in order]

    def _members(
        self, charge_target: float | None = None, ignore_soc: bool = False, reserve: float = 0.0
    ) -> list[dsp.Member]:
        out = []
        for eid, c in self.active().items():
            soc = c.soc if c.soc is not None else 50.0
            can_charge = can_discharge = True
            if not ignore_soc:
                can_discharge = soc > c.min_soc + max(0.0, reserve)
                can_charge = soc < c.max_soc
                if can_charge and charge_target is not None:
                    c.update_target_hold(charge_target)
                    can_charge = not c.target_hold
            out.append(dsp.Member(
                id=eid, soc=soc, min_soc=c.min_soc, max_soc=c.max_soc, capacity=c.usable_capacity or 1.0,
                max_charge=c.max_charge_power, max_discharge=c.max_discharge_power,
                can_charge=can_charge, can_discharge=can_discharge,
            ))
        return out

    @property
    def max_charge_power(self) -> float:
        return dsp.capability(self._members(ignore_soc=True), -1, self._circuits())

    @property
    def max_discharge_power(self) -> float:
        return dsp.capability(self._members(ignore_soc=True), 1, self._circuits())

    # ------------------------------------------------------------ cible de régulation
    def fresh_since(self, t: float) -> bool:
        """G10 : on attend une lecture de TOUTES les batteries actives (la plus lente)."""
        coords = self.active().values()
        return bool(coords) and all(c.fresh_since(t) for c in coords)

    def feasible(
        self, watts: float, charge_target: float | None = None, reserve: float = 0.0
    ) -> tuple[float, str | None]:
        if abs(watts) < 1e-9:
            return 0.0, None
        sign = 1 if watts > 0 else -1
        members = self._members(charge_target, reserve=reserve)
        cap = dsp.capability(members, sign, self._circuits())
        if cap <= 0:
            if sign > 0:
                return 0.0, STATE_SOC_MIN
            coords = self.active().values()
            if charge_target is not None and coords and all(c.target_hold for c in coords):
                return 0.0, STATE_TARGET_REACHED
            return 0.0, STATE_SOC_MAX
        return sign * min(abs(watts), cap), None

    def set_fast_polling(self, interval: timedelta | None) -> None:
        self._fast = interval
        for c in self._coordinators().values():
            c.set_fast_polling(interval)

    async def async_refresh(self) -> None:
        await asyncio.gather(*(c.async_refresh() for c in self.active().values()))

    def parts_for(self, total: float) -> dict[str, float]:
        charge_target = None
        reg = self.regulator
        if reg is not None and reg.mode == "grid_charge":
            charge_target = reg.charge_target_soc
        members = self._members(charge_target, reserve=self.discharge_reserve)
        if self.part_floors:
            # Écrêtage par phase : chaque batterie couvre d'abord sa phase (Z7 suspendu)
            return dsp.dispatch(
                total, members, self.strategy, self._priority(), self._circuits(), floors=self.part_floors
            )
        members = self._single_members(total, members)
        return dsp.dispatch(total, members, self.strategy, self._priority(), self._circuits())

    # ------------------------------------------------------------ Z7 : une seule batterie
    def _single_members(self, total: float, members: list[dsp.Member]) -> list[dsp.Member]:
        """À faible puissance, une seule batterie travaille (deux 2 400 W : sous 720 W, puis
        les deux à partir de 1 200 W).

        Au moins 150 s entre deux changements, sauf si la puissance demandée dépasse ce que
        la batterie seule peut faire. La batterie choisie est la plus pleine (décharge) ou la
        plus vide (charge) ; à niveau égal, celle qui a le plus d'énergie ou de place. L'autre
        prend la place si elle ne peut plus, ou si l'écart de niveau dépasse 3 points."""
        if not self.single_low_power or self.strategy == dsp.PRIORITY or len(members) < 2:
            self.single_member = None
            return members
        if abs(total) < 1e-9:
            return members
        sign = 1 if total > 0 else -1
        amount = abs(total)
        now = time.monotonic()
        able = {m.id: m for m in members if dsp._cap(m, sign) > 0}
        if not able:
            return members

        def best() -> str:
            def rank(m: dsp.Member) -> tuple[float, float]:
                pts = (m.soc - m.min_soc) if sign > 0 else (m.max_soc - m.soc)
                return sign * m.soc, pts / 100 * m.capacity

            return max(able.values(), key=rank).id

        rated = min(dsp._cap(m, sign) for m in able.values())
        off_w = SINGLE_OFF_SHARE * rated
        on_w = min(SINGLE_ON_SHARE * rated * len(able), 0.8 * off_w)

        single = self.single_member
        if single is not None and (sign != self._single_sign or single not in able):
            single = best()  # autre sens, ou batterie à sa limite : relais immédiat
        elif single is not None and now - self._single_switch >= SINGLE_GAP_S:
            other = best()
            if sign * (able[other].soc - able[single].soc) > SINGLE_SOC_GAP:
                single, self._single_switch = other, now
        if single is None:
            if amount < on_w and now - self._single_switch >= SINGLE_GAP_S:
                single = best()
                self._single_switch = now
        elif amount >= off_w and (
            now - self._single_switch >= SINGLE_GAP_S or amount > dsp._cap(able[single], sign)
        ):
            single = None
            self._single_switch = now
        if single is not None and amount > dsp._cap(able[single], sign):
            single = None  # hors de portée d'une seule batterie : toutes, tout de suite
            self._single_switch = now
        self.single_member, self._single_sign = single, sign
        if single is None:
            return members
        return [m if m.id == single else replace(m, can_charge=False, can_discharge=False) for m in members]

    async def async_set_power(self, watts: float) -> None:
        """Répartit la consigne totale entre les batteries actives (G6, G7, G9, G12)."""
        parts = self.parts_for(watts)
        coords = self.active()
        # La nouvelle consigne est connue AVANT d'écrire : une batterie qui répond plus vite
        # que l'autre déclenche une mise à jour, et le contrôle de répartition ne doit pas
        # alors renvoyer l'ancienne répartition (bug 1.4 : consignes contradictoires).
        self.power_setpoint = float(sum(parts.values()))
        self._last_redispatch = time.monotonic()
        self._setting += 1
        try:
            tasks = []
            for eid, c in coords.items():
                part = parts.get(eid, 0.0)
                if int(part) != int(c.power_setpoint):
                    tasks.append(c.async_set_power(part))
            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for res in results:
                    if isinstance(res, Exception):
                        _LOGGER.warning("Groupe %s : commande refusée par une batterie : %s", self.name, res)
        finally:
            self._setting -= 1
            self._last_redispatch = time.monotonic()
        self.async_update_listeners()

    @callback
    def _maybe_redispatch(self) -> None:
        """Un membre a changé (SOC limite, retour, panne) : on recalcule les parts au besoin."""
        if self._setting or self._redispatch_lock.locked() or time.monotonic() - self._last_redispatch < 2:
            return
        reg = self.regulator
        if reg is None or reg.mode == "off" or reg.testing:
            return
        if not self.power_setpoint:
            return
        parts = self.parts_for(self.power_setpoint)
        coords = self.active()
        if any(abs(parts.get(eid, 0) - c.power_setpoint) >= REDISPATCH_TOLERANCE for eid, c in coords.items()):
            self.hass.async_create_task(self._redispatch())

    async def _redispatch(self) -> None:
        async with self._redispatch_lock:
            await self.async_set_power(self.power_setpoint)
