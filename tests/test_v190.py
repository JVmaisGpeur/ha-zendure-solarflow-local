"""Critères d'acceptation v1.9.0 (puissances minimales), joués avec le vrai code en temps virtuel.

python3 tests/test_v190.py
"""
from __future__ import annotations

import asyncio
import statistics

import sim_world as w

A, B = "10.0.0.1", "10.0.0.2"
SPECS = {
    A: dict(sn="AC001", product="solarFlow2400AC", packs=[5, 5, 5], soc=60, min_soc=5, ramp=500, dead=1.2),
    B: dict(sn="ACP01", product="solarFlow2400AC+", packs=[500, 350, 300, 350, 300], soc=50, min_soc=9, ramp=800, dead=0.8),
}
RESULTS: list[str] = []


def ok(msg: str) -> None:
    RESULTS.append(msg)
    print("ok ", msg)


async def start(loop, mode="smart", hosts=(B,), group=False, **settings):
    hass, _, bats, entries, g = await w.setup(loop, {h: SPECS[h] for h in hosts}, group={"hosts": list(hosts)} if group else None)
    e = g if group else entries[hosts[0]]
    for key, value in settings.items():
        await w.entity(hass, e, key).async_set_native_value(value)
    await w.entity(hass, e, "operating_mode").async_select_option(mode)
    world = w.World(loop, hass, bats, noise=10)
    world.start()
    return hass, e, bats, world


def power(bats):
    return sum(b.ac for b in bats.values())


async def s_default(loop):
    """Valeurs par défaut (0 W) : un petit besoin est couvert comme avant."""
    hass, e, bats, world = await start(loop)
    reg = e.runtime_data.regulator
    assert reg.charge_power_min == reg.discharge_power_min == 0
    world.load = 120
    await asyncio.sleep(60)
    assert 60 <= power(bats) <= 170, power(bats)
    world.load, world.solar = 100, 260
    await asyncio.sleep(60)
    assert -210 <= power(bats) <= -100, power(bats)
    ok("Sans réglage : petites puissances couvertes comme avant")


async def s_charge(loop):
    """Minimum de charge 300 W : surplus de 200 W ignoré, 400 W pris, arrêt sous le minimum."""
    hass, e, bats, world = await start(loop, charge_power_min=300)
    reg = e.runtime_data.regulator
    world.noise = 4
    world.load, world.solar = 200, 400
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5 and reg.state == "below_minimum", (power(bats), reg.state)
    world.solar = 530  # 330 W : entre le minimum et le redémarrage
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5, power(bats)
    world.solar = 620
    await asyncio.sleep(40)
    assert -460 <= power(bats) <= -360 and reg.state == "regulating", (power(bats), reg.state)
    world.solar = 530  # en marche : 330 W reste au-dessus du minimum
    await asyncio.sleep(40)
    assert -390 <= power(bats) <= -290, power(bats)
    n = len(bats[B].commands)
    world.solar = 400
    await asyncio.sleep(6)
    assert -330 <= power(bats) <= -270, f"creux bref : reste au minimum ({power(bats):.0f} W)"
    await asyncio.sleep(120)
    assert abs(power(bats)) < 5 and reg.state == "below_minimum", (power(bats), reg.state)
    assert len(bats[B].commands) - n <= 4, bats[B].commands[n:]
    ok("Charge minimale 300 W : 200 W ignorés, 420 W pris, 330 W gardés en marche, arrêt après 10 s sous le minimum, sans va-et-vient")


async def s_discharge(loop):
    """Minimum de décharge 200 W, avec changement de sens."""
    hass, e, bats, world = await start(loop, discharge_power_min=200)
    reg = e.runtime_data.regulator
    world.load = 150
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5 and reg.state == "below_minimum", (power(bats), reg.state)
    world.load = 900
    await asyncio.sleep(40)
    assert 820 <= power(bats) <= 960, power(bats)
    world.load, world.solar = 100, 260  # le minimum de charge n'est pas réglé : 160 W pris
    await asyncio.sleep(60)
    assert -210 <= power(bats) <= -100, power(bats)
    ok("Décharge minimale 200 W : 150 W laissés au réseau, 900 W couverts, charge non concernée")


