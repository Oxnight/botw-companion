from __future__ import annotations

import copy
import math
import re
from collections import Counter
from collections.abc import Iterable

from .guide_enrichment import build_map_guide
from .guides import build_guide
from .french_places import near
from .localization import localize_editorial_text
from .quest_walkthroughs import QUEST_SOURCE_BY_CATEGORY, QUEST_WALKTHROUGHS
from .resources import (load_cartography_reference, load_catalog,
                        load_boss_reference, load_chest_reference,
                        load_completion_standard, load_nomenclature_reference,
                        load_runtime_nomenclature_audit, load_solution_reference,
                        load_korok_reference)


ORIGIN_LABELS = {
    "base": "Jeu de base",
    "amiibo": "Extension amiibo",
    "expansion_bonus": "Bonus du pass d'extension",
    "master_trials": "DLC 1 - Les épreuves légendaires",
    "champions_ballad": "DLC 2 - L'Ode aux Prodiges",
    "master_mode": "Mode expert",
    "free_update": "Mise à jour gratuite Xenoblade Chronicles 2",
}

SHRINE_CHESTS_REMAINING_FILTER = "sanctuaires_termines_coffres_restants"
SHRINE_CHESTS_REMAINING_LABEL = "Sanctuaires terminés - coffres restants"


def _ensure_origin(item: dict) -> None:
    default = "amiibo" if item.get("amiibo") else ("master_trials" if item.get("dlc") else "base")
    origin = item.setdefault("content_origin", default)
    item.setdefault("content_origin_label", ORIGIN_LABELS.get(origin, origin))


def _tracking_id(item: dict) -> str:
    """Public, stable key: independent from save values and catalogue ordering."""
    identity = item.get("id") or item.get("flag") or item.get("name")
    return f"{item.get('categorie', 'element')}:{identity}"


def _apply_solution_reference(catalog: dict) -> dict:
    """Join external evidence without changing catalog identifiers."""
    reference = load_solution_reference()
    quest_evidence = reference.get("quests", {})
    quest_facts = reference.get("quest_facts", {})
    categories = {
        "main_quests": "quetes_principales",
        "shrine_quests": "quetes_sanctuaires",
        "side_quests": "quetes_secondaires",
    }
    for key, category in categories.items():
        for item in catalog.get(key, []):
            evidence = quest_evidence.get(item.get("quest_internal_id"))
            if evidence:
                item["solution_evidence"] = copy.deepcopy(evidence)
            facts = quest_facts.get(item.get("quest_internal_id"))
            if facts:
                localized_facts = copy.deepcopy(facts)
                for field in ("giver", "location", "prerequisite", "reward"):
                    if localized_facts.get(field):
                        localized_facts[field] = localize_editorial_text(localized_facts[field])
                item["quest_facts"] = localized_facts
            walkthrough = QUEST_WALKTHROUGHS.get(item.get("quest_internal_id"))
            if walkthrough:
                item["quest_walkthrough"] = copy.deepcopy(walkthrough)
                item["quest_walkthrough"]["steps"] = [
                    localize_editorial_text(step)
                    for step in item["quest_walkthrough"]["steps"]
                ]
                reward = item.get("quest_facts", {}).get("reward", "")
                if category == "quetes_sanctuaires" and reward.startswith("Sanctuaire de "):
                    shrine_name = f"le {reward[0].lower()}{reward[1:]}"
                    item["quest_walkthrough"]["steps"] = [
                        re.sub(
                            r"(?:le )?sanctuaire de [A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’\-]*(?: [A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’\-]*)*",
                            # "au" and "du" already carry the article.
                            lambda match, name=shrine_name: name.removeprefix("le ")
                            if match.string[:match.start()].endswith(("au ", "du ")) else name,
                            step,
                        )
                        for step in item["quest_walkthrough"]["steps"]
                    ]
                item["quest_walkthrough"]["source"] = copy.deepcopy(
                    QUEST_SOURCE_BY_CATEGORY[category]
                )
    korok_reference = load_korok_reference()
    korok_sources = korok_reference["sources"]
    for item in catalog.get("koroks", []):
        detail = korok_reference["entries"].get(item.get("flag"))
        if not detail:
            continue
        item["korok_solution"] = copy.deepcopy(detail)
        item["korok_solution"]["sources"] = copy.deepcopy(korok_sources)
        item["y"] = detail["y"]
        points = detail.get("geo_points") or [{
            "x": item["x"], "z": item["z"], "label": "Énigme Korogu",
        }]
        item["geo_points"] = [
            {
                **copy.deepcopy(point),
                "source": "BOTW Object Map et BotW Unexplored",
                "source_url": "https://objmap.zeldamods.org/",
            }
            for point in points
        ]
    chest_reference = load_chest_reference()
    castle_locations = {
        "Watch Tower": "Tour de guet", "Guards' Chambers": "Salle d'armes",
        "Docks": "Embarcadère", "Lockup": "Geôles", "East Passage": "Galerie est",
        "Second Gatehouse": "Seconds quartiers", "First Gatehouse": "Troisièmes quartiers",
        "Castle Tower": "Tour du château", "Guards' Chambers Annex": "Annexe de la salle d'armes",
        "East Hallway": "Couloir est", "Observation Room Balcony": "Balcon de l'observatoire",
        "Stairs": "Escaliers", "Zelda's Room": "Appartements de Zelda", "West Passage": "Galerie ouest",
        "Library": "Bibliothèque", "King's Study": "Étude du roi",
    }
    for item in catalog.get("world_chests", []):
        access = chest_reference["world_chests"][str(item["hash"])]
        item["chest_access"] = copy.deepcopy(access)
        item["y"] = access["y"]
        if access.get("location"):
            item["nearby"] = castle_locations.get(access["location"], access["location"])
    for item in catalog.get("dungeon_chests", []):
        access = chest_reference["dungeon_chests"][str(item["hash"])]
        item["chest_access"] = copy.deepcopy(access)
        item["interior_position"].update({
            "area": access["area"], "access_label": access["access_label"],
            "access": access["access"],
        })
    for item in catalog.get("shrine_chests", []):
        by_hash = {entry["hash"]: entry for entry in chest_reference["shrines"][item["id"]]}
        for chest in item.get("interior_chests", []):
            chest.update(copy.deepcopy(by_hash[chest["hash"]]))
    shrine_chests = {item["id"]: item for item in catalog.get("shrine_chests", [])}
    for item in catalog.get("shrines", []):
        source = shrine_chests.get(item.get("id"))
        if source:
            item["interior_chests"] = copy.deepcopy(source["interior_chests"])
    catalog["chest_solution_audit"] = copy.deepcopy(chest_reference["audit"])
    catalog["chest_solution_sources"] = copy.deepcopy(chest_reference["sources"])
    boss_reference = load_boss_reference()
    for group in ("hinoxes", "taluses", "moldugas"):
        for item in catalog.get(group, []):
            entry = boss_reference["persistent"][item["id"]]
            item["subtype"] = entry["subtype"]
            item["boss_detail"] = copy.deepcopy(boss_reference["strategies"][entry["strategy"]])
            item["boss_detail"]["strategy_key"] = entry["strategy"]
    for item in catalog.get("map_layers", []):
        entry = boss_reference["map_layers"].get(item.get("id"))
        if entry:
            item["boss_detail"] = copy.deepcopy(boss_reference["strategies"][entry["strategy"]])
            item["boss_detail"]["strategy_key"] = entry["strategy"]
    catalog["boss_solution_audit"] = copy.deepcopy(boss_reference["audit"])
    catalog["boss_solution_sources"] = copy.deepcopy(boss_reference["sources"])
    stage_by_id = {
        "epreuves-debutant": "beginning",
        "epreuves-moyen": "middle",
        "epreuves-expert": "final",
    }
    for item in catalog.get("trial_of_the_sword", []):
        stage = stage_by_id.get(item.get("id"))
        if stage:
            item["trial_rooms"] = [
                copy.deepcopy(room) for room in reference.get("trial_rooms", [])
                if room.get("stage") == stage
            ]
    catalog["solution_audit"] = copy.deepcopy(reference.get("audit", {}))
    catalog["solution_audit"].update({
        "quests_with_complete_walkthrough": len(QUEST_WALKTHROUGHS),
        "quest_walkthrough_steps": sum(
            len(walkthrough.get("steps", []))
            for walkthrough in QUEST_WALKTHROUGHS.values()
        ),
    })
    catalog["solution_sources"] = copy.deepcopy(reference.get("sources", []))
    return catalog


def _done(value: object) -> bool:
    return bool(value) and value != -1


def _matches(rule: list[dict], flags: dict[str, object]) -> bool:
    if not rule:
        return False
    return all(flags.get(entry["flag"]) == entry.get("value", True) for entry in rule)


def _item_done(item: dict, flags: dict[str, object]) -> bool:
    if item.get("any_flags"):
        return any(_done(flags.get(flag)) for flag in item["any_flags"])
    if item.get("rule"):
        return _matches(item["rule"], flags)
    flag = item.get("flag")
    if flag and item.get("min_value") is not None:
        value = flags.get(flag, 0)
        return isinstance(value, (int, float)) and value >= item["min_value"]
    return bool(flag and _done(flags.get(flag)))


