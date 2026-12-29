"""Critères d'acceptation v1.8.0 (écrêtage, réserve, une seule batterie, chauffage),
joués avec le vrai code de l'intégration en temps virtuel.

python3 tests/test_v180.py
"""
from __future__ import annotations

import asyncio
import logging
import statistics

import sim_world as w

AC = "10.0.0.1"   # batterie 1 : 3 modules, 8,64 kWh
ACP = "10.0.0.2"  # batterie 2 : 5 modules, 12 kWh
SPECS = {
    AC: dict(sn="AC001", product="solarFlow2400AC", packs=[5, 5, 5], soc=60, min_soc=5, ramp=500, dead=1.2),
    ACP: dict(sn="ACP01", product="solarFlow2400AC+", packs=[500, 350, 300, 350, 300], soc=40, min_soc=9, ramp=800, dead=0.8),
}
PH1, PH2, PH3 = "sensor.phase_1", "sensor.phase_2", "sensor.phase_3"
RESULTS: list[str] = []


def ok(msg: str) -> None:
    RESULTS.append(msg)
    print("ok ", msg)


async def select(hass, entry, key, option):
    await w.entity(hass, entry, key).async_select_option(option)


async def set_number(hass, entry, key, value):
    await w.entity(hass, entry, key).async_set_native_value(value)


def grid_since(world, t0):
    return [g for t, g, _ in world.log if t >= t0]


class Captured(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record):
        self.messages.append(record.getMessage())


# ------------------------------------------------------------------------------------------
async def s_peak_off_mode(loop):
    """Arrêt, puissance max 3 000 W, maison à 5 000 W : décharge ≈ 2 100 W en moins de 10 s."""
    hass, integ, bats, entries, _ = await w.setup(loop, {ACP: SPECS[ACP]})
    e, b = entries[ACP], bats[ACP]
    await select(hass, e, "operating_mode", "off")
    reg = e.runtime_data.regulator
    world = w.World(loop, hass, bats, noise=10)
    world.start()
    await asyncio.sleep(5)
    assert b.ac == 0 and reg.state == "off"
    await set_number(hass, e, "peak_limit", 3000)
    await asyncio.sleep(5)
    assert abs(b.ac) < 1, "arrêt, sous le seuil : rien ne bouge"
    t0 = loop.time()
    world.load = 5000
    await asyncio.sleep(10)
    late = [g for t, g, _ in world.log if t >= t0 + 8]
    assert max(late) <= 3000, f"compteur {max(late):.0f} W > 3 000 W après 8 s"
    assert 1950 <= b.ac <= 2250, f"décharge {b.ac:.0f} W, attendu ≈ 2 100 W"
    assert reg.state == "peak_shaving", reg.state
    await asyncio.sleep(50)
    tail = grid_since(world, loop.time() - 30)
    assert max(tail) <= 3000 and statistics.mean(tail) > 2700, (max(tail), statistics.mean(tail))
    energy = w.entity(hass, e, "peak_shaving_energy")
    assert energy.native_value > 0.025, energy.native_value
    assert energy.extra_state_attributes["this_month"] > 0.025
    ok(f"Arrêt + écrêtage 3 000 W, maison 5 000 W : décharge {b.ac:.0f} W en < 10 s, compteur ≤ 3 000 W, "
       f"état peak_shaving, {energy.native_value:.3f} kWh comptés")

    # Retour : 30 s sous 2 700 W → la consigne normale (0 W) revient, état « arrêt »
    t1 = loop.time()
    world.load = 2000
    await asyncio.sleep(20)
    assert reg.shaving, "l'écrêtage ne doit pas finir avant 30 s de calme"
    await asyncio.sleep(25)
    assert not reg.shaving and reg.state == "off", (reg.shaving, reg.state)
    assert abs(b.ac) < 5 and b.commands[-1][1] == 0, b.ac
    inj = [g for t, g, _ in world.log if t >= t1 + 5]
    assert min(inj) > -150, f"injection {min(inj):.0f} W pendant le retour"
    ok("Retour sous le seuil : écrêtage fini après 30 s sous 2 700 W, batterie à 0 W, pas d'injection")


