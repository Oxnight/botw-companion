"""Regression tests for game terminology and conditional API prose."""
import copy
import json
from pathlib import Path
import re
import tempfile
import unittest

from botw_companion.analyzer import analyze
from botw_companion.blood_moon import blood_moon_status
from botw_companion.dsu.manager import DsuManager
from botw_companion.english import english_presentation, translate_text, TECHNICAL_FIELDS
from botw_companion.platforms import platform_metadata
from botw_companion.quest_walkthroughs import QUEST_WALKTHROUGHS
from botw_companion.resources import load_catalog
import test_analyzer as analyzer_fixture
from tools.localization_checks import has_french_prose, has_bad_english

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {'shrines': 'sanctuaires', 'shrine_chests': 'coffres_sanctuaires',
              'compendium': 'compendium', 'armor_owned': 'armures',
              'special_armor': 'equipements_particuliers', 'main_quests': 'quetes_principales',
              'shrine_quests': 'quetes_sanctuaires', 'side_quests': 'quetes_secondaires'}


def prose_failures(value, field='', path=''):
    """Ignore protocol identifiers and personal data, including descendants."""
    if field in TECHNICAL_FIELDS or field.endswith(('_flag', '_path', '_id', '_url', '_sha256')):
        return []
    if isinstance(value, dict):
        return [failure for k, child in value.items()
                for failure in prose_failures(child, k, path + '/' + k)]
    if isinstance(value, list):
        return [failure for i, child in enumerate(value)
                for failure in prose_failures(child, field, path + '/' + str(i))]
    if isinstance(value, str):
        if re.fullmatch(r'(?:[a-z][a-z0-9_]*:[A-Za-z0-9_:.-]+|[a-z][a-z0-9]*_[a-z0-9_]+)', value):
            return []
        if has_french_prose(value) or has_bad_english(value):
            return [(path, value)]
    return []