def _evaluate(items: Iterable[dict], flags: dict[str, object], category: str) -> dict:
    elements, completed, remaining = [], [], []
    for source in items:
        item = dict(source)
        _ensure_origin(item)
        item["categorie"] = category
        if item.get("x") is not None and item.get("z") is not None and not item.get("geo_points"):
            item["geo_points"] = [{
                "role": "objectif", "label": item.get("name", "Objectif"),
                "x": item["x"], "z": item["z"],
            }]
            item.setdefault("location_role", "objectif")
        item["termine"] = _item_done(item, flags)
        item["commence"] = item["termine"] or _matches(item.get("started_rule", []), flags)
        item["statut"] = "terminé" if item["termine"] else ("en cours" if item["commence"] else "à faire")
        if item.get("target") is not None and item.get("flag"):
            item["progression"] = min(int(flags.get(item["flag"], 0) or 0), int(item["target"]))
            item["statut"] = f"{item['progression']}/{item['target']}" if not item["termine"] else "terminé"
        # Rules are useful in the JSON audit but not on every UI row.
        item.pop("rule", None)
        item.pop("started_rule", None)
        elements.append(item)
        (completed if item["termine"] else remaining).append(item)
    return {
        "total": len(elements), "faits": len(completed), "restants": remaining,
        "termines": completed, "elements": elements,
    }


def _evaluate_chests(items: Iterable[dict], flags: dict[str, object]) -> dict:
    report = _evaluate(items, flags, "coffres_sanctuaires")
    for item in report["restants"]:
        shrine_flag = f"Clear_{item['id']}"
        item["sanctuaire_termine"] = _done(flags.get(shrine_flag))
        item["raison"] = (
            "Sanctuaire terminé : coffre encore non validé"
            if item["sanctuaire_termine"] else "Sanctuaire encore non terminé"
        )
    report["manques_dans_sanctuaires_termines"] = sum(
        item.get("sanctuaire_termine", False) for item in report["restants"]
    )
    return report


def _armor_state(item: dict, inventory_ids: set[str], quantities: dict[str, int]) -> dict:
    variants = item.get("variants", [item["id"]])
    owned_levels = [level for level, actor in enumerate(variants) if actor in inventory_ids]
    level = max(owned_levels) if owned_levels else None
    result = dict(item)
    result.update({
        "possede": level is not None,
        "niveau": level,
        "niveau_max": 4,
        "etoiles": "☆☆☆☆" if level is None else "★" * level + "☆" * (4 - level),
    })
    if level is not None and level < 4:
        materials = []
        for material in item.get("recettes", {}).get(str(level + 1), []):
            owned = quantities.get(material["id"], 0)
            required = material["quantity"]
            materials.append({
                **material,
                "possede": owned,
                "requis": required,
                "manque": max(0, required - owned),
                "disponible": owned >= required,
            })
        result["prochaine_amelioration"] = {
            "niveau_cible": level + 1,
            "materiaux": materials,
            "possible": bool(materials) and all(x["disponible"] for x in materials),
        }
    result.pop("variants", None)
    result.pop("recettes", None)
    return result


def _evaluate_armor(items: Iterable[dict], inventory: list[dict] | None, maximal: bool) -> dict:
    inventory = inventory or []
    inventory_ids = {str(entry["id"]) for entry in inventory}
    quantities = {str(entry["id"]): int(entry["quantite"]) for entry in inventory}
    elements, completed, remaining = [], [], []
    for source in items:
        item = _armor_state(source, inventory_ids, quantities)
        _ensure_origin(item)
        item["categorie"] = "armures_max" if maximal else "armures"
        item["termine"] = item["niveau"] == 4 if maximal else item["possede"]
        item["commence"] = item["possede"]
        if maximal:
            item["statut"] = "4 étoiles" if item["termine"] else (
                f"niveau {item['niveau']}/4" if item["possede"] else "à obtenir"
            )
        else:
            item["statut"] = "possédée" if item["termine"] else "à obtenir"
        elements.append(item)
        (completed if item["termine"] else remaining).append(item)
    return {
        "total": len(elements), "faits": len(completed), "restants": remaining,
        "termines": completed, "elements": elements,
    }


def _evaluate_inventory_items(items: Iterable[dict], inventory: list[dict] | None,
                              category: str) -> dict:
    inventory_ids = {str(entry["id"]) for entry in (inventory or [])}
    elements, completed, remaining = [], [], []
    for source in items:
        item = dict(source)
        _ensure_origin(item)
        variants = item.pop("variants", [item["id"]])
        item["categorie"] = category
        item["possede"] = any(actor in inventory_ids for actor in variants)
        item["termine"] = item["possede"]
        item["commence"] = item["possede"]
        item["statut"] = "possédé" if item["possede"] else "à obtenir"
        if item.get("x") is not None and item.get("z") is not None:
            item["geo_points"] = [{"role": "obtention", "label": item["name"],
                                   "x": item["x"], "z": item["z"]}]
        elements.append(item)
        (completed if item["termine"] else remaining).append(item)
    return {"total": len(elements), "faits": len(completed), "restants": remaining,
            "termines": completed, "elements": elements}


def _dlc_detection(flags: dict[str, object]) -> dict:
    """Collect persistent Expansion Pass evidence from the save."""
    evidence_flags = (
        "BalladOfHeroes_Activated", "100enemy_Activated", "IsGet_Obj_Motorcycle",
        "IsGet_Obj_WarpDLC", "TreasureHunt_Aoc1_RunAutoOrder",
        "TreasureHunt_Aoc2_RunAutoOrder", "AoC_HardMode_Enabled",
    )
    evidence = [flag for flag in evidence_flags if _done(flags.get(flag))]
    evidence.extend(
        f"Location_Dungeon{number:03d}"
        for number in range(120, 137)
        if _done(flags.get(f"Location_Dungeon{number:03d}"))
    )
    if int(flags.get("AoCVerAtLastPlay", 0) or 0) > 0:
        evidence.append("AoCVerAtLastPlay")
    return {
        "detected": bool(evidence),
        "evidence": evidence,
        "method": "preuves persistantes du pass d'extension dans la sauvegarde",
    }


def _evaluate_dlc_features(items: Iterable[dict], flags: dict[str, object]) -> dict:
    dlc_available = _dlc_detection(flags)["detected"]
    elements, completed, remaining = [], [], []
    for source in items:
        item = dict(source)
        _ensure_origin(item)
        used = any(_done(flags.get(flag)) for flag in item.get("usage_flags", []))
        item.update({
            "categorie": "fonctionnalites_dlc", "disponible": dlc_available,
            "utilise": used, "termine": dlc_available, "commence": used,
            "statut": ("active dans cette sauvegarde" if used else
                       "disponible - sauvegarde distincte" if item.get("separate_save") else
                       "disponible dans l'interface de la carte") if dlc_available else
                      "Pass d'extension non détecté",
        })
        item.pop("usage_flags", None)
        elements.append(item)
        (completed if item["termine"] else remaining).append(item)
    return {"total": len(elements), "faits": len(completed), "restants": remaining,
            "termines": completed, "elements": elements}


FILTER_GROUP_LABELS = {
    "voyage": "Voyage et lieux",
    "quetes": "Quêtes et souvenirs",
    "tresors": "Trésors",
    "collections": "Collections et équipement",
    "monstres": "Monstres et farm",
    "bosses": "Boss et victoires permanentes",
    "dlc": "Pass d'extension et contenus additionnels",
    "progression": "Progression permanente",
    "services": "Services et points utiles",
    "manuel": "Objectifs à valider manuellement",
}

FILTER_GROUP_ORDER = tuple(FILTER_GROUP_LABELS)

TREASURE_FILTER_LABELS = {
    "coffre_unique": "Objets uniques", "coffre_vetement": "Vêtements",
    "coffre_arc": "Arcs", "coffre_bouclier": "Boucliers", "coffre_lance": "Lances",
    "coffre_baguette": "Baguettes", "coffre_arme_deux_mains": "Armes à deux mains",
    "coffre_arme_une_main": "Armes à une main", "coffre_fleche": "Flèches",
    "coffre_gemme_rare": "Gemmes rares", "coffre_gemme_commune": "Gemmes communes",
    "coffre_gros_rubis": "Gros rubis", "coffre_petit_rubis": "Petits rubis",
    "coffre_materiau": "Matériaux", "coffre_autre": "Autres coffres",
}

CATEGORY_FILTERS = {
    "sanctuaires": ("voyage", "sanctuaires", "Sanctuaires"),
    "tours": ("voyage", "tours", "Tours Sheikah"),
    "lieux": ("voyage", "lieux", "Lieux nommés"),
    "quetes_principales": ("quetes", "quetes_principales", "Quêtes principales"),
    "quetes_sanctuaires": ("quetes", "quetes_sanctuaires", "Quêtes de sanctuaire"),
    "quetes_secondaires": ("quetes", "quetes_secondaires", "Quêtes secondaires"),
    "souvenirs": ("quetes", "souvenirs", "Souvenirs"),
    "korogus": ("collections", "korogus", "Korogus"),
    "compendium": ("collections", "compendium", "Encyclopédie"),
    "armures": ("collections", "armures", "Armures possédées"),
    "armures_max": ("collections", "armures_max", "Armures 4 étoiles"),
    "equipements_particuliers": ("collections", "equipements_particuliers", "Équipements particuliers"),
    "harnachements": ("collections", "harnachements", "Filets et selles"),
    "hinox": ("bosses", "hinox", "Hinox et Stalhinox"),
    "talus": ("bosses", "talus", "Lithoroks"),
    "moldarquors": ("bosses", "moldarquors", "Moldarquors"),
    "creatures_divines": ("bosses", "creatures_divines", "Créatures divines"),
    "bosses_scenarises": ("bosses", "bosses_scenarises", "Boss scénarisés et DLC"),
    "grandes_fees": ("progression", "grandes_fees", "Grandes Fées"),
    "malanya": ("progression", "malanya", "Marlon"),
    "epreuves_epee": ("progression", "epreuves_epee", "Épreuves de l'épée"),
    "medailles_kilton": ("progression", "medailles_kilton", "Médailles de Kilton"),
    "recompenses_uniques": ("progression", "recompenses_uniques", "Récompenses uniques"),
    "objets_speciaux": ("progression", "objets_speciaux", "Objets spéciaux et DLC"),
    "bonus_expansion": ("dlc", "bonus_expansion", "Trois coffres bonus du pass d'extension"),
    "ameliorations_prodiges": ("dlc", "ameliorations_prodiges", "Pouvoirs des Prodiges +"),
    "fonctionnalites_dlc": ("dlc", "fonctionnalites_dlc", "Mode Empreintes et mode Expert"),
    "tresors_chiens": ("manuel", "tresors_chiens", "Trésors indiqués par les chiens"),
}