async def s_peak_zero_no_change(loop):
    """Puissance max à 0 (défaut) : arrêt = rien, même avec une maison à 5 000 W."""
    hass, integ, bats, entries, _ = await w.setup(loop, {ACP: SPECS[ACP]})
    e, b = entries[ACP], bats[ACP]
    await select(hass, e, "operating_mode", "off")
    world = w.World(loop, hass, bats)
    world.start()
    world.load = 5000
    await asyncio.sleep(30)
    reg = e.runtime_data.regulator
    assert reg.peak_limit == 0 and not reg.peak_enabled and b.ac == 0 and reg.state == "off"
    assert w.entity(hass, e, "peak_shaving_energy").native_value == 0
    ok("Puissance max à 0 (défaut) : écrêtage désactivé, comportement de la v1.7")


async def s_peak_grid_charge(loop):
    """Charge réseau : la charge baisse d'abord, puis la batterie décharge."""
    cap = Captured()
    logging.getLogger().addHandler(cap)
    try:
        spec = {ACP: dict(SPECS[ACP], soc=50)}
        hass, integ, bats, entries, _ = await w.setup(loop, spec)
        e, b = entries[ACP], bats[ACP]
        reg = e.runtime_data.regulator
        await set_number(hass, e, "import_limit", 4500)
        await set_number(hass, e, "peak_limit", 3000)
        assert reg.import_limit == 3000, reg.import_limit
        assert any("ramenée" in m and "3000" in m for m in cap.messages), cap.messages
        assert w.entity(hass, e, "import_limit").native_value == 3000
        await set_number(hass, e, "import_limit", 4500)
        assert reg.import_limit == 3000
        ok("Limite de soutirage 4 500 W avec puissance max 3 000 W : ramenée à 3 000 W, message dans le journal")
    finally:
        logging.getLogger().removeHandler(cap)

    world = w.World(loop, hass, bats, noise=10)
    world.start()
    await select(hass, e, "operating_mode", "grid_charge")
    await asyncio.sleep(40)
    assert -2450 <= b.ac <= -2300, f"charge {b.ac:.0f} W (maison 400 W)"
    world.load = 2000
    await asyncio.sleep(30)
    charge = -b.ac
    g = grid_since(world, loop.time() - 10)
    assert 750 <= charge <= 1000, f"charge {charge:.0f} W, attendu ≈ 900 W"
    assert max(g) <= 3000, max(g)
    ok(f"Charge réseau, maison 400 → 2 000 W, puissance max 3 000 W : la charge baisse à {charge:.0f} W, compteur ≤ 3 000 W")
    world.load = 4000
    await asyncio.sleep(30)
    g = grid_since(world, loop.time() - 10)
    assert 1000 <= b.ac <= 1250, f"décharge {b.ac:.0f} W, attendu ≈ 1 100 W"
    assert max(g) <= 3000, max(g)
    assert reg.state == "peak_shaving", reg.state
    ok(f"Charge réseau, maison 4 000 W : charge à 0, décharge {b.ac:.0f} W, compteur ≤ 3 000 W")
    world.load = 400
    await asyncio.sleep(60)
    assert b.ac < -2300 and reg.state in ("grid_charging", "import_limited"), (b.ac, reg.state)
    ok("Charge réseau : la charge reprend quand la pointe est passée")


async def s_peak_reserve(loop):
    """Réserve 8 %, minimum 5 % : couplage intelligent arrêté à 13 % ; l'écrêtage va jusqu'à 5 %."""
    spec = {ACP: dict(SPECS[ACP], soc=13.8, min_soc=5)}
    hass, integ, bats, entries, _ = await w.setup(loop, spec)
    e, b = entries[ACP], bats[ACP]
    reg = e.runtime_data.regulator
    await set_number(hass, e, "peak_reserve", 8)
    attrs = w.entity(hass, e, "peak_reserve").extra_state_attributes
    assert attrs["peak_reserve_kwh"] == 0.96, attrs
    await select(hass, e, "operating_mode", "smart")
    world = w.World(loop, hass, bats, noise=10)
    world.start()
    world.load = 1000
    await asyncio.sleep(600)
    assert 12.9 <= b.soc <= 13.55, b.soc
    assert abs(b.ac) < 20 and reg.state == "soc_min_reached", (b.ac, reg.state)
    ok(f"Réserve 8 %, minimum 5 % : couplage intelligent arrêté à {b.soc:.1f} % (13 %), réserve 0,96 kWh affichée")
    await set_number(hass, e, "peak_limit", 3000)
    world.load = 5000
    await asyncio.sleep(120)
    assert 1950 <= b.ac <= 2250 and reg.state == "peak_shaving", (b.ac, reg.state)
    soc_mid = b.soc
    await asyncio.sleep(2700)
    assert 4.4 <= b.soc <= 5.5 and abs(b.ac) < 20, (b.soc, b.ac)
    ok(f"Pointe à 5 000 W : l'écrêtage puise dans la réserve ({soc_mid:.1f} % → {b.soc:.1f} %) et s'arrête au minimum de 5 %")


