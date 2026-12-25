"""Chargement réel dans Home Assistant : assistant, entités, options, groupe.

Les batteries sont simulées (API locale remplacée) : aucun accès réseau.
Ignoré si Home Assistant et pytest-homeassistant-custom-component ne sont pas installés
(lancé par le job CI « home-assistant », sous Linux).
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

import voluptuous_serialize  # noqa: E402
from homeassistant import config_entries  # noqa: E402
from homeassistant.const import EVENT_HOMEASSISTANT_STOP  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import config_validation as cv  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

DOMAIN = "zendure_local"
REPO_COMPONENTS = str(Path(__file__).resolve().parent.parent / "custom_components")

# Adresses réservées à la documentation (RFC 5737) et numéros de série fictifs
BATTERIES = {
    "192.0.2.10": {"sn": "TESTSN0001", "product": "solarFlow2400AC+"},
    "192.0.2.11": {"sn": "TESTSN0002", "product": "solarFlow800Pro"},
}
WRITES: list[tuple[str, dict]] = []


def _report(host: str) -> dict:
    b = BATTERIES[host]
    return {
        "sn": b["sn"], "product": b["product"], "version": 4,
        "properties": {
            "electricLevel": 55, "minSoc": 100, "socSet": 1000,
            "outputHomePower": 0, "gridInputPower": 0, "packInputPower": 0, "outputPackPower": 0,
            "acMode": 1, "inputLimit": 0, "outputLimit": 0, "chargeMaxLimit": 2400,
            "inverseMaxPower": 2400, "chargeAvailPower": 0, "dischargeAvailPower": 0,
            "derateFlag": 0, "is_error": 0, "hyperTmp": 3031, "packNum": 1,
            "remainOutTime": 59940, "packState": 0, "socStatus": 0, "batCalTime": 43200,
        },
        "packData": [{"sn": "P0", "packType": 500, "socLevel": 55, "maxTemp": 2971,
                      "totalVol": 5080, "batcur": 0, "maxVol": 340, "minVol": 334}],
    }


async def _fake_get_report(self) -> dict:
    return _report(self.host)


async def _fake_write(self, sn: str, properties: dict) -> None:
    WRITES.append((sn, dict(properties)))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(caplog, recorder_mock, enable_custom_integrations, mock_async_zeroconf, hass):
    """L'historique (recorder) doit être prêt avant Home Assistant ; zeroconf est simulé.

    L'outil de test charge son propre paquet custom_components : on y ajoute le nôtre.
    """
    import custom_components
    from homeassistant import loader

    if REPO_COMPONENTS not in list(custom_components.__path__):
        custom_components.__path__.append(REPO_COMPONENTS)
    hass.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)
    WRITES.clear()
    from custom_components.zendure_local.api import ZendureApi

    with (
        patch.object(ZendureApi, "async_get_report", _fake_get_report),
        patch.object(ZendureApi, "async_write", _fake_write),
        patch("custom_components.zendure_local.config_flow.async_find_batteries", AsyncMock(return_value=[])),
    ):
        yield
    _aucune_erreur(caplog)

def _aucune_erreur(caplog) -> None:
    """Une erreur consignée (même attrapée) fait échouer le test."""
    erreurs = [f"{r.name}: {r.getMessage()}" for r in caplog.get_records("call") if r.levelno >= logging.ERROR]
    assert not erreurs, erreurs



def _ecran(r, step_id: str | None = None):
    """Vérifie l'écran affiché et sérialise son formulaire comme le fait l'interface."""
    if step_id is not None:
        assert r.get("step_id") == step_id, (r.get("step_id"), r.get("errors"), r.get("reason"))
    if r["type"] is FlowResultType.FORM:
        assert not r.get("errors"), r["errors"]
        if r.get("data_schema") is not None:
            voluptuous_serialize.convert(r["data_schema"], custom_serializer=cv.custom_serializer)
    return r


def _capteurs_fictifs(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.puissance_reseau", "350", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set("sensor.production_solaire", "0", {"device_class": "power", "unit_of_measurement": "W"})


async def _ajouter_batterie(hass: HomeAssistant, host: str):
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "user"
    assert "battery" in r["menu_options"]
    r = _ecran(await flow.async_configure(r["flow_id"], {"next_step_id": "battery"}), "battery")
    r = _ecran(await flow.async_configure(r["flow_id"], {"host": host}), "sensors")
    r = await flow.async_configure(r["flow_id"], {
        "grid_sensor": "sensor.puissance_reseau", "invert_grid": False,
        "solar_sensor": "sensor.production_solaire"})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    return r["result"]


def _entites(hass: HomeAssistant, entry) -> dict[str, str]:
    reg = er.async_get(hass)
    return {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}


async def _tout_decharger(hass: HomeAssistant) -> None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is config_entries.ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_batterie_assistant_et_chargement(hass: HomeAssistant) -> None:
    _capteurs_fictifs(hass)
    entry = await _ajouter_batterie(hass, "192.0.2.10")
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert entry.unique_id == "TESTSN0001"
    assert entry.title == "Zendure SolarFlow 2400 AC Plus"

    ents = _entites(hass, entry)
    assert len(ents) > 10, sorted(ents)
    soc = [e for u, e in ents.items() if u.startswith("TESTSN0001_") and "level" in u.lower()]
    assert soc, sorted(ents)
    etat = hass.states.get(soc[0])
    assert etat is not None and float(etat.state) == 55, etat
    assert hass.services.has_service(DOMAIN, "set_external_control")

    # Même batterie une seconde fois : refusée
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "battery"})
    r = await flow.async_configure(r["flow_id"], {"host": "192.0.2.10"})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "already_configured"
    await _tout_decharger(hass)


async def test_batterie_options(hass: HomeAssistant) -> None:
    _capteurs_fictifs(hass)
    entry = await _ajouter_batterie(hass, "192.0.2.10")
    opts = hass.config_entries.options
    r = _ecran(await opts.async_init(entry.entry_id), "init")
    noms = {str(k) for k in r["data_schema"].schema}
    assert {"min_soc", "max_soc", "limits", "advanced"} <= noms, noms

    r = await opts.async_configure(r["flow_id"], {
        "min_soc": 15, "max_soc": 100, "grid_sensor": "sensor.puissance_reseau", "invert_grid": False,
        "limits": {"max_charge_power": 1200, "capacity": 2.4}, "advanced": {}})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    assert ("TESTSN0001", {"minSoc": 150}) in WRITES, WRITES
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["max_charge_power"] == 1200
    assert entry.options["scan_interval"] == 10
    assert entry.state is config_entries.ConfigEntryState.LOADED
    await _tout_decharger(hass)


async def test_groupe_assistant_et_options(hass: HomeAssistant) -> None:
    _capteurs_fictifs(hass)
    b1 = await _ajouter_batterie(hass, "192.0.2.10")
    b2 = await _ajouter_batterie(hass, "192.0.2.11")

    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert "group" in r["menu_options"], r["menu_options"]
    r = _ecran(await flow.async_configure(r["flow_id"], {"next_step_id": "group"}), "group")
    r = await flow.async_configure(r["flow_id"], {"name": "Batteries", "members": [b1.entry_id, b2.entry_id]})
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "circuit"
    r = _ecran(await flow.async_configure(r["flow_id"], {"next_step_id": "circuit_shared"}), "circuit_shared")
    r = _ecran(await flow.async_configure(r["flow_id"], {"circuit_preset": "3600"}), "sensors")
    r = await flow.async_configure(r["flow_id"], {"grid_sensor": "sensor.puissance_reseau", "invert_grid": False})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    group = r["result"]
    await hass.async_block_till_done()
    assert group.state is config_entries.ConfigEntryState.LOADED
    assert group.options["circuit_a_limit"] == 3600
    assert set(group.options["circuit_a_members"]) == {b1.entry_id, b2.entry_id}
    ents = _entites(hass, group)
    assert any(u.startswith(f"group_{group.entry_id}_") for u in ents), sorted(ents)

    opts = hass.config_entries.options
    r = _ecran(await opts.async_init(group.entry_id), "init")
    r = await opts.async_configure(r["flow_id"], {
        "members": [b1.entry_id, b2.entry_id], "grid_sensor": "sensor.puissance_reseau", "invert_grid": False,
        "priority": {"priority_order_1": b2.entry_id}, "circuits": {}, "advanced": {}})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    group = hass.config_entries.async_get_entry(group.entry_id)
    assert group.options["priority_order"] == [b2.entry_id]
    assert group.state is config_entries.ConfigEntryState.LOADED
    await _tout_decharger(hass)


async def test_arret_home_assistant(hass: HomeAssistant) -> None:
    """v1.7.2 : en mode automatique, la batterie est mise au repos à l'arrêt de Home Assistant."""
    _capteurs_fictifs(hass)
    entry = await _ajouter_batterie(hass, "192.0.2.10")
    mode = next(e for u, e in _entites(hass, entry).items() if u.endswith("operating_mode"))
    await hass.services.async_call("select", "select_option", {"entity_id": mode, "option": "smart"}, blocking=True)
    await hass.async_block_till_done()
    consignes = [p for _, p in WRITES if "outputLimit" in p]
    assert consignes and consignes[-1]["outputLimit"] > 250, WRITES  # 350 W soutirés

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    consignes = [p for _, p in WRITES if "outputLimit" in p]
    assert consignes[-1]["outputLimit"] == 0 and consignes[-1]["inputLimit"] == 0, WRITES
    assert hass.states.get(mode).state == "smart"
    await _tout_decharger(hass)