class TranslationRegressionTests(unittest.TestCase):
    def test_compendium_variants_retain_actor_numbers_and_localized_names(self):
        raw = json.loads((ROOT / 'botw_companion/data/catalog.json').read_text(encoding='utf-8'))
        reference = json.loads((ROOT / 'tests/fixtures/official_english_names.json').read_text(encoding='utf-8'))
        by_name = {row['name']: row for row in raw['canonical']['compendium']}
        by_actor = {row['id']: row for row in raw['compendium']}
        for row in reference['names']:
            if row['group'] == 'compendium':
                expected = by_name[row['expected'].replace('’', "'")]
                actual = by_actor[row['id']]
                with self.subTest(actor=row['id']):
                    for field in ('name', 'section', 'number', 'dlc_number', 'master_number', 'dlc_master_number'):
                        self.assertEqual(actual[field], expected[field])
        localized = {item['id']: item for item in load_catalog()['compendium']}
        for family, noun in [('Sword', 'Glaive'), ('Lsword', 'Hache'), ('Spear', 'Lance'), ('Shield', 'Bouclier')]:
            for level in (1, 2, 3):
                actor = f'Weapon_{family}_{12 + level:03d}'
                with self.subTest(actor=actor):
                    self.assertEqual(localized[actor]['name'], f'{noun} de Gardien {level}.0')
                    self.assertEqual(localized[actor]['number'], by_actor[actor]['number'])

    def test_english_compendium_instructions_and_upgrade_diagnostics(self):
        item = next(row for row in self.english['categories']['compendium']['elements'] if row['name'] == 'Donkey')
        self.assertEqual(item['guide']['title'], 'Supporting guide - Donkey')
        for entry in self.english['categories']['compendium']['elements']:
            with self.subTest(actor=entry['id']):
                self.assertEqual(entry['guide']['current_action'],
                                 f"Find the subject - Look for {entry['name']} in the {entry['section']} section.")
        self.assertEqual(translate_text(' → niveau 3 (10/15)'), ' → level 3 (10/15)')
        self.assertEqual(translate_text('Le relais macOS n’a pas pu démarrer.'), 'The macOS update helper could not start.')

    def test_english_lab_detail_distinguishes_map_coordinates_and_placement(self):
        lab = next(item for item in self.english['map_layers'] if item['name'] == 'Akkala Ancient Tech Lab')
        self.assertEqual(lab['placement_label'], 'Confirmed fixed placement')
        self.assertEqual(lab['coverage_label'], 'Fixed placements confirmed in game data')
        self.assertEqual(lab['location_status_label'], 'Confirmed coordinates')

    def test_english_quest_start_and_locked_chest_instructions(self):
        items = {item['tracking_id']: item for item in self.english['elements']}
        quest = items['quetes_sanctuaires:theskullseye']['guide']
        self.assertIn('near Akkala Ancient Tech Lab and then speak', quest['steps'][0]['instruction'])
        self.assertIn('near Akkala Ancient Tech Lab and then speak', quest['current_action'])
        chest = items['coffres_monde:MainField-562065515']['guide']
        self.assertIn('Listen for the cue and watch for the locked chest to change color.',
                      chest['detailed_steps'])
        self.assertIn('Open the unlocked chest and save.', chest['detailed_steps'])
        self.assertEqual(translate_text('Position intérieure X -0.0, Y 102.8, Z 123.5'),
                         'Interior position X -0.0, Y 102.8, Z 123.5')
        self.assertEqual(translate_text('Rejoins Position intérieure X -1.0, Y 2.0, Z 3.0.'),
                         'Go to interior position X -1.0, Y 2.0, Z 3.0.')

    def test_french_forest_labels_form_a_single_region_filter(self):
        forest = "Grande forêt d'Hyrule"
        rows = self.french['elements'] + self.french['map_layers']
        regions = {item['region'] for item in rows if (item.get('region') or '').casefold() == forest.casefold()}
        self.assertEqual(regions, {forest})
        noia = next(item for item in rows if item['tracking_id'] == 'recompenses_uniques:cadeau-noia')
        self.assertEqual(noia['region'], forest)
        french_items = {item['tracking_id']: item for item in self.french['elements']}
        english_items = {item['tracking_id']: item for item in self.english['elements']}
        for name, giver, english_giver in (
            ('afreezingrod', 'Almus', 'Kula'),
            ('thekoroktrials', 'Papistus', 'Chio'),
            ('legendaryrabbittrial', 'Pecanis', 'Peeks'),
            ('riddlesofhyrule', 'Cernus', 'Walton'),
        ):
            with self.subTest(quest=name):
                key = 'quetes_secondaires:' + name
                french = french_items[key]
                english = english_items[key]
                self.assertEqual(french['quest_facts']['location'], forest)
                self.assertIn(f'Donneur : {giver} - {forest}', french['guide']['preparation'])
                self.assertIn(f'Quest giver: {english_giver} - Great Hyrule Forest',
                              english['guide']['preparation'])

    def test_blood_moon_before_leaving_the_great_plateau(self):
        status = english_presentation(blood_moon_status({}))
        self.assertEqual(status['status'], 'not_started')
        self.assertEqual(status['status_label'], 'Available after leaving the Great Plateau')

    def test_classified_envelope_name_and_guide_match_the_game(self):
        catalog_key = 'unique_rewards:enveloppe-confidentielle'
        tracking_key = 'recompenses_uniques:enveloppe-confidentielle'
        french_names = json.loads((ROOT / 'botw_companion/locales/fr/game.json').read_text())['names_by_id']
        self.assertEqual(french_names[catalog_key], 'Enveloppe secrète')
        expected = (
            (self.french, 'Enveloppe secrète', 'Accompagnement - Enveloppe secrète',
             'Obtiens l’enveloppe secrète, puis effectue une sauvegarde.'),
            (self.english, 'Classified Envelope', 'Supporting guide - Classified Envelope',
             'Obtain the Classified Envelope, then save the game.'),
        )
        for report, name, title, instruction in expected:
            with self.subTest(name=name):
                item = next(item for item in report['elements'] if item['tracking_id'] == tracking_key)
                self.assertEqual(item['name'], name)
                self.assertEqual(item['flag'], 'HatenoMini_CameraBoy_GetReward')
                self.assertEqual(item['guide']['title'], title)
                self.assertIn(instruction, [step['instruction'] for step in item['guide']['steps']])
        self.assertEqual(translate_text('Enveloppe confidentielle'), 'Classified Envelope')

    def test_french_hylian_shield_name_by_actor(self):
        item = next(item for item in self.french['elements']
                    if item['tracking_id'] == 'compendium:Weapon_Shield_030')
        self.assertEqual(item['name'], "Bouclier d'Hylia")
        self.assertEqual(item['guide']['title'], "Accompagnement - Bouclier d'Hylia")

    def test_final_trial_display_name_uses_the_champions_ballad(self):
        data = ROOT / 'botw_companion/data'
        raw = json.loads((data / 'catalog.json').read_text(encoding='utf-8'))
        maps = json.loads((data / 'cartography_reference.json').read_text(encoding='utf-8'))
        chests = [item for item in raw['dungeon_chests'] if item['secteur'] == 'FinalTrial']
        self.assertEqual(len(chests), 7)
        for report, label in (
            (self.french, "Épreuve finale de l'Ode aux Prodiges"),
            (self.english, "Final Trial (The Champions' Ballad)"),
        ):
            rows = {row['id']: row for row in report['categories']['coffres_donjons']['elements']}
            for chest in chests:
                with self.subTest(chest=chest['id'], label=label):
                    item = rows[chest['id']]
                    self.assertEqual(item['interior_map_label'], label)
                    self.assertEqual(item['secteur'], label)
                    self.assertEqual(item['tracking_id'], 'coffres_donjons:' + chest['id'])
                    self.assertEqual(item['flag'], chest['flag'])
                    self.assertEqual(item['content_origin'], 'champions_ballad')
                    self.assertTrue(item['dlc'])
                    source = maps['dungeon_chests'][str(chest['hash'])]
                    self.assertEqual(source['interior_map'], 'FinalTrial')
                    self.assertEqual(tuple(item['interior_position'][key] for key in 'xyz'),
                                     tuple(source['interior_position'][key] for key in 'xyz'))

    def test_chest_sector_wording_preserves_existing_english_summaries(self):
        french = {item['tracking_id']: item for item in self.french['elements']}
        english = {item['tracking_id']: item for item in self.english['elements']}
        cases = {
            'coffres_donjons:MainFieldDungeon-1443111722': ("dans le secteur ", "Épreuve finale de l'Ode aux Prodiges"),
            'coffres_monde:MainField-1007253771': ("dans le secteur ", "E-4 près de l'embarcadère"),
            'coffres_donjons:MainFieldDungeon-456917981': ("de ", "Vah'Ruta"),
        }
        for key, (prefix, sector) in cases.items():
            with self.subTest(key=key):
                summary = french[key]['guide']['summary']
                self.assertTrue(summary.startswith('Coffre persistant ' + prefix + sector))
                # The wording that earlier reports stored must keep its translation.
                legacy = summary.replace('Coffre persistant dans le secteur ', 'Coffre persistant de ', 1)
                previous = summary.replace("près de l'embarcadère", 'près des quais')
                legacy = legacy.replace("près de l'embarcadère", 'près de Quais')
                if previous != summary:
                    self.assertEqual(english[key]['guide']['summary'], translate_text(previous))
                self.assertEqual(english[key]['guide']['summary'], translate_text(legacy))

    def test_tingle_tights_use_the_breath_of_the_wild_name(self):
        tights_id = 'Armor_174_Lower'
        chest_id = 'MainField-2377598779'
        french = {item['id']: item['name'] for item in self.french['elements']
                  if item.get('id') in (tights_id, chest_id)}
        english = {item['id']: item['name'] for item in self.english['elements']
                   if item.get('id') in (tights_id, chest_id)}
        self.assertEqual(french[tights_id], 'Chausses de Tingle')
        self.assertEqual(french[chest_id], 'Coffre - Chausses de Tingle')
        chest = next(item for item in self.french['elements'] if item.get('id') == chest_id)
        self.assertEqual(chest['filter_type'], 'coffre_vetement')
        self.assertEqual(english[tights_id], "Tingle's Tights")
        self.assertEqual(english[chest_id], "Treasure Chest - Tingle's Tights")
        guide = next(item['guide'] for item in self.english['elements'] if item.get('id') == chest_id)
        self.assertEqual(guide['title'], "Supporting guide - Treasure Chest - Tingle's Tights")
        self.assertEqual(translate_text('Cagoule de Tingle ; Combinaison de Tingle ; Chausses de Tingle'),
                         "Tingle's Hood ; Tingle's Shirt ; Tingle's Tights")

    def test_nintendo_expansion_terms_accept_both_apostrophe_forms(self):
        # Publisher references, independently of the application dictionary:
        # https://www.nintendo.com/fr-fr/Jeux/Jeux-Nintendo-Switch/The-Legend-of-Zelda-Breath-of-the-Wild-1173609.html
        # https://www.nintendo.com/us/store/products/the-legend-of-zelda-breath-of-the-wild-expansion-pass-70070000000041-switch/
        terms = {
            "Épreuves de l'épée": 'Trial of the Sword',
            "Épreuves de l’épée": 'Trial of the Sword',
            "L'Ode aux Prodiges": "The Champions' Ballad",
            "L’Ode aux Prodiges": "The Champions' Ballad",
            'Tétralame Mort-Subite': 'One-Hit Obliterator',
            'Tétralame mort-subite': 'One-Hit Obliterator',
            'Amulette de téléportation': 'Travel Medallion',
            'Destrier de légende 0.1': 'Master Cycle Zero',
            'Masque de Korogu': 'Korok Mask',
            'Asarim': 'Kass',
            'Plateau du Prélude': 'Great Plateau',
            'Mode expert': 'Master Mode',
        }
        for french, expected in terms.items():
            with self.subTest(term=french):
                self.assertEqual(translate_text(french), expected)
        self.assertEqual(translate_text('Ode aux Prodiges activée'),
                         "The Champions' Ballad quest started")

    @classmethod
    def setUpClass(cls):
        cls.french = analyze({})
        cls.english = english_presentation(cls.french)

    def test_official_names_and_all_shrine_trials_by_identifier(self):
        reference = json.loads((ROOT/'tests/fixtures/official_english_names.json').read_text())
        lookup = {group: {item['id']: item for item in self.english['categories'][category]['elements']}
                  for group, category in CATEGORIES.items()}
        for row in reference['names']:
            with self.subTest(group=row['group'], id=row['id']):
                self.assertEqual(lookup[row['group']][row['id']]['name'], row['expected'])
        for row in reference['trials']:
            with self.subTest(trial=row['id']):
                self.assertEqual(lookup['shrines'][row['id']]['trial'], row['expected'])
        ri_dahi = next(item for item in self.french['categories']['sanctuaires']['elements']
                       if item['id'] == 'Dungeon047')
        self.assertEqual(ri_dahi['trial'], 'Question de timing')

    def test_all_progression_states_have_translated_prose(self):
        catalog = load_catalog()
        started = {rule['flag']: rule.get('value', True)
                   for group in ('main_quests', 'side_quests', 'shrine_quests')
                   for item in catalog[group] for rule in item.get('started_rule', [])}
        flags, inventory = analyzer_fixture.AnalyzerTests._complete_profile_fixture(
            {'base', 'master_trials', 'champions_ballad', 'amiibo'})
        partial = [{'id': item['variants'][1], 'quantite': 1}
                   for item in catalog['armor_owned'] if len(item.get('variants', [])) > 1]
        cases = [('empty', self.french), ('started', analyze(started)),
                 ('complete', analyze(flags, inventory)),
                 ('expert', analyze({}, save_context={'mode': 'expert', 'is_expert': True})),
                 ('partial-armor', analyze({}, partial))]
        for name, report in cases:
            with self.subTest(scenario=name):
                translated = english_presentation(report)
                self.assertEqual(prose_failures(translated), [])
        for level in range(1, 5):
            source = f'Amélioration {level} étoile{"s" if level > 1 else ""} - Présente la pièce et les matériaux requis à une Grande Fée débloquée.'
            self.assertEqual(translate_text(source), f'{level}-star upgrade - Bring the armor piece and required materials to an unlocked Great Fairy.')

    def test_dsu_diagnostics_and_platform_relaunch_hints(self):
        healthy = {'calibration_valid': True, 'health': 'ok', 'received_hz': 200,
                   'sent_hz': 200, 'sample_age_ms': 5, 'measurement_age_seconds': 1}
        cases = [('off', None), ('starting', None), ('ready', {'calibration_valid': False}),
                 ('waiting_controller', {'calibration_valid': True}),
                 ('ready', healthy), ('ready', {**healthy, 'received_hz': 150}),
                 ('ready', {**healthy, 'received_hz': 0})]
        expected = ['inactive', 'collecting', 'recalibration', 'collecting', 'excellent', 'correct', 'unstable']
        for (state, telemetry), diagnostic_status in zip(cases, expected):
            diagnostic = DsuManager._diagnostic(state, state != 'off', telemetry)
            translated = english_presentation(diagnostic)
            self.assertEqual(translated['status'], diagnostic_status)
            self.assertEqual(prose_failures(translated), [])
        with tempfile.TemporaryDirectory() as tmp:
            for system in ['Darwin', 'Windows', 'Linux', 'Other']:
                original = platform_metadata(system, home=Path(tmp), environ={})
                frozen = copy.deepcopy(original)
                translated = english_presentation(original)
                self.assertTrue(translated['relaunch_hint'].startswith('You can close this tab.'))
                self.assertEqual(prose_failures(translated), [])
                self.assertEqual(original, frozen)
                manager = DsuManager(system=system, executable=Path(tmp)/'missing-engine',
                                     launcher=Path(tmp)/'missing-launcher',
                                     sdl_library=Path(tmp)/'missing-SDL', support_dir=Path(tmp), probe=lambda: None)
                self.assertEqual(prose_failures(english_presentation(manager.status())), [])

    def test_dynamic_controller_names_and_errors_are_not_rewritten(self):
        name = 'Manette Cocorico — Arbre Mojo'
        message = f'« {name} » n’expose pas un gyroscope et un accéléromètre compatibles.'
        self.assertEqual(translate_text(message), f'“{name}” does not expose a compatible gyroscope and accelerometer.')
        error = '/tmp/Cocorico/Épée de feu: access denied'
        self.assertEqual(translate_text('Démarrage impossible : ' + error), 'Unable to start: ' + error)

    def test_quest_instructions_and_hidden_trial_room_summaries(self):
        quest = QUEST_WALKTHROUGHS['HatenoMini_WeaponMania']
        english = english_presentation(quest)
        self.assertIn('Nebb', english['steps'][0])
        ordered = ["Traveler's Sword", 'Fire Rod', 'Moblin Club', 'Duplex Bow', 'Windcleaver',
                   'Ancient Battle Axe+', 'Frostspear', 'Ancient Short Sword']
        positions = [english['steps'][1].index(name) for name in ordered]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('Ancient Short Sword', english['steps'][2])
        darners = english_presentation(QUEST_WALKTHROUGHS['MinakkareMini_Dragonfly'])
        for term in ('Electric Darner', 'Cold Darner', 'Warm Darner'):
            self.assertIn(term, darners['steps'][1])
        self.assertIn('Gleema', darners['steps'][2])
        self.assertEqual(translate_text('Journal EX de Lambda 2'), "Misko's EX Journal 2")
        self.assertEqual(translate_text('Pomme au miel enduro'), 'Honeyed Apple')
        for volume, stable in enumerate(('Woodland Stable', 'South Akkala Stable',
                                         'Highland Stable', 'Riverside Stable'), 1):
            instruction = QUEST_WALKTHROUGHS[f'TreasureHunt0{volume}']['steps'][0]
            self.assertEqual(translate_text(instruction),
                             f'Read Super Rumor Mill EX: Volume {volume} at {stable}.')
        self.assertNotIn('gueule de bois', str(QUEST_WALKTHROUGHS['ShieldofKolog']))
        self.assertEqual(prose_failures(english_presentation(QUEST_WALKTHROUGHS)), [])
        summaries = []
        def visit(v, field=''):
            if isinstance(v, dict):
                for k, child in v.items(): visit(child, k)
            elif isinstance(v, list):
                for child in v: visit(child, field)
            elif field == 'detailed_steps' and isinstance(v, str) and v.startswith('Room '):
                summaries.append(v)
        visit(self.english)
        self.assertGreaterEqual(len(set(summaries)), 54)
        self.assertEqual(prose_failures(summaries), [])

    def test_official_accented_english_is_allowed_but_french_is_rejected(self):
        self.assertFalse(has_french_prose('Bring Salmon Meunière and Sautéed Nuts.'))
        self.assertTrue(has_french_prose('Bring Salmon Meunière puis retourne au village Piaf.'))


if __name__ == '__main__':
    unittest.main()