async def s_group_peak(loop):
    """Groupe de deux batteries, arrêt : l'écrêtage est réparti selon la stratégie."""
    hass, integ, bats, entries, g = await w.setup(loop, SPECS, group={"hosts": [AC, ACP], "options": {}})
    for e in entries.values():
        await select(hass, e, "operating_mode", "group")
    await select(hass, g, "operating_mode", "off")
    await set_number(hass, g, "peak_limit", 3000)
    world = w.World(loop, hass, bats, noise=10)
    world.start()
    world.load = 6000
    await asyncio.sleep(30)
    total = sum(b.ac for b in bats.values())
    gl = grid_since(world, loop.time() - 10)
    assert 2950 <= total <= 3250 and max(gl) <= 3000, (total, max(gl))
    assert all(b.ac > 300 for b in bats.values()), {k: b.ac for k, b in bats.items()}
    assert g.runtime_data.regulator.state == "peak_shaving"
    # Équilibrage des SOC : la batterie la plus pleine (60 %) fournit plus
    assert bats[AC].ac > bats[ACP].ac, {k: round(b.ac) for k, b in bats.items()}
    # Les batteries membres ignorent leur propre réglage : c'est le groupe qui écrête
    assert not entries[AC].runtime_data.regulator.peak_enabled
    ok(f"Groupe, maison 6 000 W : écrêtage {total:.0f} W réparti ({bats[AC].ac:.0f} W / {bats[ACP].ac:.0f} W), compteur ≤ 3 000 W")


async def _phases(loop, hass, bats, ph, host):
    """Trois phases : la batterie est branchée sur la phase 2."""
    while True:
        b = bats[host]
        hass.set_state(PH1, round(ph[0]))
        hass.set_state(PH2, round(ph[1] - b.ac))
        hass.set_state(PH3, round(ph[2]))
        await asyncio.sleep(1)


async def s_three_phase(loop):
    """Batterie sur la phase 2 avec son capteur : seule la phase 2 est écrêtée."""
    spec = {ACP: SPECS[ACP]}
    hass, integ, bats, entries, _ = await w.setup(loop, spec, options={"phase_sensor": PH2})
    e, b = entries[ACP], bats[ACP]
    reg = e.runtime_data.regulator
    await select(hass, e, "operating_mode", "off")
    await set_number(hass, e, "peak_limit", 3000)
    assert w.entity(hass, e, "peak_limit").extra_state_attributes["measured_on"] == "phase"
    ph = [300.0, 300.0, 300.0]
    world = w.World(loop, hass, bats, noise=5)
    world.start()
    loop.create_task(_phases(loop, hass, bats, ph, ACP))
    ph[1] = 4000
    world.load = sum(ph)
    await asyncio.sleep(20)
    assert 1000 <= b.ac <= 1250, f"décharge {b.ac:.0f} W, attendu ≈ 1 100 W"
    assert float(hass.states.get(PH2).state) <= 3000
    ok(f"Triphasé, phase 2 à 4 000 W : décharge {b.ac:.0f} W, phase 2 ≤ 3 000 W")
    ph[1], ph[0] = 300, 4000
    world.load = sum(ph)
    await asyncio.sleep(60)
    assert abs(b.ac) < 5 and not reg.shaving, (b.ac, reg.shaving)
    ok("Triphasé, phase 1 à 4 000 W : rien (la batterie ne peut pas aider une autre phase)")