async def s_limits(loop):
    """Le plafond, l'exclusion d'un appareil et le SOC passent avant le minimum."""
    hass, e, bats, world = await start(loop, charge_power_min=800, charge_power_limit=500, discharge_power_min=300)
    reg = e.runtime_data.regulator
    world.load, world.solar = 100, 1500
    await asyncio.sleep(40)
    assert -520 <= power(bats) <= -480, power(bats)
    world.load, world.solar = 1200, 0
    await w.entity(hass, e, "excluded_power").async_set_native_value(1000)
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5, f"200 W à couvrir, sous le minimum : {power(bats):.0f} W"
    await w.entity(hass, e, "excluded_power").async_set_native_value(0)
    bats[B].soc = 9
    await asyncio.sleep(60)
    assert power(bats) <= 5 and reg.state != "below_minimum", (power(bats), reg.state)
    ok("Plafond 500 W avant un minimum de 800 W ; appareil exclu et SOC minimum respectés")


async def s_not_concerned(loop):
    """Charge réseau, manuel et écrêtage ne sont pas concernés."""
    hass, e, bats, world = await start(loop, "grid_charge", charge_power_min=1000, discharge_power_min=1000)
    reg = e.runtime_data.regulator
    await w.entity(hass, e, "import_limit").async_set_native_value(1000)
    world.load = 700
    await asyncio.sleep(60)
    assert -350 <= power(bats) <= -200, power(bats)
    await w.entity(hass, e, "operating_mode").async_select_option("manual")
    await w.entity(hass, e, "power_setpoint").async_set_native_value(-200)
    await asyncio.sleep(20)
    assert -220 <= power(bats) <= -180, power(bats)
    await w.entity(hass, e, "peak_limit").async_set_native_value(3000)
    await w.entity(hass, e, "operating_mode").async_select_option("smart_charge")
    world.load = 3300
    await asyncio.sleep(20)
    assert 250 <= power(bats) <= 700 and reg.state == "peak_shaving", (power(bats), reg.state)
    await asyncio.sleep(40)  # le minimum ne maintient pas la décharge dans un mode qui charge seulement
    assert 350 <= power(bats) <= 520, power(bats)
    world.load = 1500
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5, power(bats)
    ok("Charge réseau 300 W, manuel 200 W et écrêtage de 400 W malgré un minimum de 1 000 W")


async def s_solar_mode(loop):
    """« Stocker le solaire » avec capteur : production sous le minimum ignorée."""
    hass, _, bats, entries, _ = await w.setup(loop, {B: SPECS[B]}, options={"solar_sensor": w.SOLAR})
    e = entries[B]
    await w.entity(hass, e, "charge_power_min").async_set_native_value(400)
    await w.entity(hass, e, "operating_mode").async_select_option("solar")
    world = w.World(loop, hass, bats, noise=10)
    world.start()
    world.load, world.solar = 900, 250
    await asyncio.sleep(40)
    assert abs(power(bats)) < 5, power(bats)
    world.solar = 700
    await asyncio.sleep(30)
    assert -740 <= power(bats) <= -660, power(bats)
    ok("Stocker le solaire : 250 W ignorés, 700 W chargés")


async def s_group(loop):
    """Groupe : le minimum vaut pour le total ; pilote disparu : retour à « sans effet »."""
    hass, e, bats, world = await start(loop, hosts=(A, B), group=True)
    ext = e.runtime_data.external
    ext.async_set(True, "Pilote de test", ["charge_power_min"])
    await w.entity(hass, e, "charge_power_min").async_set_native_value(600)
    world.load, world.solar = 100, 600
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5, power(bats)
    world.solar = 1300
    await asyncio.sleep(40)
    settled = [g for t, g, _ in world.log if t >= loop.time() - 15]
    assert abs(statistics.mean(settled)) < 60, statistics.mean(settled)
    world.solar = 600
    await asyncio.sleep(60)
    assert abs(power(bats)) < 5, power(bats)
    ext.async_set(False)
    await asyncio.sleep(40)
    assert e.runtime_data.regulator.charge_power_min == 0 and -560 <= power(bats) <= -440, power(bats)
    ok("Groupe : minimum de 600 W sur le total ; pilote retiré : 0 W, surplus de 500 W repris")


SCENARIOS = [s_default, s_charge, s_discharge, s_limits, s_not_concerned, s_solar_mode, s_group]

if __name__ == "__main__":
    import sys

    only = sys.argv[1:]
    for sc in SCENARIOS:
        if not only or sc.__name__ in only:
            w.run(sc)
    print(f"\n{len(RESULTS)} vérifications OK")