# Contract independent of the current catalog: review and explicitly accept a
# variation instead of silently changing a counter.
FILTER_EXPECTED_COUNTS = {
    "laboratoires": 2, "lieux": 168, "sanctuaires": 136, "tours": 15,
    "objectifs_quete": 77, "quetes_sanctuaires": 42, "quetes_principales": 20,
    "quetes_secondaires": 90, "souvenirs": 23,
    "coffre_arc": 129, "coffre_arme_deux_mains": 72, "coffre_arme_une_main": 119,
    "coffre_autre": 5, "coffre_baguette": 16, "coffre_bouclier": 79,
    "coffre_fleche": 337, "coffre_gemme_commune": 152, "coffre_gemme_rare": 160,
    "coffre_gros_rubis": 272, "coffre_lance": 94, "coffre_materiau": 46,
    "coffre_unique": 15, "coffre_petit_rubis": 6, "coffre_vetement": 37,
    "armures_max": 67, "armures": 67, "compendium": 394, "harnachements": 12,
    "korogus": 900, "equipements_particuliers": 40,
    "bokoblins": 1176, "chauves_souris": 372, "chuchus": 459, "gardiens": 154,
    "hinox_farm": 40, "sentinelles": 18, "lithoroks_farm": 41, "lynels": 23,
    "lezalfos": 729, "moblins": 276, "moldarquors_farm": 5,
    "nano_gardiens": 21, "octos": 227, "octos_aeriens": 600,
    "petits_lithoroks": 272, "sorciers": 56, "yigas": 20,
    "bosses_scenarises": 13, "creatures_divines": 4, "hinox": 40,
    "talus": 40, "moldarquors": 4,
    "fonctionnalites_dlc": 2, "ameliorations_prodiges": 4, "bonus_expansion": 3,
    "grandes_fees": 1, "malanya": 1, "medailles_kilton": 3,
    "objets_speciaux": 2, "recompenses_uniques": 2, "epreuves_epee": 3,
    "auberges": 7, "bijouteries": 1, "boutiques_armures": 5,
    "fontaine_malanya": 1, "fontaines_grandes_fees": 4, "kilton": 8,
    "magasins_generaux": 5, "marmites": 114, "radeaux": 46, "relais": 15,
    "statues_deesse": 20, "villages": 8, "tresors_chiens": 15,
}

NO_NATURAL_LOCATION_CATEGORIES = {
    "armures", "armures_max", "compendium", "fonctionnalites_dlc",
    "ameliorations_prodiges", "medailles_kilton", "recompenses_uniques",
}

SCRIPTED_CATEGORIES = {
    "quetes_principales", "quetes_sanctuaires", "quetes_secondaires", "souvenirs",
    "creatures_divines", "bosses_scenarises", "epreuves_epee",
}

PLACEMENT_LABELS = {
    "fixed_confirmed": "Placement fixe confirmé",
    "scripted": "Rencontre ou objectif scénarisé",
    "dynamic_unmapped": "Apparition dynamique non cartographiable exhaustivement",
    "non_spatial": "Collection sans localisation naturelle unique",
    "interior_confirmed": "Position intérieure confirmée dans les données du jeu",
}


def _apply_cartography_reference(catalog: dict) -> dict:
    """Add interior maps and acquisition positions without inventing a Hyrule point."""
    reference = load_cartography_reference()
    for item in catalog.get("shrine_chests", []):
        item.update(copy.deepcopy(reference["shrines"][item["id"]]))
        contents = [chest["content"] for chest in item["interior_chests"]]
        item["contents"] = contents
        item["contenu"] = " ; ".join(contents)
    shrine_maps = {
        item["id"]: {
            "interior_map": item.get("interior_map"),
            "interior_map_label": item.get("interior_map_label"),
            "interior_bounds": copy.deepcopy(item.get("interior_bounds")),
            "interior_chests": copy.deepcopy(item.get("interior_chests", [])),
            "chest_count": item.get("chest_count", 0),
            "chest_contents": copy.deepcopy(item.get("contents", [])),
        }
        for item in catalog.get("shrine_chests", [])
    }
    for shrine in catalog.get("shrines", []):
        shrine.update(shrine_maps.get(shrine.get("id"), {}))
    for item in catalog.get("world_chests", []):
        interior = reference["trial_chests"].get(str(item["hash"]))
        if interior:
            item.update(copy.deepcopy(interior))
    for item in catalog.get("dungeon_chests", []):
        item.update(copy.deepcopy(reference["dungeon_chests"][str(item["hash"])]))

    # Interior activities are placed at their actual access point in Hyrule.
    activity_points = {
        "epreuves-debutant": (431.66, -2110.99, "Piédestal de l'Épée de légende - Forêt Korogu"),
        "epreuves-moyen": (431.66, -2110.99, "Piédestal de l'Épée de légende - Forêt Korogu"),
        "epreuves-expert": (431.66, -2110.99, "Piédestal de l'Épée de légende - Forêt Korogu"),
    }
    for item in catalog.get("trial_of_the_sword", []):
        item["x"], item["z"], item["nearby"] = activity_points[item["id"]]
        item["location_role"] = "entrée de l'activité"
    for item in catalog.get("scripted_bosses", []):
        if item["id"] == "miz-kyosia":
            item.update(x=-1102.23, z=1880.13, nearby="Sanctuaire de la Renaissance",
                        location_role="entrée de l'Épreuve finale")
    for item in catalog.get("special_items", []):
        if item["id"] == "destrier-zero-un":
            item.update(x=-1102.23, z=1880.13, nearby="Sanctuaire de la Renaissance",
                        location_role="lieu d'obtention")

    gear_points = {
        "filet-royal": (-1449.49, 1269.01, "Relais de l'Orée de la Plaine"),
        "selle-royale": (-1449.49, 1269.01, "Relais de l'Orée de la Plaine"),
        "filet-chevalier": (-231.20, 3259.88, "Guichet de tir à l'arc"),
        "selle-chevalier": (-231.20, 3259.88, "Guichet de tir à l'arc"),
        "filet-extravagant": (529.25, 3462.80, "Relais des Alpages - parcours d'obstacles"),
        "selle-extravagante": (529.25, 3462.80, "Relais des Alpages - parcours d'obstacles"),
    }
    non_spatial_gear = {"filet-voyageur", "selle-voyageur", "filet-monstre", "selle-monstre"}
    for item in catalog.get("horse_gear", []):
        if item["id"] in gear_points:
            item["x"], item["z"], item["nearby"] = gear_points[item["id"]]
            item["location_role"] = "lieu d'obtention"
        elif item["id"] in non_spatial_gear:
            item["natural_location_absent"] = True
            item["location_explanation"] = (
                "Récompense amiibo aléatoire" if item.get("content_origin") == "amiibo"
                else "Objet vendu par Kilton dans plusieurs boutiques nocturnes"
            )

    gerudo = {"Armor_053_Head", "Armor_053_Lower", "Armor_053_Upper"}
    for item in catalog.get("special_armor", []):
        if item["id"] in gerudo:
            item.update(x=-3861.0, z=2885.0, nearby="Cité Gerudo",
                        location_role="lieu d'achat")
        elif item.get("x") is None or item.get("z") is None:
            item["natural_location_absent"] = True
            item["location_explanation"] = (
                "Récompense amiibo aléatoire" if item.get("content_origin") == "amiibo"
                else "Objet vendu par Kilton dans plusieurs boutiques nocturnes"
            )
    catalog["cartography_audit"] = reference["audit"]
    catalog["cartography_sources"] = reference["sources"]
    return catalog


def _enrich_service_names(catalog: dict) -> None:
    """Replace technical numbers with a service and its nearest geographic landmark."""
    labels = {
        "statue_deesse": "Statue de la Déesse", "marmite": "Marmite", "radeau": "Radeau",
        "kilton": "Boutique de Kilton", "auberge": "Auberge",
        "boutique_armures": "Boutique de vêtements", "magasin_general": "Commerce",
        "bijouterie": "Bijouterie",
    }
    anchors = [item for item in [*catalog.get("locations", []), *catalog.get("map_layers", [])]
               if item.get("x") is not None and item.get("z") is not None
               and (item in catalog.get("locations", []) or item.get("layer_type") in {
                   "relais", "village", "laboratoire", "grande_fee", "malanya"
               })]
    for item in catalog.get("map_layers", []):
        kind = item.get("layer_type")
        if kind not in labels or not re.search(r" \d+$", item.get("name", "")):
            continue
        nearest = min(anchors, key=lambda anchor: math.hypot(
            item["x"] - anchor["x"], item["z"] - anchor["z"]))
        distance = round(math.hypot(item["x"] - nearest["x"], item["z"] - nearest["z"]))
        item["technical_name"] = item["name"]
        item["name"] = f"{labels[kind]} - {nearest['name']}"
        item["nearby"] = nearest["name"]
        item["nearby_distance_m"] = distance
    boss_groups = {
        "hinoxes": "Hinox", "taluses": "Lithorok", "moldugas": "Moldarquor",
    }
    for group, label in boss_groups.items():
        for item in catalog.get(group, []):
            if not re.search(r" \d+$", item.get("name", "")):
                continue
            nearest = min(anchors, key=lambda anchor: math.hypot(
                item["x"] - anchor["x"], item["z"] - anchor["z"]))
            distance = round(math.hypot(item["x"] - nearest["x"], item["z"] - nearest["z"]))
            item["technical_name"] = item["name"]
            item["name"] = f"{item.get('subtype') or label} - près {near(nearest['name'])}"
            item["nearby"] = nearest["name"]
            item["nearby_distance_m"] = distance