async def s_group_three_phase(loop):
    """Groupe en triphasé : chaque batterie écrête sa propre phase."""
    hass, integ, bats, entries, g = await w.setup(loop, SPECS, group={"hosts": [AC, ACP], "options": {}})
    for host, ps in ((AC, PH1), (ACP, PH2)):
        e = entries[host]
        hass.config_entries.async_update_entry(e, options={**e.options, "phase_sensor": ps})
        await hass.config_entries.async_reload(e.entry_id)
    for e in entries.values():
        await select(hass, e, "operating_mode", "group")
    await select(hass, g, "operating_mode", "off")
    await set_number(hass, g, "peak_limit", 3000)
    assert w.entity(hass, g, "peak_limit").extra_state_attributes["measured_on"] == "phase"
    ph = [300.0, 4000.0, 300.0]
    world = w.World(loop, hass, bats, noise=5)
    world.load = sum(ph)
    world.start()

    async def phases():
        while True:
            hass.set_state(PH1, round(ph[0] - bats[AC].ac))
            hass.set_state(PH2, round(ph[1] - bats[ACP].ac))
            hass.set_state(PH3, round(ph[2]))
            await asyncio.sleep(1)

    loop.create_task(phases())
    await asyncio.sleep(30)
    assert 1000 <= bats[ACP].ac <= 1250 and abs(bats[AC].ac) < 20, {k: round(b.ac) for k, b in bats.items()}
    ok(f"Groupe en triphasé, phase 2 à 4 000 W : la batterie de la phase 2 fournit {bats[ACP].ac:.0f} W, l'autre rien")
    ph[0] = 4500
    world.load = sum(ph)
    await asyncio.sleep(30)
    assert 1500 <= bats[AC].ac <= 1750 and 1000 <= bats[ACP].ac <= 1250, {k: round(b.ac) for k, b in bats.items()}
    assert float(hass.states.get(PH1).state) <= 3000 and float(hass.states.get(PH2).state) <= 3000
    ok(f"Phases 1 et 2 au-dessus : chacune couverte par sa batterie ({bats[AC].ac:.0f} W / {bats[ACP].ac:.0f} W)")


async def s_three_phase_without_sensor(loop):
    """Sans capteur de phase : écrêtage sur le total, et la carte est prévenue."""
    hass, integ, bats, entries, _ = await w.setup(loop, {ACP: SPECS[ACP]})
    e = entries[ACP]
    await set_number(hass, e, "peak_limit", 3000)
    assert w.entity(hass, e, "peak_limit").extra_state_attributes["measured_on"] == "total"
    ok("Sans capteur de phase : écrêtage sur le total, attribut measured_on = total (avertissement de la carte)")


async def s_single_battery(loop):
    """Z7 : sous 720 W une seule batterie, les deux à partir de 1 200 W, 150 s entre deux changements."""
    specs = {AC: dict(SPECS[AC], soc=60), ACP: dict(SPECS[ACP], soc=60)}
    hass, integ, bats, entries, g = await w.setup(loop, specs, group={"hosts": [AC, ACP], "options": {}})
    for e in entries.values():
        await select(hass, e, "operating_mode", "group")
    hub = g.runtime_data
    sw = w.entity(hass, g, "single_battery_low_power")
    assert sw.is_on is False
    await sw.async_turn_on()
    await select(hass, g, "operating_mode", "smart")
    world = w.World(loop, hass, bats, noise=5)
    world.start()
    changes: list[tuple[float, bool]] = []

    async def watch():
        last = None
        while True:
            one = hub.single_member is not None
            if one != last:
                changes.append((loop.time(), one))
                last = one
            await asyncio.sleep(0.5)

    loop.create_task(watch())
    world.load = 200
    await asyncio.sleep(60)
    working = [k for k, b in bats.items() if abs(b.ac) > 20]
    assert len(working) == 1, {k: round(b.ac) for k, b in bats.items()}
    # 12 kWh au-dessus de 9 % contre 8,64 kWh au-dessus de 5 % : la batterie 2 a plus d'énergie
    assert working == [ACP], working
    assert sw.extra_state_attributes == {"active_battery": "Zendure solarFlow2400AC+"}
    ok("Une seule batterie, 200 W : seule la batterie qui a le plus d'énergie fournit")
    world.load = 1400
    await asyncio.sleep(170)
    assert all(abs(b.ac) > 100 for b in bats.values()), {k: round(b.ac) for k, b in bats.items()}
    ok("1 400 W : les deux batteries")
    world.load = 950
    await asyncio.sleep(200)
    assert all(abs(b.ac) > 100 for b in bats.values()), "entre 720 et 1 200 W : rien ne change"
    for load in (200, 1450, 150, 1500, 250):
        world.load = load
        await asyncio.sleep(60)
    await asyncio.sleep(200)
    gaps = [b[0] - a[0] for a, b in zip(changes[1:], changes[2:])]
    assert gaps and min(gaps) >= 149, (changes, gaps)
    ok(f"Changements une / deux batteries : {len(changes) - 1}, jamais deux en moins de 150 s (min {min(gaps):.0f} s)")
    world.load = 2000
    await asyncio.sleep(5)
    assert hub.single_member is None, "au-delà d'une batterie : les deux tout de suite"
    ok("Puissance hors de portée d'une seule batterie : les deux tout de suite, sans attendre 150 s")


