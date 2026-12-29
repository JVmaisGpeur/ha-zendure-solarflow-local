"""Critères d'acceptation v1.10.0 (moins de bascules), joués avec le vrai code en temps virtuel.

python3 tests/test_v1100.py
"""
from __future__ import annotations

import asyncio

import sim_world as w
from test_v190 import A, B, SPECS, power, start

RESULTS: list[str] = []


def ok(msg: str) -> None:
    RESULTS.append(msg)
    print("ok ", msg)


def switches(world, t0=0.0) -> int:
    """Passages charge / repos / décharge, toutes batteries (ce qui peut faire claquer un relais)."""
    n, last = 0, {}
    for t, _, bats in world.log:
        for k, (ac, _soc) in bats.items():
            state = 0 if abs(ac) < 5 else (1 if ac > 0 else -1)
            if t >= t0 and k in last and last[k] != state:
                n += 1
            last[k] = state
    return n


async def s_start(loop):
    """Au repos : rien sous 50 W ; en marche : même un petit besoin est suivi."""
    hass, e, bats, world = await start(loop)
    reg = e.runtime_data.regulator
    world.noise = 3
    world.load = 35
    await asyncio.sleep(90)
    assert abs(power(bats)) < 5 and reg.state == "below_minimum", (power(bats), reg.state)
    world.load = 120
    await asyncio.sleep(40)
    assert 80 <= power(bats) <= 150 and reg.state == "regulating", (power(bats), reg.state)
    world.load = 30
    await asyncio.sleep(40)
    assert 10 <= power(bats) <= 60, power(bats)
    world.load, world.solar = 100, 135
    await asyncio.sleep(90)
    assert abs(power(bats)) < 5, f"35 W de surplus : pas de changement de sens ({power(bats):.0f} W)"
    ok("Départ au-dessus de 50 W seulement ; en marche, 30 W restent couverts ; pas d'inversion pour 35 W")


async def s_wait(loop):
    """Avant de charger : 2 s, puis 60 s si c'est arrivé il y a moins de 5 minutes. Décharge immédiate."""
    hass, e, bats, world = await start(loop)
    c = e.runtime_data
    world.noise = 3

    async def delay(cond, limit=120):
        t0 = loop.time()
        while not cond():
            assert loop.time() - t0 < limit, "jamais atteint"
            await asyncio.sleep(0.2)
        return loop.time() - t0

    world.load = 400
    await asyncio.sleep(400)
    world.load, world.solar = 100, 700
    first = await delay(lambda: c.power_setpoint < 0)
    assert 2 <= first <= 12, first
    await asyncio.sleep(60)
    world.load = 1400
    back = await delay(lambda: c.power_setpoint > 0)
    assert back <= 8, back
    await asyncio.sleep(20)
    world.load = 100
    again = await delay(lambda: c.power_setpoint < 0)
    assert 58 <= again <= 75, again
    world.load = 1400
    await asyncio.sleep(400)
    world.load = 100
    later = await delay(lambda: c.power_setpoint < 0)
    assert later <= 12, later
    ok(f"Avant de charger : {first:.0f} s, {again:.0f} s si c'est récent, {later:.0f} s après 5 minutes ; décharge en {back:.0f} s")


async def s_not_concerned(loop):
    """Manuel, charge réseau : ni seuil, ni attente. Stocker le solaire : pas d'attente."""
    hass, e, bats, world = await start(loop, "manual")
    c = e.runtime_data
    world.noise = 3
    await w.entity(hass, e, "power_setpoint").async_set_native_value(30)
    await asyncio.sleep(10)
    assert 25 <= power(bats) <= 35, power(bats)
    await w.entity(hass, e, "power_setpoint").async_set_native_value(-30)
    await asyncio.sleep(5)
    assert -35 <= power(bats) <= -25, power(bats)
    world.load = 200
    await w.entity(hass, e, "import_limit").async_set_native_value(1500)
    await w.entity(hass, e, "operating_mode").async_select_option("grid_charge")
    await asyncio.sleep(30)
    assert power(bats) < -1000, power(bats)
    ok("Consigne manuelle de 30 W et charge réseau : appliquées comme avant, sans attente")