def _scope_metadata(item: dict) -> None:
    """Describe where and in which mode an item can be displayed."""
    category = item.get("categorie", "")
    layer_type = item.get("layer_type", "")
    located = item.get("x") is not None and item.get("z") is not None
    expert_only = bool(item.get("mode_expert")) or item.get("content_origin") == "master_mode"
    item["game_mode_scope"] = "expert_only" if expert_only else "all_modes"
    item["game_mode_label"] = "Exclusif au mode Expert" if expert_only else "Modes normal et Expert"
    item["display_scope"] = "map_and_list" if located else "list_only"
    if located:
        item["location_status"] = "located"
        item["location_status_label"] = "Coordonnées confirmées"
    elif item.get("interior_map"):
        item["display_scope"] = "interior_only"
        item["location_status"] = "interior_coordinates"
        item["location_status_label"] = "Coordonnées de carte intérieure confirmées"
    elif category in NO_NATURAL_LOCATION_CATEGORIES or item.get("natural_location_absent"):
        item["location_status"] = "no_natural_location"
        item["location_status_label"] = "Sans localisation naturelle"
    else:
        item["location_status"] = "coordinates_missing"
        item["location_status_label"] = "Coordonnées non renseignées"

    if layer_type == "enemy_yiga":
        item.update({
            "placement_kind": "fixed_confirmed",
            "coverage_scope": "confirmed_subset",
            "coverage_label": "Placements fixes uniquement - rencontres dynamiques exclues",
            "coverage_note": (
                "Ce point fait partie des emplacements fixes du jeu. Les autres Yigas apparaissent selon la zone et l'avancée de la quête : ils n'ont pas de position fixe et la liste n'est pas exhaustive."
            ),
        })
    elif layer_type in {"enemy_sentry", "enemy_guardian_scout", "quest_objective"}:
        item.update({
            "placement_kind": "scripted", "coverage_scope": "fixed_confirmed",
            "coverage_label": "Placements scénarisés confirmés",
        })
    elif layer_type:
        item.update({
            "placement_kind": "fixed_confirmed", "coverage_scope": "fixed_confirmed",
            "coverage_label": "Placements fixes confirmés dans les données du jeu",
        })
    elif item.get("interior_map") and not located:
        item.update({
            "placement_kind": "interior_confirmed", "coverage_scope": "fixed_confirmed",
            "coverage_label": "Position confirmée sur une carte intérieure du jeu",
        })
    elif (category in NO_NATURAL_LOCATION_CATEGORIES or item.get("natural_location_absent")) and not located:
        item.update({
            "placement_kind": "non_spatial", "coverage_scope": "catalog_complete",
            "coverage_label": "Collection filtrable dans la liste",
        })
    elif category in SCRIPTED_CATEGORIES:
        item.update({
            "placement_kind": "scripted", "coverage_scope": "catalog_complete",
            "coverage_label": "Objectif scénarisé du catalogue",
        })
    else:
        item.update({
            "placement_kind": "fixed_confirmed", "coverage_scope": "catalog_complete",
            "coverage_label": "Objectif du catalogue",
        })
    item["placement_label"] = PLACEMENT_LABELS[item["placement_kind"]]
    if item.get("farm"):
        item["activity_scope"] = "repeatable_farm"
        item["activity_scope_label"] = "Activité répétable - réapparition à la lune de sang"
    elif category in {"hinox", "talus", "moldarquors"}:
        item["activity_scope"] = "permanent_victory"
        item["activity_scope_label"] = "Victoire permanente distincte du point de farm"
    elif item.get("informational"):
        item["activity_scope"] = "informational"
        item["activity_scope_label"] = "Point informatif"
    else:
        item["activity_scope"] = "permanent_objective"
        item["activity_scope_label"] = "Objectif permanent"


def _manual_dog_treasures(catalog: dict) -> list[dict]:
    positions = {
        item.get("name"): (item.get("x"), item.get("z"))
        for item in [*catalog.get("map_layers", []), *catalog.get("locations", [])]
        if item.get("name")
    }
    result = []
    for index, source in enumerate(catalog.get("manual", {}).get("chiens", []), 1):
        item = dict(source)
        item.update({
            "id": f"tresor-chien-{index:02d}",
            "name": f"Trésor du chien - {item['location']}",
            "reward": f"{item.get('item_qty', 1)} × {item['item']}",
            "content_origin": "base", "manual_only": True,
        })
        x, z = positions.get(item["location"], (None, None))
        if x is not None and z is not None:
            item.update(x=x, z=z, nearby=item["location"])
        result.append(item)
    return result


def _evaluate_manual(items: Iterable[dict], category: str) -> dict:
    elements = []
    for source in items:
        item = dict(source)
        _ensure_origin(item)
        item.update({
            "categorie": category, "termine": False, "commence": False,
            "statut": "à valider manuellement", "detection": "suivi manuel local",
        })
        if item.get("x") is not None and item.get("z") is not None:
            item["geo_points"] = [{"role": "objectif", "label": item["name"],
                                   "x": item["x"], "z": item["z"]}]
        elements.append(item)
    return {"total": len(elements), "faits": 0, "restants": list(elements),
            "termines": [], "elements": elements}


def _treasure_filter(item: dict) -> tuple[str, str]:
    text = f"{item.get('name', '')} {item.get('contenu', '')}".lower()
    # Horse gear keeps the wording its rules were written for.
    for gear in ("filet", "selle"):
        text = text.replace(f"{gear} archéonique", f"{gear} antique")
    rules = (
        (("royal guard", "garde royal", "master sword", "épée de légende", "travel medallion", "amulette de téléportation", "maracas de noïa", "sept joyaux"), "unique", "Objets uniques"),
        (("armor", "shirt", "tunic", "trousers", "boots", "helmet", "helm", "mask", "armure", "tunique", "pantalon", "bottes", "casque", "masque", "grèves", "coiffe", "culotte", "couronne", "cagoule", "collant", "chausses", "combinaison", "maillot", "doublet", "gilet", "bandana", "gants", "souliers"), "vetement", "Vêtements"),
        (("bow", "arc"), "arc", "Arcs"),
        (("shield", "bouclier"), "bouclier", "Boucliers"),
        (("spear", "lance", "halberd", "hallebarde", "trident", "javelot", "harpon", "fourche"), "lance", "Lances"),
        (("rod", "baguette"), "baguette", "Baguettes"),
        (("claymore", "greatsword", "crusher", "espadon", "brise-montagne", "grand boomerang", "hache", "masse", "marteau", "brise-roc", "casse-pierre", "massue"), "arme_deux_mains", "Armes à deux mains"),
        (("sword", "broadsword", "blade", "sabre", "épée", "glaive", "boomerang", "cimeterre", "lame", "serpe", "torche", "eventail", "éventail"), "arme_une_main", "Armes à une main"),
        (("arrow", "flèche"), "fleche", "Flèches"),
        (("diamond", "ruby", "sapphire", "topaz", "diamant", "rubis brut", "saphir", "topaze"), "gemme_rare", "Gemmes rares"),
        (("amber", "opal", "ambre", "opale", "luminous stone", "gemme nox"), "gemme_commune", "Gemmes communes"),
        (("purple rupee", "silver rupee", "gold rupee", "rubis violet", "rubis argenté", "rubis doré"), "gros_rubis", "Gros rubis"),
        (("rupee", "rubis vert", "rubis bleu", "rubis rouge"), "petit_rubis", "Petits rubis"),
        (("ore", "wood", "food", "elixir", "material", "minerai", "bois", "aliment", "remède", "matériau", "fragment d'étoile", "silex", "antique", "écaille", "éclat de croc", "banane"), "materiau", "Matériaux"),
    )
    for needles, type_id, label in rules:
        # Whole words (plurals included): "arc" must not match inside "archéonique".
        if any(re.search(rf"(?<!\w){re.escape(needle)}[sx]?(?!\w)", text) for needle in needles):
            return f"coffre_{type_id}", label
    return "coffre_autre", "Autres coffres"


def _apply_filter_metadata(item: dict, category: str) -> None:
    if category in {"coffres_sanctuaires", "coffres_monde", "coffres_donjons"}:
        type_id, label = _treasure_filter(item)
        item.update({"filter_group": "tresors", "filter_type": type_id, "filter_label": label})
        content_filter_types = set()
        if item.get("contents"):
            content_filter_types.update({
                _treasure_filter({"contenu": content})[0] for content in item["contents"]
            } - {"coffre_autre"})
        if (category == "coffres_sanctuaires"
                and item.get("sanctuaire_termine")
                and not item.get("termine")):
            content_filter_types.add(SHRINE_CHESTS_REMAINING_FILTER)
        if content_filter_types:
            item["content_filter_types"] = sorted(content_filter_types)
        return
    group, type_id, label = CATEGORY_FILTERS[category]
    item.update({"filter_group": group, "filter_type": type_id, "filter_label": label})


