import re
import unittest

from pathlib import Path

from botw_companion.analyzer import analyze
from botw_companion.french_places import near
from botw_companion.resources import (load_catalog, load_nomenclature_reference,
                                      load_solution_reference)


class FrenchLocalizationTests(unittest.TestCase):
    def test_reference_names_are_french(self):
        catalog = load_catalog()
        by_id = lambda group, key: next(x for x in catalog[group] if x["id"] == key)
        self.assertEqual(by_id("shrines", "Dungeon000")["name"], "Sanctuaire de Ta'Mur")
        self.assertEqual(by_id("main_quests", "destroyganon")["name"], "Abattre Ganon")
        self.assertEqual(by_id("side_quests", "miskothegreatbandit")["name"], "Le trésor de Lambda")
        self.assertEqual(by_id("memories", "apremonition")["name"], "Le présage")
        self.assertEqual(by_id("armor_owned", "Armor_116_Upper")["name"], "Tunique de Prodige")

    def test_french_interface_receives_the_agreed_place_phrase(self):
        from botw_companion.i18n.presentation import present
        items = [item for item in analyze({})["map_layers"] if item.get("nearby")]
        self.assertTrue(items)
        self.assertTrue(all(item["nearby_phrase"] == near(item["nearby"]) for item in items))
        # Every report is built by analyze(), so no place name may lack its phrase.
        pending = [analyze({})]
        while pending:
            value = pending.pop()
            if isinstance(value, dict):
                if value.get("nearby"):
                    self.assertEqual(value.get("nearby_phrase"), near(value["nearby"]))
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
        shown = present(items[0], "en")
        self.assertEqual(shown["nearby_phrase"], shown["nearby"])

    def test_joined_progress_step_leaves_no_french_behind(self):
        from botw_companion.i18n.presentation import translate_text
        step = "Progression interne détectée - Le journal a enregistré : Fleur obtenue."
        self.assertEqual(translate_text(step, "en"),
                         "Internal progress detected - The quest log recorded: Flower obtained.")

    def test_russian_game_titles_are_quoted_once(self):
        import json
        from pathlib import Path
        game = json.loads((Path(__file__).resolve().parents[1] / "botw_companion/locales/ru/game.json").read_text(encoding="utf-8"))
        for section, prefixes in (("trials_by_id", ("",)), ("names_by_id", ("main_quests:", "side_quests:", "shrine_quests:"))):
            for identity, name in game[section].items():
                if identity.startswith(prefixes):
                    self.assertRegex(name, r"^«[^«»]+»$", identity)

    def test_armor_outside_any_set_is_not_called_a_set(self):
        text = repr(analyze({}))
        self.assertIn("Pièce hors ensemble", text)
        self.assertNotIn("l'ensemble sans ensemble", text)

    def test_sword_trial_rooms_use_the_game_enemy_names(self):
        from botw_companion.resources import load_solution_reference
        text = " ".join(f"{room['enemies']} {room['strategy']}" for room in load_solution_reference()["trial_rooms"])
        for unofficial in ("Sorcier météore", "crache-", "juniors", "argenté", "Octo des rochers", "Octos d'eau"):
            self.assertNotIn(unofficial, text)

    def test_every_macos_update_state_message_has_an_exact_translation(self):
        import json
        root = Path(__file__).resolve().parents[1] / "botw_companion"
        relay = (root / "macos_update_relay.sh").read_text(encoding="utf-8")
        messages = set(re.findall(r'write_state \w+ "([^"]+)"', relay))
        self.assertGreaterEqual(len(messages), 24)
        prose = json.loads((root / "locales/en/prose.json").read_text(encoding="utf-8"))["strings"]
        self.assertEqual(messages - prose.keys(), set())

    def test_joined_lists_follow_each_language_punctuation(self):
        from botw_companion.i18n.presentation import present
        item = {"contenu": "Rubis ; Opale brute"}
        self.assertNotIn(" ; ", present(item, "en")["contenu"])
        self.assertEqual(present(item, "fr")["contenu"], item["contenu"])

    def test_armor_upgrade_quantities_match_the_game_recipes(self):
        # Checked against the game's recipe files; the third-party tracker used
        # to build the catalog disagreed on these ten quantities.
        by_name = {entry["name"]: entry for entry in load_catalog()["armor_owned"]}
        amounts = lambda name, level: sorted(m["quantity"] for m in by_name[name]["recettes"][level])
        self.assertEqual(amounts("Bottes des sables", "3"), [2, 15])
        self.assertEqual(amounts("Bottes des sables", "4"), [4, 15])
        self.assertEqual(amounts("Casque de pierre", "2"), [3, 4])
        self.assertEqual(amounts("Casque de pierre", "4"), [2, 5])
        self.assertEqual(amounts("Casque de soldat", "3"), [2, 2])
        self.assertEqual(amounts("Casque de soldat", "4"), [2, 2])
        for name in ("Armure de soldat", "Jambières de soldat"):
            self.assertEqual(amounts(name, "3"), [1, 3])
            self.assertEqual(amounts(name, "4"), [2, 2])

    def test_compendium_tabs_use_the_game_names_in_every_language(self):
        from botw_companion.i18n.presentation import present
        entries = analyze({})["categories"]["compendium"]["elements"]
        sections = {item["section"] for item in entries}
        self.assertEqual(sections, {"Animaux", "Monstres", "Matériaux", "Armes", "Trésors"})
        shown = {item["section"]: present(item, "en")["section"] for item in entries}
        self.assertEqual(shown, {"Animaux": "Creatures", "Monstres": "Monsters", "Matériaux": "Materials",
                                 "Armes": "Equipment", "Trésors": "Treasure"})

    def test_zora_is_lowercase_only_as_an_adjective(self):
        from botw_companion.localization import localize_editorial_text
        self.assertEqual(localize_editorial_text("Retourne au domaine Zora."), "Retourne au domaine Zora.")
        self.assertEqual(localize_editorial_text("Zora Armor"), "Armure zora")

    def test_localization_does_not_change_technical_ids(self):
        import json
        from importlib.resources import files
        localized = load_catalog()
        raw = json.loads(files("botw_companion.data").joinpath("catalog.json").read_text(encoding="utf-8"))
        for group in ("shrines", "main_quests", "side_quests", "compendium", "armor_owned"):
            self.assertEqual([x.get("id") for x in localized[group]], [x.get("id") for x in raw[group]])
            self.assertEqual([x.get("flag") for x in localized[group]], [x.get("flag") for x in raw[group]])

    def test_chest_contents_and_regions_are_localized(self):
        catalog = load_catalog()
        self.assertEqual(catalog["world_chests"][0]["contenu"], "Flèche de feu x10")
        self.assertEqual(catalog["shrines"][0]["region"], "Ordinn")
        self.assertEqual(catalog["compendium"][0]["name"], "Cheval")

    def test_localization_preserves_alternative_dlc_flags(self):
        catalog = load_catalog()
        arquor = next(item for item in catalog["scripted_bosses"] if item["id"] == "arquor-rex")
        self.assertIn("BalladOfHeroGerudo_FirstKillSandwormR", arquor["any_flags"])

    def test_step_seven_corrects_display_text_without_touching_ids(self):
        catalog = load_catalog()
        trials = catalog["trial_of_the_sword"]
        self.assertEqual(trials[0]["name"], "Épreuves basiques de l'épée")
        self.assertEqual(trials[0]["region"], "Épreuves de l'épée")
        self.assertEqual(next(x for x in catalog["malanya"] if x["id"] == "malanya")["name"],
                         "Réveiller Marlon")
        import json
        from importlib.resources import files
        raw = json.loads(files("botw_companion.data").joinpath("catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog["map_layers"][0]["id"], raw["map_layers"][0]["id"])
        self.assertEqual(catalog["map_layers"][0]["acteur"], raw["map_layers"][0]["acteur"])

    def test_corrective_step_six_has_an_independent_french_reference(self):
        reference = load_nomenclature_reference()
        self.assertEqual(reference["schema_version"], 2)
        self.assertEqual(reference["locale"], "fr-FR")
        self.assertGreaterEqual(len(reference["exact"]), 100)
        self.assertEqual(len(reference["armor_recipe_materials_by_id"]), 81)
        self.assertEqual(len(reference["compendium_overrides_by_id"]), 12)
        self.assertTrue(reference["forbidden_visible_tokens"])
        self.assertTrue(reference["sources"])

    def test_corrective_step_six_translates_all_external_quest_facts(self):
        report = analyze({})
        quests = [item for category in ("quetes_principales", "quetes_sanctuaires", "quetes_secondaires")
                  for item in report["categories"][category]["elements"]]
        visible = [text for item in quests for text in (
            item["name"], item["guide"].get("quest_giver", ""),
            *item["guide"]["rewards"], *item["guide"]["prerequisites"],
            *item["guide"]["preparation"],
        )]
        forbidden = load_nomenclature_reference()["forbidden_visible_tokens"]
        self.assertFalse(any(token.lower() in text.lower() for token in forbidden for text in visible))
        joined = "\n".join(visible)
        self.assertIn("Couronne de Midona", joined)
        self.assertIn("Chausses de Tingle", joined)
        self.assertIn("Masque spectral", joined)
        self.assertIn("Destrier de légende 0.1 ; Photo des Prodiges", joined)

    def test_all_changed_character_names_use_french_european_names(self):
        report = analyze({})
        quests = [item for category in ("quetes_principales", "quetes_sanctuaires", "quetes_secondaires")
                  for item in report["categories"][category]["elements"]]
        by_internal_id = {item.get("quest_internal_id"): item for item in quests}
        reference = load_nomenclature_reference()["exact"]
        raw_facts = load_solution_reference()["quest_facts"]
        checked = 0
        for internal_id, facts in raw_facts.items():
            giver = facts.get("giver")
            if not giver or internal_id not in by_internal_id:
                continue
            expected_name = reference.get(giver, giver)
            item = by_internal_id[internal_id]
            self.assertEqual(item["quest_facts"]["giver"], expected_name)
            self.assertEqual(item["guide"]["quest_giver"], expected_name)
            checked += 1
        self.assertGreaterEqual(checked, 100)

        givers = {(item.get("guide") or {}).get("quest_giver") for item in quests}
        facts = {item.get("quest_facts", {}).get("giver") for item in quests}
        expected = {"Noïa", "Asarim", "Pru'ha", "Kangis", "Sérasieh", "Grosaillieh",
                    "Vocah", "Coconoa", "Pahya", "Canel", "Jitato", "Alfine"}
        forbidden = {"Hestu", "Kass", "Purah", "Pikango", "Bolson", "Hudson",
                     "Cado", "Koko", "Paya", "Symin", "Jiahto", "Finley"}
        self.assertTrue(expected <= givers)
        self.assertTrue(expected <= facts)
        self.assertFalse(forbidden & givers)
        self.assertFalse(forbidden & facts)
        self.assertIn("Benjamin", givers)
        self.assertNotIn("Benjaminmin", givers)

    def test_corrective_step_six_audit_is_recursive_and_clean(self):
        audit = analyze({})["audit_nomenclature"]
        self.assertEqual(audit["schema_version"], 3)
        self.assertTrue(audit["champs_de_fiches_controles_recursivement"])
        self.assertEqual(audit["recettes_armures_controlees"], 514)
        self.assertEqual(audit["materiaux_recettes_uniques"], 81)
        self.assertEqual(audit["variantes_gardien_controlees"], 12)
        self.assertEqual(audit["statut"], "complet")
        self.assertEqual(audit["anomalies"], [])

    def test_all_armor_recipe_materials_use_the_official_french_reference(self):
        catalog = load_catalog()
        expected = load_nomenclature_reference()["armor_recipe_materials_by_id"]
        occurrences = []
        for armor in catalog["armor_owned"]:
            for recipe in armor.get("recettes", {}).values():
                occurrences.extend(recipe)
        self.assertEqual(len(occurrences), 514)
        self.assertEqual({material["id"] for material in occurrences}, set(expected))
        for material in occurrences:
            self.assertEqual(material["name"], expected[material["id"]])

    def test_remaining_compendium_and_completion_labels_are_french(self):
        catalog = load_catalog()
        names = {item["name"] for item in catalog["compendium"]}
        self.assertIn("Glaive de Gardien 1.0", names)
        self.assertIn("Lance de Gardien 2.0", names)
        self.assertIn("Bouclier de Gardien 1.0", names)
        other = {item["name"] for item in catalog["canonical"]["other"]}
        self.assertIn("Parler à Canel après avoir complété l'encyclopédie d'Hyrule", other)
        self.assertIn("Parler à Noïa après avoir trouvé les 900 noix Korogus", other)
        self.assertIn("Réveiller la grande fée Cotura", other)
        self.assertIn("Réveiller Marlon", other)
        forbidden = load_nomenclature_reference()["forbidden_visible_tokens"]
        self.assertFalse(any(token.lower() in name.lower()
                             for token in forbidden for name in names | other))
        by_id = {item["id"]: item for item in catalog["compendium"]}
        for internal_id, expected in load_nomenclature_reference()["compendium_overrides_by_id"].items():
            self.assertEqual({field: by_id[internal_id][field] for field in expected}, expected)

    def test_corrective_step_six_replaces_numbered_persistent_boss_names(self):
        report = analyze({})
        bosses = [item for category in ("hinox", "talus", "moldarquors")
                  for item in report["categories"][category]["elements"]]
        import re
        self.assertEqual(len(bosses), 84)
        self.assertFalse(any(re.search(r" \d+$", item["name"]) for item in bosses))
        self.assertTrue(all(item.get("nearby") and item["name"].endswith(" - près " + near(item["nearby"]))
                            for item in bosses))
        self.assertFalse(any(re.search(r"près de [A-ZÀ-ÝÎ][a-zà-ÿ]+ (de|du|des) ", item["name"]) for item in bosses))
        self.assertEqual(near("Quais"), "des quais")
        self.assertEqual(near("Relais du lac"), "du relais du lac")
        self.assertEqual(near("Île Finalis"), "de l'île Finalis")
        self.assertEqual(near("Ancien parc de la forêt"), "de l'ancien parc de la forêt")
        self.assertEqual(near("Vah'Ruta"), "de Vah'Ruta")


if __name__ == "__main__":
    unittest.main()