async def test_ecretage(hass: HomeAssistant) -> None:
    """v1.8.0 : en mode arrêt, une pointe au-delà de la puissance maximale fait décharger."""
    _capteurs_fictifs(hass)
    hass.states.async_set("sensor.phase_2", "300", {"device_class": "power", "unit_of_measurement": "W"})
    entry = await _ajouter_batterie(hass, "192.0.2.10")
    opts = hass.config_entries.options
    r = _ecran(await opts.async_init(entry.entry_id), "init")
    assert "phase_sensor" in {str(k) for k in r["data_schema"].schema}
    r = await opts.async_configure(r["flow_id"], {
        "min_soc": 10, "max_soc": 100, "grid_sensor": "sensor.puissance_reseau", "invert_grid": False,
        "phase_sensor": "sensor.phase_2", "limits": {}, "advanced": {}})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["phase_sensor"] == "sensor.phase_2"

    ents = _entites(hass, entry)
    mode = next(e for u, e in ents.items() if u.endswith("operating_mode"))
    limite = next(e for u, e in ents.items() if u.endswith("_peak_limit"))
    reserve = next(e for u, e in ents.items() if u.endswith("_peak_reserve"))
    energie = next(e for u, e in ents.items() if u.endswith("_peak_shaving_energy"))
    etat = next(e for u, e in ents.items() if u.endswith("_regulation_state"))
    await hass.services.async_call("select", "select_option", {"entity_id": mode, "option": "off"}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": limite, "value": 3000}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": reserve, "value": 8}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(limite).attributes["measured_on"] == "phase"
    assert hass.states.get(reserve).attributes["peak_reserve_kwh"] == 0.19  # 8 % de 2,4 kWh
    WRITES.clear()
    # Le délai minimum entre deux calculs est écoulé (l'horloge du test n'avance pas seule)
    entry.runtime_data.regulator._last_run = -1e9
    hass.states.async_set("sensor.phase_2", "4000", {"device_class": "power", "unit_of_measurement": "W"})
    await hass.async_block_till_done()
    consignes = [p for _, p in WRITES if "outputLimit" in p]
    assert consignes and consignes[-1]["outputLimit"] == 1100, WRITES
    assert hass.states.get(etat).state == "peak_shaving"
    assert hass.states.get(energie) is not None
    await _tout_decharger(hass)