def _prepare_map_layers(items: Iterable[dict]) -> list[dict]:
    labels = {
        "enemy_bokoblin": ("monstres", "bokoblins", "Bokoblins"),
        "enemy_moblin": ("monstres", "moblins", "Moblins"),
        "enemy_lizalfos": ("monstres", "lezalfos", "Lézalfos"),
        "enemy_chuchu": ("monstres", "chuchus", "Chuchus"),
        "enemy_keese": ("monstres", "chauves_souris", "Chauves-souris"),
        "enemy_octorok": ("monstres", "octos", "Octos"),
        "enemy_sky_octorok": ("monstres", "octos_aeriens", "Octociels - mode expert"),
        "enemy_wizzrobe": ("monstres", "sorciers", "Sorciers"),
        "enemy_yiga": ("monstres", "yigas", "Yigas fixes"),
        "enemy_lynel": ("monstres", "lynels", "Lynels"),
        "enemy_guardian": ("monstres", "gardiens", "Gardiens"),
        "enemy_guardian_scout": ("monstres", "nano_gardiens", "Nano Gardiens des sanctuaires"),
        "enemy_hinox": ("monstres", "hinox_farm", "Hinox et Stalhinox - farm"),
        "enemy_talus": ("monstres", "lithoroks_farm", "Lithoroks - farm"),
        "enemy_pebblit": ("monstres", "petits_lithoroks", "Petits Lithoroks"),
        "enemy_molduga": ("monstres", "moldarquors_farm", "Moldarquors - farm"),
        "enemy_sentry": ("monstres", "sentinelles", "Héliss de Vah'Rudania"),
        "relais": ("services", "relais", "Relais"),
        "village": ("services", "villages", "Villages et cités"),
        "laboratoire": ("voyage", "laboratoires", "Laboratoires antiques"),
        "grande_fee": ("services", "fontaines_grandes_fees", "Fontaines des Grandes Fées"),
        "malanya": ("services", "fontaine_malanya", "Fontaine de Marlon"),
        "statue_deesse": ("services", "statues_deesse", "Statues de la Déesse"),
        "marmite": ("services", "marmites", "Marmites"),
        "radeau": ("services", "radeaux", "Radeaux"),
        "kilton": ("services", "kilton", "Kilton"),
        "auberge": ("services", "auberges", "Auberges"),
        "boutique_armures": ("services", "boutiques_armures", "Boutiques de vêtements"),
        "magasin_general": ("services", "magasins_generaux", "Commerces"),
        "bijouterie": ("services", "bijouteries", "Bijouteries"),
        "quest_objective": ("quetes", "objectifs_quete", "Objectifs et destinations de quête"),
    }
    result = []
    for source in items:
        item = dict(source)
        _ensure_origin(item)
        group, type_id, label = labels[item["layer_type"]]
        item.update({
            "categorie": "informations_carte", "filter_group": group,
            "filter_type": type_id, "filter_label": label,
            "termine": False, "commence": False, "statut": "informatif",
        })
        if item.get("repeatable"):
            item["statut"] = "réapparaît après une lune de sang"
            item["farm"] = True
        if item.get("x") is not None and item.get("z") is not None:
            item["geo_points"] = [{"role": "position", "label": item["name"],
                                   "x": item["x"], "z": item["z"]}]
        _scope_metadata(item)
        item["guide"] = build_map_guide(item)
        result.append(item)
    return result


def _filter_groups(items: Iterable[dict]) -> list[dict]:
    buckets: dict[tuple[str, str, str], list[dict]] = {}
    for item in items:
        key = (item["filter_group"], item["filter_type"], item["filter_label"])
        buckets.setdefault(key, []).append(item)
        if SHRINE_CHESTS_REMAINING_FILTER in item.get("content_filter_types", []):
            special_key = (
                "tresors",
                SHRINE_CHESTS_REMAINING_FILTER,
                SHRINE_CHESTS_REMAINING_LABEL,
            )
            buckets.setdefault(special_key, []).append(item)
    groups = []
    for group_id in FILTER_GROUP_ORDER:
        types = [
            {
                "id": type_id, "label": label, "count": len(entries),
                "expected_count": FILTER_EXPECTED_COUNTS.get(type_id),
                "count_matches_reference": (
                    FILTER_EXPECTED_COUNTS.get(type_id) is None
                    or len(entries) == FILTER_EXPECTED_COUNTS[type_id]
                ),
                "map_count": sum(item["display_scope"] == "map_and_list" for item in entries),
                "list_only_count": sum(item["display_scope"] == "list_only" for item in entries),
                "interior_count": sum(item["display_scope"] == "interior_only" for item in entries),
                "expert_only_count": sum(item["game_mode_scope"] == "expert_only" for item in entries),
                "normal_default_count": sum(item["game_mode_scope"] != "expert_only" for item in entries),
                "placement_kinds": sorted({item["placement_kind"] for item in entries}),
                "coverage_scopes": sorted({item["coverage_scope"] for item in entries}),
            }
            for (candidate_group, type_id, label), entries in buckets.items()
            if candidate_group == group_id
        ]
        types.sort(key=lambda item: item["label"])
        if types:
            groups.append({"id": group_id, "label": FILTER_GROUP_LABELS[group_id],
                           "count": sum(item["count"] for item in types), "types": types})
    return groups


def _filter_scope_audit(items: list[dict], groups: list[dict], save_mode: str) -> dict:
    monster_types = []
    for group in groups:
        if group["id"] != "monstres":
            continue
        for item in group["types"]:
            monster_types.append({
                **item,
                "claim": (
                    "Sous-ensemble fixe confirmé ; les apparitions dynamiques ne sont pas incluses."
                    if item["id"] == "yigas" else
                    "Placements fixes confirmés de cette famille dans la source cartographique."
                ),
            })
    expert_only = [item for item in items if item["game_mode_scope"] == "expert_only"]
    located = [item for item in items if item["display_scope"] == "map_and_list"]
    missing = [item for item in items if item["location_status"] == "coordinates_missing"]
    natural = [item for item in items if item["location_status"] == "no_natural_location"]
    interior = [item for item in items if item["display_scope"] == "interior_only"]
    list_only = [item for item in items if item["display_scope"] == "list_only"]
    mismatches = [item for group in groups for item in group["types"]
                  if not item["count_matches_reference"]]
    default_visible = [item for item in items
                       if save_mode == "expert" or item["game_mode_scope"] != "expert_only"]
    return {
        "schema_version": 1,
        "status": "complete" if not mismatches else "mismatch",
        "save_mode": save_mode,
        "default_mode_filter": "expert" if save_mode == "expert" else "normal",
        "counts": {
            "all_items": len(items), "default_visible": len(default_visible),
            "expert_only": len(expert_only), "map_and_list": len(located),
            "list_only": len(list_only), "interior_only": len(interior),
            "coordinates_missing": len(missing),
            "no_natural_location": len(natural),
            "filter_types": sum(len(group["types"]) for group in groups),
        },
        "reference_mismatches": mismatches,
        "monster_types": monster_types,
        "dynamic_limitations": [{
            "id": "yigas_dynamiques", "label": "Rencontres dynamiques de Yigas",
            "placement_kind": "dynamic_unmapped", "mapped_count": 0,
            "claim": (
                "Le jeu choisit ces apparitions selon la zone et l'état de la quête ; elles n'ont pas de position permanente et sont volontairement exclues."
            ),
            "source_url": "https://zeldamods.org/wiki/Yiga_Clan_member_spawns",
        }],
        "rules": [
            "Le mode de la sauvegarde détermine l'affichage initial.",
            "Le réglage Tous les modes permet d'afficher volontairement les exclusivités Expert.",
            "Un point de farm reste visible après une victoire et réapparaît à la lune de sang.",
            "Les objectifs permanents et les activités répétables utilisent des portées distinctes.",
            "Une absence de coordonnées est distinguée d'une collection sans localisation naturelle.",
        ],
    }


def _cartography_quality_audit(items: list[dict], catalog_audit: dict) -> dict:
    """Run reproducible checks of public and interior positions."""
    invalid_world = []
    incomplete_pairs = []
    invalid_interior = []
    identities: set[tuple] = set()
    duplicate_identities = []
    for item in items:
        x, z = item.get("x"), item.get("z")
        if (x is None) != (z is None):
            incomplete_pairs.append(item.get("tracking_id"))
        elif x is not None and (not isinstance(x, (int, float)) or not isinstance(z, (int, float))
                                or not math.isfinite(x) or not math.isfinite(z)
                                or abs(x) > 6000 or abs(z) > 5000):
            invalid_world.append(item.get("tracking_id"))
        identity = (item.get("categorie"), item.get("id"), item.get("hash"), item.get("flag"))
        if identity in identities:
            duplicate_identities.append(item.get("tracking_id"))
        identities.add(identity)
        interior = item.get("interior_chests", [])
        if item.get("interior_position"):
            interior = [item["interior_position"]]
        for point in interior:
            coords = [point.get(axis) for axis in ("x", "y", "z")]
            if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in coords):
                invalid_interior.append(item.get("tracking_id"))
    unexplained = [item.get("tracking_id") for item in items
                   if item.get("location_status") == "coordinates_missing"]
    issues = invalid_world + incomplete_pairs + invalid_interior + duplicate_identities + unexplained
    return {
        "schema_version": 1, "status": "complete" if not issues else "issues",
        **catalog_audit,
        "world_coordinates_checked": sum(item.get("x") is not None for item in items),
        "interior_entries_checked": sum(item.get("display_scope") == "interior_only" for item in items),
        "invalid_world_coordinates": invalid_world,
        "incomplete_coordinate_pairs": incomplete_pairs,
        "invalid_interior_coordinates": invalid_interior,
        "duplicate_stable_identities": duplicate_identities,
        "unexplained_missing_coordinates": unexplained,
    }