async def s_single_battery_relay(loop):
    """Z7 : la batterie choisie arrive à son minimum → l'autre prend le relais sans coupure."""
    specs = {AC: dict(SPECS[AC], soc=6.4), ACP: dict(SPECS[ACP], soc=9.7)}
    hass, integ, bats, entries, g = await w.setup(loop, specs, group={"hosts": [AC, ACP], "options": {}})
    for e in entries.values():
        await select(hass, e, "operating_mode", "group")
    hub = g.runtime_data
    await w.entity(hass, g, "single_battery_low_power").async_turn_on()
    await select(hass, g, "operating_mode", "smart")
    world = w.World(loop, hass, bats, noise=5)
    world.start()
    world.load = 200
    await asyncio.sleep(60)
    first = hub.single_member
    assert first == entries[ACP].entry_id, first
    await asyncio.sleep(900)
    assert hub.single_member == entries[AC].entry_id, hub.single_member
    assert bats[AC].ac > 150 and abs(bats[ACP].ac) < 10, {k: round(b.ac) for k, b in bats.items()}
    g_all = [x[1] for x in world.log[60:]]
    worst = sorted(g_all)[-5]  # 5e plus forte valeur : le bruit ponctuel n'entre pas en compte
    assert worst < 220, worst
    ok(f"Batterie choisie à son minimum : l'autre prend le relais (compteur max {worst:.0f} W pendant le passage)")


async def s_heating(loop):
    """Z8 : chauffage actif → énergie chargée et stock inchangés, énergie prise au réseau augmentée."""
    hass, integ, bats, entries, _ = await w.setup(loop, {ACP: SPECS[ACP]})
    e, b = entries[ACP], bats[ACP]
    world = w.World(loop, hass, bats, noise=5)
    world.start()
    await set_number(hass, e, "power_setpoint", -800)
    await asyncio.sleep(120)
    charged = w.entity(hass, e, "energy_charged")
    grid_in = w.entity(hass, e, "energy_grid_input")
    from_grid = w.entity(hass, e, "energy_charged_grid")
    c0, g0, p0 = charged.native_value, grid_in.native_value, from_grid.native_value
    assert c0 > 0.01 and g0 > 0.01
    b.heat = 1
    await asyncio.sleep(1800)
    c1, g1, p1 = charged.native_value, grid_in.native_value, from_grid.native_value
    assert abs(c1 - c0) < 0.005, (c0, c1)
    assert abs(p1 - p0) < 0.005, (p0, p1)
    assert g1 - g0 > 0.35, (g0, g1)
    b.heat = 0
    await asyncio.sleep(600)
    assert charged.native_value - c1 > 0.1
    ok(f"Chauffage des modules : énergie chargée inchangée ({c0:.3f} → {c1:.3f} kWh), réseau +{g1 - g0:.2f} kWh ; reprise ensuite")


def unit_dispatch_floors() -> None:
    from zendure_local import dispatch as dsp  # chargé par sim_world

    a = dsp.Member("a", soc=50, capacity=8.6, max_charge=2400, max_discharge=2400)
    b = dsp.Member("b", soc=50, capacity=12, max_charge=2400, max_discharge=2400)
    parts = dsp.dispatch(1500, [a, b], dsp.SOC_BALANCE, floors={"a": 1100})
    assert parts["a"] >= 1100 and abs(sum(parts.values()) - 1500) < 1e-6, parts
    parts = dsp.dispatch(-2000, [a, b], dsp.SIMULTANEOUS, floors={"a": -300})
    assert parts["a"] >= -300 and parts["a"] <= 0, parts
    circuit = dsp.Circuit({"a", "b"}, 1200)
    parts = dsp.dispatch(2000, [a, b], dsp.SIMULTANEOUS, circuits=[circuit], floors={"a": 1500})
    assert sum(parts.values()) <= 1200 + 1e-6, parts
    ok("Répartition avec part minimale par phase : minimum donné, charge bornée, circuit respecté")


SCENARIOS = [
    s_peak_zero_no_change, s_peak_off_mode, s_peak_grid_charge, s_peak_reserve, s_group_peak,
    s_three_phase, s_group_three_phase, s_three_phase_without_sensor, s_single_battery, s_single_battery_relay, s_heating,
]

if __name__ == "__main__":
    import sys
    only = sys.argv[1:]
    for sc in SCENARIOS:
        if only and sc.__name__ not in only:
            continue
        w.run(sc)
    if not only or "unit_dispatch_floors" in only:
        unit_dispatch_floors()
    print(f"\n{len(RESULTS)} vérifications OK")