async def test_groupe_une_seule_batterie(hass: HomeAssistant) -> None:
    """v1.8.0 : interrupteur du groupe « Une seule batterie à faible puissance », désactivé par défaut."""
    _capteurs_fictifs(hass)
    b1 = await _ajouter_batterie(hass, "192.0.2.10")
    b2 = await _ajouter_batterie(hass, "192.0.2.11")
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = _ecran(await flow.async_configure(r["flow_id"], {"next_step_id": "group"}), "group")
    r = await flow.async_configure(r["flow_id"], {"name": "Batteries", "members": [b1.entry_id, b2.entry_id]})
    if r["type"] is FlowResultType.MENU:
        r = await flow.async_configure(r["flow_id"], {"next_step_id": "circuit_separate"})
    if r["type"] is FlowResultType.FORM and r.get("step_id") == "sensors":
        r = await flow.async_configure(r["flow_id"], {"grid_sensor": "sensor.puissance_reseau", "invert_grid": False})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    group = r["result"]
    ents = _entites(hass, group)
    switch = next(e for u, e in ents.items() if u.endswith("_single_battery_low_power"))
    assert hass.states.get(switch).state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch}, blocking=True)
    assert hass.states.get(switch).state == "on"
    assert group.runtime_data.single_low_power is True
    await _tout_decharger(hass)