def _official_map(catalog: dict, flags: dict[str, object]) -> dict:
    """Reproduce the map counter independently from the coverage metric."""
    dlc_detection = _dlc_detection(flags)
    dlc_evidence = dlc_detection["detected"]
    base_components = {
        "korogus": {
            "faits": sum(_item_done(item, flags) for item in catalog["koroks"]),
            "total": 900,
        },
        "sanctuaires_base": {
            "faits": sum(_done(flags.get(f"Location_Dungeon{number:03d}")) for number in range(120)),
            "total": 120,
        },
        "marqueurs_carte": {
            "faits": sum(_done(flags.get(item["flag"])) for item in catalog["official_map_locations"]),
            "total": 187,
        },
    }
    dlc_components = {
        **base_components,
        "sanctuaires_dlc": {
            "faits": sum(_done(flags.get(f"Location_Dungeon{number:03d}")) for number in range(120, 136)),
            "total": 16,
        },
        "donjon_final_dlc": {
            "faits": int(any(
                _done(flags.get(name))
                for name in (
                    "Location_Dungeon136",
                    "Used_App_FinalTrial",
                    "Die_Boss_FinalTrial",
                    "BalladOfHeroes_Finish",
                )
            )),
            "total": 1,
        },
    }

    def scenario(mode: str, components: dict[str, dict[str, int]]) -> dict:
        done = sum(item["faits"] for item in components.values())
        total = sum(item["total"] for item in components.values())
        percent = 100 * done / total
        return {
            "mode": mode, "faits": done, "total": total,
            "pourcentage": round(percent, 2), "pourcentage_affiche": f"{percent:.2f} %",
            "valeur_par_marqueur": 100 / total, "components": components,
        }

    scenarios = {"base": scenario("base", base_components), "dlc": scenario("dlc", dlc_components)}
    selected_mode = "dlc" if dlc_evidence else "base"
    return {
        **scenarios[selected_mode],
        "selected_mode": selected_mode,
        "selection": "automatique",
        "scenarios": scenarios,
        "override_modes": ["automatique", "base", "dlc"],
        "dlc_detecte": dlc_evidence,
        "preuves_dlc": dlc_detection["evidence"],
        "detection_dlc": "progression DLC présente dans la sauvegarde" if dlc_evidence else
                         "aucune progression DLC détectée ; formule jeu de base sélectionnée automatiquement",
        "visible_dans_le_jeu": _done(flags.get("GameClear")),
        "condition_affichage": "Le jeu affiche ce compteur après la première victoire contre Ganon.",
        "note": "Compteur de carte officiel : chaque marqueur a le même poids. Les quêtes, coffres, souvenirs et l'encyclopédie n'y participent pas.",
    }


def _completion_reference(standard: dict, categories: dict, all_items: list[dict],
                          official_map: dict, manual_required: list[dict],
                          save_context: dict | None = None) -> dict:
    """Derive statuses and profiles from the report instead of frozen state."""
    resolved = []
    for source in standard["categories"]:
        item = dict(source)
        item.pop("current_status", None)
        refs = ([item["report_category"]] if item.get("report_category") else
                list(item.get("report_categories", [])))
        if item["inclusion"] == "informational":
            status = "informational"
        elif refs:
            status = "complete" if all(ref in categories and categories[ref]["total"] > 0 for ref in refs) else "missing"
        elif item["id"] == "donjon_final_dlc":
            status = "complete" if "dlc" in official_map["scenarios"] else "missing"
        elif item["id"] == "amiibo":
            status = "complete" if any(value.get("content_origin") == "amiibo" for value in all_items) else "missing"
        else:
            status = "missing"
        item["current_status"] = status
        resolved.append(item)

    required_incomplete = sum(
        item["inclusion"] == "required" and item["current_status"] != "complete"
        for item in resolved
    )
    status_counts = {
        status: sum(item["current_status"] == status for item in resolved)
        for status in standard["statuses"]
    }
    declared_scoring_categories = set(standard["global_score"]["scoring_categories"])
    implemented_scoring_categories = {
        category_id for category_id, category in categories.items()
        if not category["score_excluded"]
    }
    scored_items = [
        item for category in categories.values() if not category["score_excluded"]
        for item in category["elements"]
    ]
    base_items = [item for item in scored_items if item.get("content_origin", "base") == "base"]
    dlc_origins = {"base", "expansion_bonus", "master_trials", "champions_ballad", "free_update"}
    dlc_items = [item for item in scored_items if item.get("content_origin", "base") in dlc_origins]
    amiibo_items = [item for item in scored_items if item.get("content_origin") == "amiibo"]
    detected_content = official_map["selected_mode"]
    detected_items = dlc_items if detected_content == "dlc" else base_items
    context = save_context or {}
    save_mode = context.get("mode") or ("expert" if _done(context.get("is_expert")) else "normal")

    profile_sets = {"base": base_items, "dlc": dlc_items, "amiibo": amiibo_items}
    scored_item_ids = {id(item) for item in scored_items}
    profile_item_ids = {
        profile_id: {id(item) for item in profile_items}
        for profile_id, profile_items in profile_sets.items()
    }
    for item in all_items:
        item["score_included"] = id(item) in scored_item_ids
        item["score_profiles"] = [
            profile_id for profile_id, item_ids in profile_item_ids.items()
            if id(item) in item_ids
        ]

    def progress(items: list[dict], effective_profile: str) -> dict:
        automatic_done = sum(bool(item["termine"]) for item in items)
        remaining = [item for item in items if not item["termine"]]
        by_category = {}
        for item in remaining:
            entry = by_category.setdefault(item["categorie"], {
                "id": item["categorie"], "label": categories[item["categorie"]]["label"],
                "remaining": 0, "examples": [],
            })
            entry["remaining"] += 1
            if len(entry["examples"]) < 3:
                entry["examples"].append({
                    "tracking_id": item["tracking_id"],
                    "name": item.get("name", item.get("id", "Objectif")),
                })
        return {
            "faits": automatic_done, "total": len(items),
            "pourcentage": round(100 * automatic_done / len(items), 2) if items else 0,
            "mode": "validations automatiques persistantes uniquement",
            "effective_profile": effective_profile, "remaining": len(remaining),
            "blocking_categories": list(by_category.values()),
        }

    profiles = []
    for profile in standard["profiles"]:
        value = dict(profile)
        if profile["id"] == "base":
            value["progress"] = progress(base_items, "base")
            value["available"] = save_mode == "normal"
        elif profile["id"] == "dlc":
            value["progress"] = progress(dlc_items, "dlc")
            value["available"] = save_mode == "normal"
        elif profile["id"] == "automatique":
            value["progress"] = progress(detected_items, detected_content)
            value["selected_content_profile"] = detected_content
            value["available"] = True
        elif profile["id"] == "amiibo":
            value["progress"] = progress(amiibo_items, "amiibo")
            value["progress"]["mode"] = "extension optionnelle, hors du 100 % principal"
            value["available"] = True
        elif profile["id"] == "carte":
            value["progress"] = {**official_map, "mode": "officiel"}
            value["available"] = True
        elif profile["id"] == "expert":
            if save_mode == "expert":
                value["progress"] = progress(detected_items, detected_content)
                value["progress"]["mode"] = "validations automatiques du slot Expert"
                value["available"] = True
                value["selected_content_profile"] = detected_content
            else:
                value["progress"] = {"faits": None, "total": None, "mode": "ouvrir un slot 6 ou 7 du mode Expert"}
                value["available"] = False
        profiles.append(value)

    selected_profile = "expert" if save_mode == "expert" else detected_content
    scored_tracking_ids = [item["tracking_id"] for item in scored_items]
    duplicate_scored_ids = [
        tracking_id for tracking_id, count in Counter(scored_tracking_ids).items() if count > 1
    ]
    armor_owned_ids = {item["id"] for item in categories["armures"]["elements"]}
    special_armor_ids = {item["id"] for item in categories["equipements_particuliers"]["elements"]}
    all_armor_ids = armor_owned_ids | special_armor_ids
    main_armor_ids = {
        item["id"] for item in categories["armures"]["elements"]
        + categories["equipements_particuliers"]["elements"]
        if item.get("content_origin") != "amiibo"
    }
    amiibo_armor_ids = {
        item["id"] for item in categories["armures"]["elements"]
        + categories["equipements_particuliers"]["elements"]
        if item.get("content_origin") == "amiibo"
    }

    return {
        **standard,
        "categories": resolved,
        "profiles": profiles,
        "global_score": {
            **standard["global_score"],
            "available": required_incomplete == 0,
            "reason": ("Référentiel entièrement implémenté ; le score principal utilise uniquement des preuves automatiques persistantes."
                       if required_incomplete == 0 else
                       f"{required_incomplete} catégorie(s) obligatoire(s) restent incomplètes."),
            "profile": selected_profile,
        },
        "selection": {
            "save_mode": save_mode,
            "detected_content_profile": detected_content,
            "selected_profile": selected_profile,
            "choices": ["automatique", "base", "dlc", "amiibo", "expert"],
            "detection": context.get("detection", "flag IsLastPlayHardMode" if save_mode == "expert" else "progression de la sauvegarde"),
        },
        "formula": {
            "expression": "100 × objectifs automatiques uniques validés / objectifs automatiques uniques du profil",
            "unit": "un objectif persistant unique vaut un point",
            "manual_tracking_included": False, "official_map_included": False,
            "informational_categories_included": False, "amiibo_in_main_profile": False,
        },
        "inventory_constraints": {
            "armor_inventory_limit": 100,
            "main_non_amiibo_unique_armor": len(main_armor_ids),
            "amiibo_unique_armor": len(amiibo_armor_ids),
            "all_unique_armor": len(all_armor_ids),
            "all_can_be_held_simultaneously": len(all_armor_ids) <= 100,
            "policy": "L'extension amiibo reste séparée : une collection impossible à conserver simultanément ne bloque jamais le profil principal.",
        },
        "audit": {
            "categories": len(resolved), "axes": len(standard["axes"]),
            "par_statut": status_counts, "obligatoires_incompletes": required_incomplete,
            "scored_objectives": len(scored_items),
            "duplicate_scored_tracking_ids": sorted(duplicate_scored_ids),
            "scoring_category_mismatches": sorted(declared_scoring_categories ^ implemented_scoring_categories),
            "manual_objectives_excluded": len(manual_required),
            "profile_partition": {
                "base": len(base_items), "dlc_additions": len(dlc_items) - len(base_items),
                "amiibo": len(amiibo_items),
                "union": len({id(item) for item in base_items + dlc_items + amiibo_items}),
                "disjoint": len({id(item) for item in base_items + dlc_items + amiibo_items}) == len(dlc_items) + len(amiibo_items),
            },
            "related_but_distinct_milestones": {
                "armor_owned_then_max_level": len(armor_owned_ids),
                "explanation": "Posséder une armure et l'améliorer à quatre étoiles sont deux objectifs successifs distincts.",
            },
        },
    }


