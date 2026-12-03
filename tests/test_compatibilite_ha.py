"""Compatibilité Home Assistant 2026.12 : aucun usage obsolète connu.

Home Assistant 2026.12 signale (et retirera en 2027.10 / 2027.12) :
- la lecture de ``DeviceEntry.config_entries`` : un appareil n'a plus qu'une
  entrée, ``config_entry_id`` ;
- la modification d'un ``DeviceInfo`` comme un dictionnaire
  (``info["sw_version"] = ...``) : ``DeviceInfo`` est devenu une dataclass.

Contrôle statique du code, sans Home Assistant installé :
``python tests/test_compatibilite_ha.py`` ou ``pytest``.
"""
from __future__ import annotations

import ast
import pathlib
import sys

RACINE = pathlib.Path(__file__).resolve().parents[1] / "custom_components"


def _fichiers() -> list[pathlib.Path]:
    return sorted(RACINE.rglob("*.py"))


def _nom_final(noeud: ast.AST) -> str | None:
    if isinstance(noeud, ast.Name):
        return noeud.id
    if isinstance(noeud, ast.Attribute):
        return noeud.attr
    return None


def problemes() -> list[str]:
    trouves: list[str] = []
    for fichier in _fichiers():
        arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
        nom = fichier.relative_to(RACINE.parent).as_posix()
        # Variables créées par DeviceInfo(...)
        device_infos: set[str] = set()
        for n in ast.walk(arbre):
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and _nom_final(n.value.func) == "DeviceInfo":
                device_infos.update(t.id for t in n.targets if isinstance(t, ast.Name))
        for n in ast.walk(arbre):
            # x.config_entries où x n'est pas hass (hass.config_entries reste valable)
            if isinstance(n, ast.Attribute) and n.attr == "config_entries" and _nom_final(n.value) not in ("hass", "homeassistant"):
                trouves.append(f"{nom}:{n.lineno} lit .config_entries sur un appareil (utiliser config_entry_id)")
            # info["cle"] = ... sur un DeviceInfo
            if isinstance(n, (ast.Assign, ast.AugAssign)):
                cibles = n.targets if isinstance(n, ast.Assign) else [n.target]
                for c in cibles:
                    if isinstance(c, ast.Subscript) and isinstance(c.value, ast.Name) and c.value.id in device_infos:
                        trouves.append(f"{nom}:{c.lineno} modifie un DeviceInfo comme un dictionnaire")
    return trouves


def test_aucun_usage_obsolete_ha_2026_12() -> None:
    assert _fichiers(), "aucun fichier Python trouvé"
    assert problemes() == []


if __name__ == "__main__":
    erreurs = problemes()
    for e in erreurs:
        print(e)
    print(f"{len(_fichiers())} fichiers contrôlés, {len(erreurs)} problème(s)")
    sys.exit(1 if erreurs else 0)
