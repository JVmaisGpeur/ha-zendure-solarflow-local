"""Régulateur : applique le mode de fonctionnement choisi.

Il pilote une « cible » : une batterie (ZendureCoordinator) ou un groupe de batteries
(ZendureGroupHub), qui exposent la même interface (feasible, async_set_power, …).

Conventions de signe :
- compteur réseau : + = soutirage, − = injection ;
- consigne (power_setpoint) : + = décharge vers la maison, − = charge.

| Mode                   | Comportement                                                  |
|------------------------|---------------------------------------------------------------|
| Couplage intelligent   | surplus → charge, manque → décharge (cible 0 W au compteur)   |
| Décharge intelligente  | manque → décharge, ne charge jamais                           |
| Charge intelligente    | surplus → charge, ne décharge jamais                          |
| Stocker le solaire     | charge toute la production solaire (capteur solaire requis),  |
|                        | sinon se comporte comme « Charge intelligente »               |
| Charge réseau          | charge sur le réseau sans dépasser import_limit au compteur,  |
|                        | jusqu'au SOC cible de charge (hystérésis 3 points)            |
| Pilotée par le groupe  | batterie membre : ne commande rien, le groupe s'en charge     |

Écrêtage (v1.8.0) : dans tous les modes (sauf batterie membre, c'est son groupe qui écrête),
dès que le soutirage dépasse la puissance maximale au compteur − 100 W, la consigne monte
de l'excédent (charge réduite d'abord, puis décharge). Retour à la consigne normale après
30 s sous la puissance maximale − 300 W. La réserve d'écrêtage n'est utilisable que par lui.

Puissances minimales (v1.9.0) : dans les modes qui suivent le compteur ou le soleil, un besoin
sous le minimum laisse la batterie au repos ; elle repart au minimum + 50 W (ou + 10 %).
Charge réseau, consigne manuelle et écrêtage ne sont pas concernés.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
import logging
import math
import time

from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEADBAND,
    CONF_FAST_SCAN,
    CONF_GRID_SENSOR,
    CONF_IMPORT_LIMIT,
    CONF_INVERT_GRID,
    CONF_MIN_INTERVAL,
    CONF_PHASE_SENSOR,
    CONF_SOLAR_SENSOR,
    CONF_TARGET,
    DEFAULT_CHARGE_TARGET_SOC,
    DEFAULT_DEADBAND,
    DEFAULT_FAST_SCAN,
    DEFAULT_IMPORT_LIMIT,
    DEFAULT_MIN_INTERVAL,
    DEFAULT_TARGET,
    DOMAIN,
    MODE_GRID_CHARGE,
    MODE_GROUP,
    MODE_MANUAL,
    MODE_OFF,
    MODE_SMART,
    MODE_SMART_CHARGE,
    MODE_SMART_DISCHARGE,
    MODE_SOLAR,
    STATE_BELOW_MINIMUM,
    STATE_CHARGE_CAPPED,
    STATE_DISCHARGE_CAPPED,
    STATE_ERROR,
    STATE_LOAD_EXCLUDED,
    STATE_GRID_CHARGING,
    STATE_GROUP,
    STATE_IMPORT_LIMITED,
    STATE_MANUAL,
    STATE_OFF,
    STATE_PEAK_SHAVING,
    STATE_REGULATING,
    STATE_SENSOR_UNAVAILABLE,
)
from .tuner import AutoTuner, TunerState

_LOGGER = logging.getLogger(__name__)

GAIN = 0.9  # part de l'écart corrigée à chaque calcul (valeur fixe)
SETTLE_TIMEOUT = 6.0  # s : au-delà, on n'attend plus que la batterie atteigne la consigne
SAFETY_TICK = timedelta(seconds=5)  # recalcul de secours si le capteur ne bouge pas
WATT_UNITS = {"W": 1.0, "kW": 1000.0}
REGULATED_MODES = (MODE_SMART, MODE_SMART_DISCHARGE, MODE_SMART_CHARGE, MODE_SOLAR, MODE_GRID_CHARGE)
STEADY_TOLERANCE = 120.0  # W : batterie considérée comme stable autour de sa consigne
STEP_TEST_W = 300.0  # W : échelon du bouton « Mesurer la réponse »
STEP_TEST_S = 12  # s : durée d'observation de l'échelon
STORE_VERSION = 1
# Affinage fin : un petit écart qui dure n'est pas du bruit, on le corrige quand même
TRIM_DELAY = 12.0  # s de calme (sans commande) avant d'affiner
TRIM_MIN = 5.0  # W : en dessous, l'écart moyen est négligeable
TRIM_ALPHA = 0.15  # lissage de la moyenne glissante de l'écart
# Une même mesure du compteur ne sert qu'une fois : après une commande, on attend une mesure
# prise une fois la batterie arrivée à sa consigne (v1.7.2)
METER_WAIT_DEFAULT = 3.0  # s : temps de réponse supposé tant qu'il n'est pas appris
METER_WAIT_MAX = 6.0  # s
METER_RETRY = 30.0  # s sans nouvelle mesure (ou 3 rythmes de compteur) : un seul nouvel essai
IMPORT_LIMIT_MARGIN = 50.0  # W : en dessous de la charge max possible → limité par le soutirage
# Écrêtage (v1.8.0)
PEAK_MARGIN = 100.0  # W : l'écrêtage vise la puissance maximale − 100 W
PEAK_RELEASE = 300.0  # W : retour à la consigne normale sous la puissance maximale − 300 W…
PEAK_RELEASE_S = 30.0  # s : … pendant 30 s
PEAK_GRID_CHARGE_MARGIN = 150.0  # W : la charge réseau vise un peu sous le seuil d'écrêtage
PEAK_WATCH_MODES = (MODE_OFF, MODE_MANUAL)  # modes sans régulation : on surveille le compteur
# Puissances minimales (v1.9.0)
MIN_POWER_MODES = (MODE_SMART, MODE_SMART_CHARGE, MODE_SMART_DISCHARGE, MODE_SOLAR)
MIN_POWER_RESTART = 50.0  # W au-dessus du minimum (ou 10 % du minimum) pour repartir
MIN_POWER_HOLD_S = 10.0  # s sous le minimum avant l'arrêt : un creux bref ne coupe pas la batterie
# Départ et changement de sens (v1.10.0), mêmes valeurs que l'intégration officielle Zendure-HA :
# moins de bascules, donc moins de claquements du relais
START_POWER = 50.0  # W : au repos, ou pour changer de sens, il faut un besoin plus grand
CHARGE_WAIT_S = 2.0  # s de surplus avant de charger…
CHARGE_WAIT_LONG_S = 60.0  # s : … ou plus si la dernière attente est récente
CHARGE_WAIT_RECENT_S = 300.0  # s


def tuner_store(hass: HomeAssistant, entry_id: str) -> Store:
    return Store(hass, STORE_VERSION, f"{DOMAIN}.tuner.{entry_id}")


class ZendureRegulator:
    def __init__(self, hass: HomeAssistant, target) -> None:
        """target : ZendureCoordinator (batterie) ou ZendureGroupHub (groupe)."""
        self.hass = hass
        self.coordinator = target
        opts = target.config_entry.options
        self.sensor: str | None = opts.get(CONF_GRID_SENSOR) or None
        self.solar_sensor: str | None = opts.get(CONF_SOLAR_SENSOR) or None
        self.invert = bool(opts.get(CONF_INVERT_GRID, False))
        self._target = float(opts.get(CONF_TARGET, DEFAULT_TARGET))
        self._deadband = float(opts.get(CONF_DEADBAND, DEFAULT_DEADBAND))
        self._min_gap = float(opts.get(CONF_MIN_INTERVAL, DEFAULT_MIN_INTERVAL))
        self._fast_scan = timedelta(seconds=int(opts.get(CONF_FAST_SCAN, DEFAULT_FAST_SCAN)))
        # Réglables à chaud (entités import_limit et charge_target_soc, restaurées au démarrage)
        self.import_limit = float(opts.get(CONF_IMPORT_LIMIT, DEFAULT_IMPORT_LIMIT))
        self.charge_target_soc = float(DEFAULT_CHARGE_TARGET_SOC)
        # Commandes de puissance (v1.6.0), jamais écrites dans la batterie.
        # None = aucun plafond ; 0 = rien à ne pas couvrir.
        self.charge_power_limit: float | None = None
        self.discharge_power_limit: float | None = None
        self.excluded_power: float = 0.0
        # Puissances minimales (v1.9.0) : 0 = sans effet
        self.charge_power_min: float = 0.0
        self.discharge_power_min: float = 0.0
        self._min_since: float | None = None  # début du passage sous le minimum
        self._min_rest = False  # laissée au repos par cette règle
        self._start_rest = False  # laissée au repos par le seuil de départ
        self._charge_at: float | None = None  # charge permise à partir de cet instant
        self._charge_last = -1e9  # fin de la dernière attente avant charge
        self._manual_wanted: float | None = None  # consigne manuelle demandée (avant plafonds)
        # Écrêtage (v1.8.0), réglables à chaud (entités peak_limit et peak_reserve)
        self.phase_sensor: str | None = opts.get(CONF_PHASE_SENSOR) or None
        self.peak_limit: float = 0.0  # W ; 0 = écrêtage désactivé
        self.peak_reserve: float = 0.0  # points de SOC gardés pour l'écrêtage
        self.peak_energy: float = 0.0  # kWh fournis par l'écrêtage (total croissant)
        self.peak_month: str | None = None  # « AAAA-MM »
        self.peak_month_energy: float = 0.0
        self.shaving = False  # écrêtage en cours (jusqu'à 30 s de calme)
        self.shaving_binding = False  # l'écrêtage change réellement la consigne
        self._calm_since: float | None = None
        self._peak_below = False
        self._last_floor: float | None = None
        self._shave_w = 0.0
        self._shave_t: float | None = None
        self._peak_unsubs: list[Callable[[], None]] = []
        self._last_run = 0.0
        self._last_cmd = 0.0
        self._last_dir = 0  # sens de la dernière commande (+1 / −1), 0 = aucune depuis le changement de mode
        self._retried = False  # la mesure en place a déjà servi à un nouvel essai
        self._stopping = False
        self._pending: Callable[[], None] | None = None
        self._rerun = False
        self.mode = MODE_MANUAL
        self.state = STATE_MANUAL  # clé de regulation_state
        self.last_grid: float | None = None
        self._unsubs: list[Callable[[], None]] = []
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._last_error = 0.0
        self._err_avg: float | None = None
        self.testing = False
        # Réglage automatique (activable / désactivable par un interrupteur)
        self.auto = True
        self.tuner = AutoTuner(
            default_gain=GAIN,
            default_deadband=self._deadband,
            default_gap=self._min_gap,
            default_settle=SETTLE_TIMEOUT,
        )
        self._store: Store = tuner_store(hass, target.config_entry.entry_id)
        self._unsub_battery = target.async_add_listener(self._on_battery)
        self._unsub_stop: Callable[[], None] | None = hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._async_on_stop
        )

    # ------------------------------------------------------------ paramètres
    @property
    def gain(self) -> float:
        return self.tuner.gain if self.auto else GAIN

    @property
    def deadband(self) -> float:
        return self.tuner.deadband if self.auto else self._deadband

    @property
    def trim_delay(self) -> float:
        return self.tuner.trim_delay if self.auto else TRIM_DELAY

    @property
    def min_gap(self) -> float:
        return self.tuner.min_gap if self.auto else self._min_gap

    @property
    def settle_timeout(self) -> float:
        return self.tuner.settle_timeout if self.auto else SETTLE_TIMEOUT

    @property
    def regulating(self) -> bool:
        return self.mode in REGULATED_MODES

    # ------------------------------------------------------------ écrêtage (v1.8.0)
    def _member_phase_sensors(self) -> dict[str, tuple[str, object]]:
        """Groupe : capteur de phase de chaque batterie active qui en a un."""
        c = self.coordinator
        if not getattr(c, "is_group", False):
            return {}
        out = {}
        for eid, m in c.active().items():
            ps = m.config_entry.options.get(CONF_PHASE_SENSOR)
            if ps:
                out[eid] = (ps, m)
        return out

    def peak_sensors(self) -> list[str]:
        """Capteurs que l'écrêtage compare à la puissance maximale."""
        members = self._member_phase_sensors()
        if members:
            return sorted({ps for ps, _ in members.values()})
        if self.phase_sensor:
            return [self.phase_sensor]
        return [self.sensor] if self.sensor else []

    @property
    def peak_measured_on(self) -> str:
        """« phase » si l'écrêtage suit la phase de raccordement, « total » sinon."""
        return "phase" if (self._member_phase_sensors() or self.phase_sensor) else "total"

    @property
    def peak_enabled(self) -> bool:
        return self.peak_limit > 0 and self.mode != MODE_GROUP and bool(self.sensor)

    @property
    def peak_watch(self) -> bool:
        """Arrêt ou manuel avec écrêtage : on lit le compteur sans réguler."""
        return self.peak_enabled and self.mode in PEAK_WATCH_MODES

    def grid_charge_target(self) -> float:
        """Soutirage visé en charge réseau : jamais au-dessus du seuil d'écrêtage."""
        if self.peak_limit > 0:
            return min(self.import_limit, self.peak_limit - PEAK_GRID_CHARGE_MARGIN)
        return self.import_limit

    def _clamp_import_limit(self) -> None:
        if self.peak_limit > 0 and self.import_limit > self.peak_limit:
            _LOGGER.warning(
                "%s : limite de soutirage %.0f W ramenée à la puissance maximale au compteur (%.0f W)",
                getattr(self.coordinator, "name", "Zendure"), self.import_limit, self.peak_limit,
            )
            self.import_limit = self.peak_limit

    def _read_peak(self, entity_id: str) -> float | None:
        value = self._read_power(entity_id)
        if value is None:
            return None
        return -value if self.invert else value

    def _peak_floor(self) -> float | None:
        """Consigne minimale (W, + décharge) qui garde le soutirage sous la puissance maximale.

        None : pas d'écrêtage en cours. Pour un groupe en triphasé, pose aussi la part
        minimale de chaque batterie (sa phase)."""
        c = self.coordinator
        if getattr(c, "is_group", False):
            c.part_floors = None
        if not self.peak_enabled:
            self.shaving = False
            self._last_floor = None
            return None
        trigger = self.peak_limit - PEAK_MARGIN
        release = self.peak_limit - PEAK_RELEASE
        members = self._member_phase_sensors()
        readings: dict[str, tuple[float, object]] = {}
        if members:
            for eid, (ps, m) in members.items():
                r = self._read_peak(ps)
                if r is not None:
                    readings[eid] = (r, m)
            values = [r for r, _ in readings.values()]
        else:
            r = self._read_peak(self.phase_sensor) if self.phase_sensor else self._read_grid()
            values = [] if r is None else [r]
        if not values:
            self._last_floor = None
            return None  # mesure absente : rien ne change (le mode garde sa règle)
        worst = max(values) - trigger
        if worst > 0:
            self.shaving = True
            self._calm_since = None
        self._peak_below = max(values) < release
        if not self.shaving:
            self._last_floor = None
            return None
        # La mesure qui compte est celle qui a déclenché l'écrêtage (phase ou compteur)
        usable = self._reading_usable(worst, self.peak_sensors())

        def step(err: float) -> float:
            return err if usable and abs(err) >= self.deadband else 0.0

        if readings:
            floors = {eid: m.power_setpoint + step(r - trigger) for eid, (r, m) in readings.items()}
            c.part_floors = floors
            pos = [f for f in floors.values() if f > 0]
            floor = sum(pos) if pos else None
        else:
            floor = c.power_setpoint + step(worst)
        self._last_floor = floor
        return floor

    def _apply_floor(self, normal: float, floor: float | None, charge_target: float | None) -> tuple[float, bool]:
        """Consigne finale : la normale, relevée par l'écrêtage si besoin (sans réserve ni plafonds)."""
        c = self.coordinator
        binding = False
        if floor is not None:
            f, _ = c.feasible(floor, charge_target)
            if f > normal + 1e-6:
                normal, binding = f, True
        if getattr(c, "is_group", False):
            if c.part_floors and self.shaving:
                binding = True
            c.discharge_reserve = 0.0 if binding else self.peak_reserve
        return normal, binding

    def _peak_track(self, binding: bool, final: float, normal: float) -> None:
        """Compteur d'énergie d'écrêtage et fin de l'écrêtage après 30 s de calme."""
        now = time.monotonic()
        if self._shave_t is not None:
            dt = now - self._shave_t
            if 0 < dt <= 300 and self._shave_w > 0:
                self._add_peak_energy(self._shave_w * dt / 3_600_000)
        self._shave_t = now
        self._shave_w = (max(0.0, final) - max(0.0, normal)) if binding else 0.0
        self.shaving_binding = binding
        if not self.shaving:
            return
        if self._peak_below or not binding:
            if self._calm_since is None:
                self._calm_since = now
            elif now - self._calm_since >= PEAK_RELEASE_S:
                self.shaving = False
                self._calm_since = None
                if getattr(self.coordinator, "is_group", False):
                    self.coordinator.part_floors = None
        else:
            self._calm_since = None

    def _add_peak_energy(self, kwh: float) -> None:
        month = dt_util.now().strftime("%Y-%m")
        if month != self.peak_month:
            self.peak_month, self.peak_month_energy = month, 0.0
        self.peak_energy += kwh
        self.peak_month_energy += kwh

    @property
    def peak_month_kwh(self) -> float:
        """Énergie d'écrêtage du mois en cours (0 si rien ce mois-ci)."""
        if self.peak_month != dt_util.now().strftime("%Y-%m"):
            return 0.0
        return self.peak_month_energy

    def _sync_peak_watch(self) -> None:
        """Arrêt / manuel : écoute du compteur seulement quand l'écrêtage est réglé."""
        want = self.peak_watch
        if want and not self._peak_unsubs:
            ids = list(dict.fromkeys([s for s in (self.sensor, *self.peak_sensors()) if s]))
            self._peak_unsubs.append(async_track_state_change_event(self.hass, ids, self._on_event))
            self._peak_unsubs.append(async_track_time_interval(self.hass, self._on_event, SAFETY_TICK))
            self._schedule()
        elif not want and self._peak_unsubs:
            self._stop_peak_watch()
            if self.mode == MODE_OFF and self.coordinator.power_setpoint != 0:
                self.hass.async_create_task(self._send_locked(0))

    def _stop_peak_watch(self) -> None:
        for unsub in self._peak_unsubs:
            unsub()
        self._peak_unsubs.clear()
        self.shaving = self.shaving_binding = False
        self._calm_since = None

    async def _send_locked(self, watts: float) -> None:
        async with self._lock:
            await self._send(watts)
            self._notify()

    async def _peak_only(self) -> None:
        """Arrêt ou manuel : la consigne normale, relevée par l'écrêtage si besoin."""
        c = self.coordinator
        self.last_grid = self._read_grid()
        floor = self._peak_floor()
        sp = c.power_setpoint
        if self.mode == MODE_OFF:
            normal, state = 0.0, STATE_OFF
        else:
            wanted = self._manual_wanted if self._manual_wanted is not None else sp
            normal, cap_state = self.apply_caps(wanted)
            state = cap_state or STATE_MANUAL
        was_binding = self.shaving_binding
        new, binding = self._apply_floor(normal, floor, None)
        self._peak_track(binding, new, normal)
        self._set_state(STATE_PEAK_SHAVING if binding else state)
        new = round(new / 10) * 10
        # Manuel : la consigne n'est renvoyée que pour écrêter, ou pour revenir à la normale
        if new != sp and (binding or was_binding or self.mode == MODE_OFF):
            await self._send(new)
        self._notify()

    # ------------------------------------------------------------ apprentissage
    async def async_load(self) -> None:
        data = await self._store.async_load()
        self.tuner.state = TunerState.from_dict(data)

    def _save_later(self) -> None:
        if self.tuner.take_dirty():
            self._store.async_delay_save(self.tuner.state.as_dict, 60)
            self._notify()

    async def async_reset_learning(self) -> None:
        self.tuner.reset()
        self.tuner.take_dirty()
        await self._store.async_save(self.tuner.state.as_dict())
        self._notify()

    @callback
    def _on_battery(self) -> None:
        if self.coordinator.available:
            self.tuner.on_battery(time.monotonic(), self.coordinator.battery_ac_power)
            self._save_later()

    def _target_for_mode(self) -> float:
        return self.grid_charge_target() if self.mode == MODE_GRID_CHARGE else self._target

    @callback
    def _on_grid(self, *_args) -> None:
        grid = self._read_grid()
        if grid is not None and self.regulating and not self.testing:
            c = self.coordinator
            measured = c.battery_ac_power
            steady = measured is not None and abs(measured - c.power_setpoint) <= STEADY_TOLERANCE
            error = grid - self._target_for_mode()
            now = time.monotonic()
            self.tuner.on_meter(now, grid, error, steady)
            self.tuner.on_tick(now, error)
            self._save_later()
        self._schedule()

    async def async_measure_response(self) -> None:
        """Bouton « Mesurer la réponse » : petit échelon de puissance pour calibrer tout de suite."""
        if self.testing:
            return
        c = self.coordinator
        sp0 = c.power_setpoint
        up, _ = c.feasible(sp0 + STEP_TEST_W)
        down, _ = c.feasible(sp0 - STEP_TEST_W)
        if abs(up - sp0) >= STEP_TEST_W - 1:
            step = STEP_TEST_W
        elif abs(down - sp0) >= STEP_TEST_W - 1:
            step = -STEP_TEST_W
        else:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="measure_impossible")
        self.testing = True
        self._notify()
        try:
            async with self._lock:
                await c.async_refresh()
                self.tuner.on_command(time.monotonic(), c.battery_ac_power, sp0 + step, step, weight=2.0)
                await c.async_set_power(sp0 + step)
                for _ in range(STEP_TEST_S * 2):
                    await asyncio.sleep(0.5)
                    await c.async_refresh()
                    self.tuner.on_battery(time.monotonic(), c.battery_ac_power)
                await c.async_set_power(sp0)
                self.tuner.on_tick(time.monotonic() + 999, 0.0)
                self._last_cmd = time.monotonic()
        finally:
            self.testing = False
            self._save_later()
            self._notify()
            self._schedule()

    async def _async_on_stop(self, _event) -> None:
        """Arrêt de Home Assistant : sans régulation, la batterie garderait sa dernière consigne.

        Dans un mode automatique elle est mise au repos ; le mode est gardé et la régulation
        reprend au démarrage. Une consigne manuelle est un choix : elle reste en place."""
        self._unsub_stop = None
        regulating = self.regulating or (self.mode == MODE_OFF and self.peak_watch)
        self._stopping = True
        self.stop()
        if not regulating:
            return
        async with self._lock:  # après la commande éventuellement en cours
            if self.coordinator.power_setpoint != 0:
                await self._send(0)

    async def shutdown(self) -> None:
        """Home Assistant attend la fin : rien n'est écrit après une suppression (v1.9.1)."""
        self.stop()
        if self._unsub_stop:
            self._unsub_stop()
            self._unsub_stop = None
        self._unsub_battery()
        await self._store.async_save(self.tuner.state.as_dict())

    # ------------------------------------------------------------ API
    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()

    def _set_state(self, state: str) -> None:
        self.state = state

    async def async_set_mode(self, mode: str, *, apply: bool = True) -> None:
        if mode in REGULATED_MODES and not self.sensor:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="grid_sensor_required")
        self.stop()
        self.mode = mode
        self._last_dir = 0
        self._min_since, self._min_rest = None, False
        self._charge_at, self._start_rest = None, False
        self._manual_wanted = self.coordinator.power_setpoint if mode == MODE_MANUAL else None
        self.shaving = self.shaving_binding = False
        self._calm_since = None
        if getattr(self.coordinator, "is_group", False):
            self.coordinator.part_floors = None
        if mode == MODE_OFF:
            self._set_state(STATE_OFF)
            if apply:
                await self._send(0)
            self._sync_peak_watch()
        elif mode == MODE_MANUAL:
            self._set_state(STATE_MANUAL)
            self._sync_peak_watch()
        elif mode == MODE_GROUP:
            # Batterie membre : son groupe la pilote, son propre régulateur ne commande plus rien
            self._set_state(STATE_GROUP)
        else:
            self._set_state(STATE_GRID_CHARGING if mode == MODE_GRID_CHARGE else STATE_REGULATING)
            # Réagit à chaque nouvelle mesure du compteur (ex. Shelly : ~1 s)
            self._unsubs.append(async_track_state_change_event(self.hass, [self.sensor], self._on_grid))
            if self.solar_sensor:
                self._unsubs.append(async_track_state_change_event(self.hass, [self.solar_sensor], self._on_event))
            phases = [s for s in self.peak_sensors() if s != self.sensor]
            if phases:
                self._unsubs.append(async_track_state_change_event(self.hass, phases, self._on_event))
            # … et à chaque nouvelle lecture de la batterie
            self._unsubs.append(self.coordinator.async_add_listener(self._schedule))
            self._unsubs.append(async_track_time_interval(self.hass, self._on_event, SAFETY_TICK))
            # Lecture rapide de la batterie pendant la régulation
            self.coordinator.set_fast_polling(self._fast_scan)
            self._schedule()
        self._notify()

    def stop(self) -> None:
        was_regulating = bool(self._unsubs)
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._stop_peak_watch()
        if self._pending:
            self._pending()
            self._pending = None
        if was_regulating:
            self.coordinator.set_fast_polling(None)

    # ------------------------------------------------------------ déclenchement
    @callback
    def _on_event(self, *_args) -> None:
        self._schedule()

    @callback
    def _schedule(self) -> None:
        """Lance un calcul tout de suite, ou dès que le délai minimum est écoulé."""
        if not (self.regulating or self.peak_watch) or self.testing or self._stopping:
            return
        if self._lock.locked():
            self._rerun = True
            return
        wait = self.min_gap - (time.monotonic() - self._last_run)
        if wait <= 0.05:  # délai restant négligeable : on calcule tout de suite
            self.hass.async_create_task(self._async_regulate())
        elif self._pending is None:
            self._pending = async_call_later(self.hass, wait, self._on_pending)

    @callback
    def _on_pending(self, _now) -> None:
        self._pending = None
        self._schedule()

    # ------------------------------------------------------------ régulation
    def _read_power(self, entity_id: str | None) -> float | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        return value * WATT_UNITS.get(state.attributes.get("unit_of_measurement", "W"), 1.0)

    def _read_grid(self) -> float | None:
        value = self._read_power(self.sensor)
        if value is None:
            return None
        return -value if self.invert else value

    def _grid_read_at(self, sensors: list[str] | None = None) -> float:
        """Instant (monotonic) de la dernière mesure publiée, même inchangée.

        `sensors` : capteurs lus (phase de raccordement pour l'écrêtage, v1.8.0) ; la plus
        ancienne de leurs mesures compte. Par défaut, le compteur de la régulation."""
        now = dt_util.utcnow()
        ages = []
        for eid in sensors or [self.sensor]:
            state = self.hass.states.get(eid) if eid else None
            if state is not None:
                ages.append((now - state.last_reported).total_seconds())
        age = max(ages) if ages else 0.0
        return time.monotonic() - max(0.0, age)

    def _reading_usable(self, error: float, sensors: list[str] | None = None) -> bool:
        """Faux si la mesure du compteur ne tient pas encore compte de la dernière commande.

        Sans cette attente, un compteur lent (5 s et plus) faisait corriger deux fois le même
        écart : soutirage et injection à tour de rôle."""
        if not self._last_dir:
            return True
        read_at = self._grid_read_at(sensors)
        response = min(self.tuner.state.response_time or METER_WAIT_DEFAULT, METER_WAIT_MAX)
        if read_at >= self._last_cmd + response:
            self._retried = False
            return True
        if read_at > self._last_cmd and error * self._last_dir < 0:
            return True  # mesure nouvelle et de sens contraire : la maison a changé, on réagit
        retry = max(METER_RETRY, 3 * (self.tuner.state.meter_period or 0.0))
        if not self._retried and time.monotonic() - self._last_cmd > retry:
            self._retried = True  # compteur muet : un seul nouvel essai, jamais d'escalade
            return True
        return False

    async def _async_regulate(self) -> None:
        async with self._lock:
            self._last_run = time.monotonic()
            try:
                await self._regulate_once()
            except Exception:  # noqa: BLE001 - la régulation ne doit jamais s'arrêter sur une erreur
                _LOGGER.exception("Erreur de régulation")
                self._set_state(STATE_ERROR)
                self._notify()
            finally:
                if self._rerun:
                    self._rerun = False
                    self.hass.loop.call_soon(self._schedule)

    async def _regulate_once(self) -> None:
        if self._stopping:
            return
        if self.peak_watch:
            await self._peak_only()
            return
        if not self.regulating:
            return
        c = self.coordinator
        grid = self._read_grid()
        self.last_grid = grid
        if grid is None:
            # Capteur muet : par sécurité on met la batterie au repos
            self._set_state(STATE_SENSOR_UNAVAILABLE)
            if c.power_setpoint != 0:
                await self._send(0)
            self._notify()
            return
        floor = self._peak_floor()

        mx = c.max_power
        charge_target = self.charge_target_soc if self.mode == MODE_GRID_CHARGE else None
        sp = c.power_setpoint
        solar = self._read_power(self.solar_sensor) if self.mode == MODE_SOLAR else None

        if self.mode == MODE_SOLAR and solar is not None:
            # Stocker le solaire : on charge exactement ce que produisent les panneaux
            new = -max(0.0, min(solar, mx))
            if abs(new - sp) < self.deadband and floor is None:
                await self._finish(sp, sp, charge_target, stable=True, need=-max(0.0, solar))
                return
            need = -max(0.0, solar)
        else:
            if self.mode == MODE_SMART:
                target, lo, hi = self._target, -mx, mx
            elif self.mode == MODE_SMART_DISCHARGE:
                target, lo, hi = self._target, 0, mx
            elif self.mode == MODE_GRID_CHARGE:
                target, lo, hi = self.grid_charge_target(), -mx, 0
            else:  # MODE_SMART_CHARGE, ou MODE_SOLAR sans capteur solaire
                target, lo, hi = self._target, -mx, 0

            error = grid - target
            if not self._reading_usable(error):
                # Rien à corriger avec cette mesure ; les limites et plafonds restent appliqués.
                # (Puissance à ne pas couvrir : elle dépend de la mesure, on attend aussi.)
                held = max(lo, min(hi, sp))
                if held == sp and self.excluded_power > 0 and floor is None:
                    self._notify()
                    return
                await self._finish(held, sp, charge_target, stable=held == sp, floor=floor)
                return
            self._last_error = error
            # Puissance qui équilibrerait le compteur, dans le sens permis par le mode
            need = max(lo, min(hi, sp + error))
            trim = False
            if abs(error) < self.deadband:
                # Dans la zone morte : on suit la moyenne de l'écart. Le bruit se compense,
                # un écart réel (ex. 16 W soutirés en permanence) reste et sera corrigé.
                self._err_avg = error if self._err_avg is None else self._err_avg + TRIM_ALPHA * (error - self._err_avg)
                if abs(self._err_avg) < TRIM_MIN or time.monotonic() - self._last_cmd < self.trim_delay:
                    await self._finish(sp, sp, charge_target, stable=True, floor=floor, need=need)
                    return
                step = round(self._err_avg / 10) * 10 or (10 if self._err_avg > 0 else -10)
                new = max(lo, min(hi, sp + step))
                self._err_avg = None
                trim = True
            else:
                self._err_avg = None

            # La batterie met quelques secondes à atteindre une consigne. Tant qu'elle
            # n'y est pas (lecture faite APRÈS la commande), on ne pousse pas plus loin
            # dans le même sens. Une correction en sens inverse passe tout de suite.
            measured = c.battery_ac_power
            settled = trim or (
                measured is None
                or time.monotonic() - self._last_cmd > self.settle_timeout
                or (c.fresh_since(self._last_cmd) and abs(measured - sp) <= max(40.0, 0.05 * abs(sp)))
            )
            if not trim:
                if self.mode == MODE_GRID_CHARGE and error > 0:
                    # Au-dessus de la limite de soutirage : sens de la sécurité, on corrige
                    # tout l'écart d'un coup avec une petite marge (Z1 : retour < 5 s)
                    new = max(lo, min(hi, sp + error + self.deadband / 2))
                else:
                    new = max(lo, min(hi, sp + self.gain * error))
            if not settled and (new - sp) * (sp - measured) > 0 and floor is None:
                self._notify()
                return

        await self._finish(new, sp, charge_target, floor=floor, need=need)

    # ------------------------------------------------------------ plafonds (v1.6.0)
    def house_consumption(self) -> float | None:
        """Consommation de la maison = soutirage + décharge de la batterie + solaire.

        Sans capteur solaire, la production compte pour 0 : la batterie couvre alors
        un peu moins, jamais plus."""
        grid = self.last_grid if self.last_grid is not None else self._read_grid()
        battery = self.coordinator.battery_ac_power
        if grid is None or battery is None:
            return None
        solar = self._read_power(self.solar_sensor) or 0.0
        return grid + battery + max(0.0, solar)

    def apply_caps(self, watts: float) -> tuple[float, str | None]:
        """Plafonds de charge / décharge et puissance à ne pas couvrir.

        Retourne la consigne plafonnée et l'état correspondant si un plafond limite."""
        state = None
        if watts < 0 and self.charge_power_limit is not None and -watts > self.charge_power_limit:
            watts, state = -self.charge_power_limit, STATE_CHARGE_CAPPED
        if watts > 0 and self.discharge_power_limit is not None and watts > self.discharge_power_limit:
            watts, state = self.discharge_power_limit, STATE_DISCHARGE_CAPPED
        if watts > 0 and self.excluded_power > 0:
            house = self.house_consumption()
            # Consommation inconnue : par prudence, rien n'est couvert au-delà de 0.
            # Petite marge (moitié de la zone morte) : le bruit du compteur ne doit pas
            # faire couvrir, même brièvement, une partie des appareils exclus.
            margin = min(self.deadband / 2, 50.0)
            allowed = 0.0 if house is None else max(0.0, house - self.excluded_power - margin)
            allowed = math.floor(allowed / 10) * 10
            if watts > allowed:
                watts, state = allowed, STATE_LOAD_EXCLUDED
                # Pas de va-et-vient au rythme du bruit : la consigne en place est gardée
                # si elle reste sous la limite et à moins d'une zone morte en dessous.
                sp = self.coordinator.power_setpoint
                if 0 < sp <= allowed and allowed - sp < self.deadband:
                    watts = sp
        return watts, state

    def apply_minimum(self, watts: float, sp: float, need: float | None) -> tuple[float, bool]:
        """Puissances minimales (v1.9.0) : repos sous le minimum, jamais moins que lui en marche.

        `need` : puissance qui équilibrerait le compteur (+ = décharge). On la compare au
        minimum, pas à la consigne : celle-ci n'avance que d'une partie de l'écart à la fois.
        Retourne la consigne et vrai si la batterie est laissée au repos par cette règle."""
        if self.mode not in MIN_POWER_MODES or not (self.charge_power_min or self.discharge_power_min):
            self._min_since, self._min_rest = None, False
            return watts, False
        if need is None:  # mesure déjà utilisée : la dernière décision reste valable
            return watts, self._min_rest and watts == 0
        watts, self._min_rest = self._minimum(watts, sp, need)
        return watts, self._min_rest

    def _minimum(self, watts: float, sp: float, need: float) -> tuple[float, bool]:
        def low_for(value: float) -> float:
            low, cap = (
                (self.discharge_power_min, self.discharge_power_limit)
                if value > 0
                else (self.charge_power_min, self.charge_power_limit)
            )
            return low if cap is None else min(low, cap)  # le plafond passe avant

        sign = 1 if need > 0 else -1
        low, wanted = low_for(need), abs(need)
        if watts * sign < 0 and -watts * sign < low_for(watts):
            watts = 0.0  # le besoin a changé de sens : pas de fin de course sous le minimum
        if sp * sign > 0 and wanted < low:
            now = time.monotonic()
            if self._min_since is None:
                self._min_since = now
            if now - self._min_since < MIN_POWER_HOLD_S:
                return sign * low, False
            return 0.0, True
        self._min_since = None
        if low <= 0 or watts * sign < 0:
            return watts, False
        if sp * sign <= 0 and wanted < low + max(MIN_POWER_RESTART, 0.1 * low):
            return 0.0, wanted >= self.deadband
        return sign * max(low, watts * sign), False

    def apply_start(self, watts: float, sp: float, need: float | None) -> tuple[float, bool]:
        """Départ et changement de sens (v1.10.0), comme l'intégration officielle Zendure-HA.

        - au repos, ou pour changer de sens : rien sous 50 W ;
        - avant de charger : 2 s de surplus, 60 s si la dernière attente a moins de 5 minutes.
        La décharge, elle, part tout de suite. Une batterie en marche suit même un petit besoin.
        Retourne la consigne et vrai si le seuil de départ laisse la batterie au repos."""
        if self.mode not in MIN_POWER_MODES:
            self._charge_at, self._start_rest = None, False
            return watts, False
        if need is None:  # mesure déjà utilisée : la dernière décision reste valable
            return watts, self._start_rest and watts == 0
        if need >= 0 and watts >= 0:
            self._charge_at = None
        elif need < 0 and sp >= 0 and self.mode != MODE_SOLAR:
            now = time.monotonic()
            if self._charge_at is None:
                recent = now - self._charge_last <= CHARGE_WAIT_RECENT_S
                self._charge_at = self._charge_last = now + (CHARGE_WAIT_LONG_S if recent else CHARGE_WAIT_S)
            if now < self._charge_at:
                watts = max(0.0, watts)
        self._start_rest = False
        if watts * sp <= 0 and abs(need) <= START_POWER:
            watts, self._start_rest = 0.0, abs(need) >= self.deadband
        return watts, self._start_rest

    @property
    def caps_active(self) -> bool:
        return (
            self.charge_power_limit is not None
            or self.discharge_power_limit is not None
            or self.excluded_power > 0
        )

    async def async_set_manual(self, watts: float) -> None:
        """Consigne manuelle : plafonds appliqués, la demande d'origine est retenue."""
        self._manual_wanted = float(watts)
        capped, cap_state = self.apply_caps(float(watts))
        state = cap_state or STATE_MANUAL
        if self.peak_watch and self.shaving and self._last_floor is not None:
            # Écrêtage en cours : la nouvelle consigne ne doit pas relâcher la protection
            capped, binding = self._apply_floor(capped, self._last_floor, None)
            if binding:
                state = STATE_PEAK_SHAVING
        self._set_state(state)
        await self.coordinator.async_set_power(capped)
        self._notify()

    @callback
    def settings_changed(self) -> None:
        """Un réglage (plafond, limite…) a changé : prise en compte au cycle suivant."""
        self._clamp_import_limit()
        if self.mode in PEAK_WATCH_MODES:
            self._sync_peak_watch()
        if self.mode == MODE_MANUAL and self._manual_wanted is not None:
            self.hass.async_create_task(self.async_set_manual(self._manual_wanted))
        else:
            self._schedule()

    async def _finish(
        self,
        new: float,
        sp: float,
        charge_target: float | None,
        stable: bool = False,
        floor: float | None = None,
        need: float | None = None,
    ) -> None:
        """Applique les limites de la cible, choisit l'état, envoie si besoin."""
        c = self.coordinator
        wanted = new
        new, resting = self.apply_minimum(new, sp, need)
        new, idle = self.apply_start(new, sp, need)
        resting = resting or idle
        # Les modes normaux gardent la réserve d'écrêtage ; l'écrêtage, lui, peut s'en servir
        new, reason = c.feasible(new, charge_target, reserve=self.peak_reserve)
        capped, cap_state = self.apply_caps(new)
        if (
            cap_state == STATE_LOAD_EXCLUDED
            and need is not None
            and (0 < capped < self.discharge_power_min or (sp <= 0 < capped <= START_POWER and self.mode in MIN_POWER_MODES))
        ):
            capped, resting = 0.0, True  # ce qui reste à couvrir est sous le minimum
        if cap_state and not reason:
            reason = cap_state
        if resting and not reason:
            reason = STATE_BELOW_MINIMUM
        normal = capped
        capped, binding = self._apply_floor(capped, floor, charge_target)
        self._peak_track(binding, capped, normal)
        if binding:
            reason = STATE_PEAK_SHAVING
        new = round(capped / 10) * 10
        if reason:
            self._set_state(reason)
        elif self.mode == MODE_GRID_CHARGE:
            max_charge, _ = c.feasible(-1e9, charge_target)
            limited = new > max_charge + IMPORT_LIMIT_MARGIN and (self.last_grid or 0) >= self.grid_charge_target() - self.deadband
            self._set_state(STATE_IMPORT_LIMITED if limited else STATE_GRID_CHARGING)
        else:
            self._set_state(STATE_REGULATING)
        if not stable or new != round(wanted / 10) * 10:
            if new != sp:
                await self._send(new)
        self._notify()

    async def _send(self, watts: float) -> None:
        self._last_cmd = time.monotonic()
        sp = self.coordinator.power_setpoint
        # Consigne inchangée (repos renvoyé…) : aucune réponse du compteur à attendre (v1.8.0)
        self._last_dir = 0 if watts == sp else (1 if watts > sp else -1)
        if self.regulating:
            self.tuner.on_command(self._last_cmd, self.coordinator.battery_ac_power, watts, self._last_error)
        try:
            await self.coordinator.async_set_power(watts)
        except HomeAssistantError as err:
            self._set_state(STATE_ERROR)
            _LOGGER.warning("Régulation Zendure : %s", err)