def _guide_audit(items: list[dict], map_layers: list[dict]) -> dict:
    guides = [item.get("guide", {}) for item in items + map_layers]
    specificity = {}
    for guide in guides:
        key = guide.get("specificity", "absent")
        specificity[key] = specificity.get(key, 0) + 1
    farm_layers = [item for item in map_layers if item.get("farm")]
    quality_counts = {"niveau_1": 0, "niveau_2": 0, "niveau_3": 0}
    invalid_complete = []
    generic_markers = ("vérifier le dialogue final", "non renseigné", "fiche universelle")
    for item in items + map_layers:
        guide = item.get("guide", {})
        level = guide.get("quality_level")
        if level in {1, 2, 3}:
            quality_counts[f"niveau_{level}"] += 1
        if level == 3:
            text = " ".join(str(value) for value in guide.get("detailed_steps", [])).lower()
            reasons = []
            if len(guide.get("detailed_steps", [])) < 3:
                reasons.append("moins de trois étapes")
            if not guide.get("sources"):
                reasons.append("aucune source")
            if not guide.get("rewards"):
                reasons.append("récompense absente")
            if any(marker in text for marker in generic_markers):
                reasons.append("contenu générique")
            if reasons:
                invalid_complete.append({
                    "tracking_id": item.get("tracking_id"), "raisons": reasons,
                })
    return {
        "schema_version": 2,
        "total": len(guides),
        "version_3": sum(guide.get("version") == 3 for guide in guides),
        "avec_solution_detaillee": sum(bool(guide.get("detailed_steps")) for guide in guides),
        "avec_prerequis": sum(bool(guide.get("prerequisites")) for guide in guides),
        "avec_recompense": sum(bool(guide.get("rewards")) for guide in guides),
        "par_specificite": specificity,
        "par_niveau_qualite": quality_counts,
        "solutions_completes_invalides": invalid_complete,
        "solutions_completes_valides": quality_counts["niveau_3"] - len(invalid_complete),
        "sanctuaires_sans_mecanique": sum(
            item.get("categorie") in {"sanctuaires", "coffres_sanctuaires"}
            and not item.get("guide", {}).get("mechanic") for item in items
        ),
        "korogus_solution_individuelle_verifiee": sum(
            item.get("categorie") == "korogus"
            and item.get("guide", {}).get("specificity") == "verified_korok_puzzle" for item in items
        ),
        "korogus_avec_parcours_cartographique": sum(
            item.get("categorie") == "korogus"
            and item.get("guide", {}).get("korok_reference", {}).get("path_points", 0) >= 2
            for item in items
        ),
        "types_enigmes_korogus": len({
            item.get("guide", {}).get("korok_reference", {}).get("puzzle_type")
            for item in items if item.get("categorie") == "korogus"
        } - {None}),
        "korogus_position_exacte_type_non_invente": sum(
            item.get("categorie") == "korogus"
            and item.get("guide", {}).get("specificity") in {
                "exact_location", "verified_korok_puzzle",
            } for item in items
        ),
        "coffres_monde_acces_individuel_verifie": sum(
            item.get("categorie") == "coffres_monde"
            and item.get("guide", {}).get("specificity") == "verified_chest_access"
            for item in items
        ),
        "coffres_monde_methode_par_famille_verifiee": sum(
            item.get("categorie") == "coffres_monde"
            and item.get("guide", {}).get("specificity") == "verified_chest_family"
            for item in items
        ),
        "coffres_donjons_position_interieure_et_mecanisme": sum(
            item.get("categorie") == "coffres_donjons"
            and bool(item.get("interior_position", {}).get("access"))
            for item in items
        ),
        "coffres_physiques_sanctuaires_documentes": sum(
            len(item.get("guide", {}).get("chest_details", []))
            for item in items if item.get("categorie") == "coffres_sanctuaires"
        ),
        "coffres_par_type_acces": {
            kind: sum(
                item.get("categorie") == "coffres_monde"
                and item.get("chest_access", {}).get("kind") == kind
                for item in items
            )
            for kind in sorted({
                item.get("chest_access", {}).get("kind")
                for item in items if item.get("categorie") == "coffres_monde"
            } - {None})
        },
        "boss_scenarises_niveau_3": sum(
            item.get("categorie") == "bosses_scenarises"
            and item.get("guide", {}).get("quality_level") == 3
            for item in items
        ),
        "mini_boss_permanents_niveau_3": sum(
            item.get("categorie") in {"hinox", "talus", "moldarquors"}
            and item.get("guide", {}).get("specificity") == "verified_boss_variant"
            for item in items
        ),
        "points_combat_farm_niveau_3": sum(
            item.get("guide", {}).get("specificity") == "verified_boss_farm"
            for item in map_layers
        ),
        "boss_par_variante_documentee": {
            variant: sum(
                item.get("guide", {}).get("boss_profile", {}).get("variant") == variant
                for item in items + map_layers
            )
            for variant in sorted({
                item.get("guide", {}).get("boss_profile", {}).get("variant")
                for item in items + map_layers
            } - {None})
        },
        "points_farm_avec_avertissement_lune_de_sang": sum(
            any("lune de sang" in warning.lower() for warning in item.get("guide", {}).get("warnings", []))
            for item in farm_layers
        ),
        "points_farm_total": len(farm_layers),
        "sources": [
            "BOTW Object Map pour les coordonnées et les données d'objets",
            "Index de solutions de sanctuaires pour le contrôle des mécanismes",
            "BOTW Object Map pour les 33 types d'énigmes des 900 Korogus",
            "BotW Unexplored et Zelda Dungeon pour les correspondances, parcours et contrôles individuels",
            "ObjMap pour les paramètres individuels et groupes d'acteurs des 1 361 coffres du monde",
            "Zelda Dungeon pour les propriétés des coffres et les mécanismes des sanctuaires et donjons",
            "Encyclopédie d'Hyrule et fiches Zelda Dungeon pour les variantes, points faibles et phases des boss",
        ],
    }