async def test_puissances_minimales(hass: HomeAssistant) -> None:
    """v1.9.0 : puissances minimales créées sans effet, réglables, bornées par la batterie."""
    _capteurs_fictifs(hass)
    entry = await _ajouter_batterie(hass, "192.0.2.10")
    ents = _entites(hass, entry)
    for cle in ("charge_power_min", "discharge_power_min"):
        ent = next(e for u, e in ents.items() if u.endswith(f"_{cle}"))
        etat = hass.states.get(ent)
        assert float(etat.state) == 0 and etat.attributes["max"] > 0, etat
        await hass.services.async_call("number", "set_value", {"entity_id": ent, "value": 300}, blocking=True)
        assert float(hass.states.get(ent).state) == 300
        assert getattr(entry.runtime_data.regulator, cle) == 300
    await _tout_decharger(hass)


async def test_suppression_sans_reste(hass: HomeAssistant, hass_storage) -> None:
    """v1.9.1 : les mesures enregistrées et les messages Réparations partent avec la batterie."""
    from datetime import timedelta

    from homeassistant.helpers import issue_registry as ir
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    _capteurs_fictifs(hass)
    entry = await _ajouter_batterie(hass, "192.0.2.10")
    cles = [f"{DOMAIN}.{nom}.{entry.entry_id}" for nom in ("provenance", "tuner")]

    # Rechargement (et donc mise à jour) : les mesures sont gardées
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert all(c in hass_storage for c in cles), sorted(hass_storage)

    for nom in ("unknown_pack", "calibration_stuck"):
        ir.async_create_issue(
            hass, DOMAIN, f"{nom}_{entry.entry_id}", is_fixable=False,
            severity=ir.IssueSeverity.WARNING, translation_key="unknown_pack_type",
            translation_placeholders={"battery": "Test", "types": "0"})
    entry.runtime_data.provenance._store.async_delay_save(entry.runtime_data.provenance.state.as_dict, 60)

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5))
    await hass.async_block_till_done()
    assert not [c for c in hass_storage if entry.entry_id in c]
    assert not [i for d, i in ir.async_get(hass).issues if d == DOMAIN]
    assert not _entites(hass, entry)