async def s_single_soc(loop):
    """Une seule batterie : la plus pleine décharge, la plus vide charge ; échange après 3 points d'écart."""
    from test_v180 import select

    specs = {A: dict(SPECS[A], soc=70), B: dict(SPECS[B], soc=66)}
    hass, _, bats, entries, g = await w.setup(loop, specs, group={"hosts": [A, B]})
    for e in entries.values():
        await select(hass, e, "operating_mode", "group")
    hub = g.runtime_data
    await w.entity(hass, g, "single_battery_low_power").async_turn_on()
    await select(hass, g, "operating_mode", "smart")
    world = w.World(loop, hass, bats, noise=5)
    world.start()
    world.load = 500
    await asyncio.sleep(60)
    # B a plus d'énergie en kWh, mais A a le niveau le plus haut
    assert hub.single_member == entries[A].entry_id and abs(bats[B].ac) < 5, {k: round(b.ac) for k, b in bats.items()}
    world.load, world.solar = 100, 600
    await asyncio.sleep(120)
    assert hub.single_member == entries[B].entry_id and bats[B].ac < -400 and abs(bats[A].ac) < 5, {k: round(b.ac) for k, b in bats.items()}
    ok("Une seule batterie : 70 % décharge avant 66 %, et c'est la plus basse qui charge")
    world.load, world.solar = 500, 0
    await asyncio.sleep(200)
    assert hub.single_member == entries[A].entry_id
    bats[A].soc = bats[B].soc - 2
    await asyncio.sleep(200)
    assert hub.single_member == entries[A].entry_id, "2 points d'écart : pas d'échange"
    bats[A].soc = bats[B].soc - 5
    await asyncio.sleep(30)
    assert hub.single_member == entries[B].entry_id and bats[B].ac > 400, {k: round(b.ac) for k, b in bats.items()}
    ok("Échange de batterie seulement au-delà de 3 points d'écart")


async def noon(loop, single=True):
    """Midi d'hiver : la production suit presque la maison, un appareil de 350 W démarre souvent."""
    from test_v180 import select

    specs = {A: dict(SPECS[A], soc=62), B: dict(SPECS[B], soc=60)}
    hass, _, bats, entries, g = await w.setup(loop, specs, group={"hosts": [A, B]})
    for e in entries.values():
        await select(hass, e, "operating_mode", "group")
    if single:
        await w.entity(hass, g, "single_battery_low_power").async_turn_on()
    await select(hass, g, "operating_mode", "smart")
    world = w.World(loop, hass, bats, noise=12)
    world.start()
    world.load = 300
    for i in range(24):  # 24 × 4 minutes
        world.solar = 300 + (25, -20, 40, 10, 90, -30)[i % 6]
        await asyncio.sleep(195)
        world.extra = 350
        await asyncio.sleep(45)
        world.extra = 0
    grid = [g_ for _, g_, _ in world.log]
    imported = sum(max(0, x) for x in grid) / 3600000
    exported = sum(max(0, -x) for x in grid) / 3600000
    return switches(world), imported, exported


async def s_noon(loop):
    n, imported, exported = await noon(loop)
    assert n <= 100, n
    assert imported < 0.12 and exported < 0.12, (imported, exported)
    ok(f"Production proche de la consommation, 96 minutes : {n} changements d'état, réseau {imported:.2f} kWh, injection {exported:.2f} kWh")


SCENARIOS = [s_start, s_wait, s_not_concerned, s_single_soc, s_noon]

if __name__ == "__main__":
    import sys

    only = sys.argv[1:]
    for sc in SCENARIOS:
        if not only or sc.__name__ in only:
            w.run(sc)
    print(f"\n{len(RESULTS)} vérifications OK")