def _nomenclature_audit(items: list[dict], map_layers: list[dict]) -> dict:
    """Check visible text, guides, and every armor-upgrade recipe."""
    reference = load_nomenclature_reference()
    visible_keys = {"name", "label", "region", "subtype", "content_origin_label",
                    "action", "completion_condition", "reward", "contenu"}
    forbidden = tuple(reference.get("forbidden_visible_tokens", [])) + (
        "rouge/de base", "bleu/intermédiaire", "blanc/noir", "main_quests",
        "shrine_quests", "side_quests", "pyschologique", "quans s'arrêter",
        "Malanya", "Filet antique", "Selle antique", "Bouclier Hylien",
        "Hyrule central",
    )
    issues = []

    def inspect_text(tracking_id: str | None, path: str, value: str) -> None:
        for token in forbidden:
            if token.lower() in value.lower():
                issues.append({"tracking_id": tracking_id, "champ": path,
                               "valeur": value, "motif": token})

    skipped_guide_keys = {"sources", "objective_key", "quest_evidence", "category"}
    catalog_visible_keys = visible_keys | {
        "trial", "nearby", "secteur", "body_part", "detection", "location",
        "item", "title", "description", "warning", "warnings", "preparation",
        "prerequisites", "rewards", "steps",
    }

    def walk_guide(tracking_id: str | None, value: object, path: str = "guide") -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key not in skipped_guide_keys:
                    walk_guide(tracking_id, child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk_guide(tracking_id, child, f"{path}[{index}]")
        elif isinstance(value, str) and not value.startswith(("http://", "https://")):
            inspect_text(tracking_id, path, value)

    def walk_catalog(value: object, path: str = "catalog", visible: bool = False) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                walk_catalog(child, f"{path}.{key}", visible or key in catalog_visible_keys)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk_catalog(child, f"{path}[{index}]", visible)
        elif visible and isinstance(value, str) and not value.startswith(("http://", "https://")):
            inspect_text(None, path, value)

    for item in items + map_layers:
        tracking_id = item.get("tracking_id")
        for key in visible_keys:
            value = item.get(key)
            if isinstance(value, str):
                inspect_text(tracking_id, key, value)
        walk_guide(tracking_id, item.get("guide", {}))

    localized_catalog = load_catalog()
    walk_catalog(localized_catalog)
    recipe_reference = reference.get("armor_recipe_materials_by_id", {})
    recipe_occurrences = 0
    recipe_material_ids = set()
    for armor in localized_catalog.get("armor_owned", []):
        for level, recipe in armor.get("recettes", {}).items():
            for material in recipe:
                recipe_occurrences += 1
                material_id = material.get("id")
                recipe_material_ids.add(material_id)
                expected = recipe_reference.get(material_id)
                actual = material.get("name")
                path = f"recettes.{level}.{material_id}"
                if expected is None:
                    issues.append({"tracking_id": armor.get("id"), "champ": path,
                                   "valeur": actual, "motif": "matériau sans référence française"})
                elif actual != expected:
                    issues.append({"tracking_id": armor.get("id"), "champ": path,
                                   "valeur": actual, "motif": f"nom attendu : {expected}"})
                if isinstance(actual, str):
                    inspect_text(armor.get("id"), path, actual)

    compendium_reference = reference.get("compendium_overrides_by_id", {})
    compendium_by_id = {item.get("id"): item for item in localized_catalog.get("compendium", [])}
    for internal_id, expected in compendium_reference.items():
        actual = compendium_by_id.get(internal_id)
        if actual is None:
            issues.append({"tracking_id": internal_id, "champ": "compendium",
                           "valeur": None, "motif": "entrée de l'encyclopédie absente"})
            continue
        for field, expected_value in expected.items():
            if actual.get(field) != expected_value:
                issues.append({"tracking_id": internal_id, "champ": f"compendium.{field}",
                               "valeur": actual.get(field),
                               "motif": f"valeur attendue : {expected_value}"})
    for index, item in enumerate(localized_catalog.get("canonical", {}).get("other", [])):
        inspect_text(None, f"canonical.other[{index}].name", item.get("name", ""))
    enemy_layers = [item for item in map_layers if item.get("layer_type", "").startswith("enemy_")]
    return {
        "schema_version": 3,
        "locale": "fr-FR",
        "statut": "complet" if not issues else "à corriger",
        "elements_visibles_controles": len(items) + len(map_layers),
        "points_ennemis_controles": len(enemy_layers),
        "sous_types_ennemis": len({item.get("subtype") for item in enemy_layers}),
        "recettes_armures_controlees": recipe_occurrences,
        "materiaux_recettes_uniques": len(recipe_material_ids),
        "variantes_gardien_controlees": len(compendium_reference),
        "objectifs_annexes_controles": len(localized_catalog.get("canonical", {}).get("other", [])),
        "anomalies": issues,
        "reference_schema_version": reference.get("schema_version"),
        "champs_de_fiches_controles_recursivement": True,
        "identifiants_techniques_preserves": True,
        "note": "Les graphies officielles du jeu sont conservées, même lorsqu'elles paraissent inhabituelles.",
    }


def _add_nearby_phrases(value) -> None:
    """Give the French interface each place name already agreed after "près"."""
    if isinstance(value, dict):
        if isinstance(value.get("nearby"), str) and value["nearby"]:
            value["nearby_phrase"] = near(value["nearby"])
        for child in value.values():
            _add_nearby_phrases(child)
    elif isinstance(value, list):
        for child in value:
            _add_nearby_phrases(child)


def analyze(flags: dict[str, object], inventory: list[dict] | None = None,
            save_context: dict | None = None,
            *, use_precompiled_nomenclature_audit: bool = True) -> dict:
    catalog = _apply_solution_reference(
        _apply_cartography_reference(copy.deepcopy(load_catalog()))
    )
    _enrich_service_names(catalog)
    definitions = (
        ("sanctuaires", "Sanctuaires", "shrines", "flags", False),
        ("coffres_sanctuaires", "Coffres des sanctuaires", "shrine_chests", "shrine_chests", False),
        ("coffres_monde", "Coffres du monde", "world_chests", "flags", False),
        ("coffres_donjons", "Coffres des donjons", "dungeon_chests", "flags", False),
        ("quetes_principales", "Quêtes principales", "main_quests", "flags", False),
        ("quetes_sanctuaires", "Quêtes de sanctuaire", "shrine_quests", "flags", False),
        ("quetes_secondaires", "Quêtes secondaires", "side_quests", "flags", False),
        ("souvenirs", "Souvenirs", "memories", "flags", False),
        ("korogus", "Korogus", "koroks", "flags", False),
        ("tours", "Tours", "towers", "flags", False),
        ("lieux", "Lieux nommés", "locations", "flags", False),
        ("hinox", "Hinox", "hinoxes", "flags", False),
        ("talus", "Lithoroks", "taluses", "flags", False),
        ("moldarquors", "Moldarquors", "moldugas", "flags", False),
        ("compendium", "Encyclopédie d'Hyrule", "compendium", "flags", False),
        ("armures", "Armures améliorables possédées", "armor_owned", "armor", False),
        ("armures_max", "Armures au niveau maximal", "armor_owned", "armor_max", False),
        ("equipements_particuliers", "Équipements particuliers possédés", "special_armor", "inventory", False),
        ("harnachements", "Filets et selles obtenus", "horse_gear", "flags", False),
        ("grandes_fees", "Libération des quatre Grandes Fées", "great_fairies", "flags", False),
        ("malanya", "Marlon", "malanya", "flags", False),
        ("epreuves_epee", "Épreuves de l'épée", "trial_of_the_sword", "flags", False),
        ("medailles_kilton", "Médailles de Kilton", "kilton_medals", "flags", False),
        ("recompenses_uniques", "Récompenses uniques", "unique_rewards", "flags", False),
        ("objets_speciaux", "Objets spéciaux et DLC", "special_items", "flags", False),
        # These two views detail achievements already counted elsewhere.
        ("creatures_divines", "Créatures divines", "divine_beasts", "flags", True),
        ("bosses_scenarises", "Boss scénarisés et DLC", "scripted_bosses", "flags", True),
        ("bonus_expansion", "Coffres bonus du pass d'extension", "expansion_bonus_chests", "flags", True),
        ("ameliorations_prodiges", "Pouvoirs des Prodiges améliorés", "champion_upgrades", "flags", True),
        ("fonctionnalites_dlc", "Fonctionnalités du pass d'extension", "dlc_features", "features", True),
        ("tresors_chiens", "Trésors indiqués par les chiens", "manual_dogs", "manual", True),
    )
    categories = {}
    for key, label, source, mode, score_excluded in definitions:
        source_items = (_manual_dog_treasures(catalog) if source == "manual_dogs"
                        else catalog.get(source, []))
        report = (_evaluate_chests(source_items, flags) if mode == "shrine_chests"
                  else _evaluate_armor(source_items, inventory, mode == "armor_max")
                  if mode in {"armor", "armor_max"}
                  else _evaluate_inventory_items(source_items, inventory, key)
                  if mode == "inventory"
                  else _evaluate_dlc_features(source_items, flags)
                  if mode == "features"
                  else _evaluate_manual(source_items, key)
                  if mode == "manual"
                  else _evaluate(source_items, flags, key))
        report["label"] = label
        report["score_excluded"] = score_excluded
        for item in report["elements"]:
            _apply_filter_metadata(item, key)
            _scope_metadata(item)
            item["guide"] = build_guide(item, key, flags)
        categories[key] = report

    automatic_items = [item for data in categories.values() for item in data["elements"]]
    map_layers = _prepare_map_layers(catalog.get("map_layers", []))
    all_items = automatic_items + map_layers
    for item in all_items:
        item["tracking_id"] = _tracking_id(item)
    official_map = _official_map(catalog, flags)
    standard = load_completion_standard()
    effective_context = dict(save_context or {})
    if "mode" not in effective_context and _done(flags.get("IsLastPlayHardMode")):
        effective_context.update({"mode": "expert", "is_expert": True,
                                  "detection": "flag IsLastPlayHardMode"})
    reference = _completion_reference(
        standard, categories, all_items, official_map,
        categories["tresors_chiens"]["elements"], effective_context,
    )
    automatic_profile = next(profile for profile in reference["profiles"] if profile["id"] == "automatique")
    done = automatic_profile["progress"]["faits"]
    total = automatic_profile["progress"]["total"]
    filter_groups = _filter_groups(all_items)
    save_mode = "expert" if effective_context.get("mode") == "expert" else "normal"
    cartography_audit = _cartography_quality_audit(all_items, catalog.get("cartography_audit", {}))
    report = {
        "schema_version": 17,
        "categories": categories,
        "synthese": {
            "faits": done, "total": total,
            "pourcentage": round(100 * done / total, 2) if total else 0,
            "libelle": "Indice de couverture automatique",
            "note": "Indice du compagnon, distinct du pourcentage de carte affiché par le jeu.",
        },
        # Compatibility key for scripts that consume the technical summary.
        "synthese_technique": {"faits": done, "total": total,
                               "pourcentage": round(100 * done / total, 2) if total else 0},
        "carte_officielle": official_map,
        "referentiel_100": reference,
        "elements": automatic_items,
        "map_layers": map_layers,
        "audit_guides": _guide_audit(automatic_items, map_layers),
        "audit_solutions": {
            **catalog.get("solution_audit", {}),
            "sources": catalog.get("solution_sources", []),
        },
        "audit_nomenclature": (
            copy.deepcopy(load_runtime_nomenclature_audit())
            if use_precompiled_nomenclature_audit
            else _nomenclature_audit(automatic_items, map_layers)
        ),
        "filter_groups": filter_groups,
        "filter_scope_audit": _filter_scope_audit(all_items, filter_groups, save_mode),
        "audit_dlc": catalog.get("dlc_audit", {}),
        "audit_cartographie": {
            **cartography_audit,
            "sources": catalog.get("cartography_sources", []),
        },
        "suivi_manuel": catalog.get("manual", {}),
        "couverture": {
            "automatique": [label for _key, label, _source, _mode, excluded in definitions if not excluded],
            "vues_sans_double_compte": [label for _key, label, _source, _mode, excluded in definitions if excluded],
            "cartographique_informatif": [group["label"] for group in _filter_groups(map_layers)],
            "manuel": ["Trésors de chiens"],
            "non_mesurable_fiablement": [
                "Tous les coffres du monde (le jeu ne mémorise pas l'ouverture de beaucoup d'entre eux)",
                "Tous les ennemis ordinaires (réapparition à la lune de sang)",
                "Objets consommables et armes cassables",
            ],
        },
    }
    _add_nearby_phrases(report)
    return report
