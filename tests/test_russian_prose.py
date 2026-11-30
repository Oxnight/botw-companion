from pathlib import Path
import re
import unittest

from fluent.runtime import FluentBundle, FluentResource

from botw_companion.analyzer import analyze
from botw_companion.i18n.presentation import Presenter, present
from tools.i18n import read

ROOT = Path(__file__).resolve().parents[1]


class RussianProseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = ROOT / 'botw_companion/locales/ru'
        cls.prose = read(folder / 'prose.json')['strings']
        cls.source = read(folder.parent / 'fr/prose.json')['strings']
        cls.english = read(folder.parent / 'en/prose.json')['strings']
        cls.review = read(ROOT / 'docs/RUSSIAN_PROSE_REVIEW.json')
        cls.bundle = FluentBundle(['ru-RU'], use_isolating=False)
        cls.bundle.add_resource(FluentResource((folder / 'messages.ftl').read_text(encoding='utf-8')))
        shared = ROOT / 'botw_companion/i18n'

        def render(identity, _locale, **values):
            result, errors = cls.bundle.format_pattern(cls.bundle.get_message(identity).value, values)
            if errors:
                raise AssertionError((identity, errors))
            return result

        cls.presenter = Presenter('ru', reference={
            'strings': cls.prose, 'glossary': {},
            'patterns': read(shared / 'legacy-patterns.json'),
            'exact_messages': read(shared / 'message-bindings.json'),
            **read(folder / 'game.json'),
        }, format_message=render)
        report = analyze({})
        cls.items = {item['tracking_id']: item for section in ('elements', 'map_layers')
                     for item in report[section]}

    def rendered_item(self, identity, locale):
        item = self.items[identity]
        rendered = self.presenter.present(item) if locale == 'ru' else present(item, locale)
        self.assertEqual(rendered['tracking_id'], identity)
        return rendered

    def test_review_covers_each_canonical_key_and_matches_supplied_values(self):
        records = self.review['mappings']
        indexed = {record['key']: record for record in records}
        self.assertEqual(len(indexed), len(records))
        self.assertEqual(indexed.keys(), self.source.keys())
        self.assertEqual(self.prose.keys(), self.source.keys())
        self.assertEqual(self.review['translated'], len(self.prose))
        self.assertEqual(self.review['required'], len(self.source))
        self.assertEqual(self.review['pending'], 0)
        for key, record in indexed.items():
            with self.subTest(key=key):
                self.assertEqual(record['russian'], self.prose[key])
                self.assertEqual(record['english'], self.english[key])
                self.assertTrue(record['references'])

    def test_template_values_survive_except_documented_french_suffixes(self):
        for record in self.review['mappings']:
            source = set(re.findall(r'ZXQ(\d+)QXZ', record['key']))
            if not source:
                continue
            translated = set(re.findall(r'ZXQ(\d+)QXZ', record['russian']))
            omitted = {str(index) for index in record.get('omitted_french_suffix_slots', [])}
            with self.subTest(key=record['key']):
                self.assertLessEqual(translated, source)
                self.assertEqual(source - translated, omitted)
                if omitted:
                    self.assertIn('French plural/gender suffix slots', record['note'])

    def test_place_names_and_contextual_labels_form_complete_phrases(self):
        for key, expected in [
            ('Bazar Assek', 'Рынок «Кара-Кара»'),
            ('bazar Assek', 'Рынок «Кара-Кара»'),
            ('Maritta Vieille place des commerces', 'Рынок «Тихий»'),
            ('Vérification toutes les', 'Проверять каждые'),
            ('Vérifier toutes les', 'Проверять каждые'),
            ('Armure zora obtenue', 'Доспехи зора получены'),
            ('Prérequis publié : Armure zora obtenue', 'Указанное предварительное условие: Доспехи зора получены'),
            ('L’accès dépend de la quête «', 'Доступ зависит от задания «'),
        ]:
            with self.subTest(key=key):
                self.assertEqual(self.presenter.translate_text(key), expected)

    def test_misko_uses_the_russian_quest_log_title(self):
        item = self.rendered_item('quetes_secondaires:miskothegreatbandit', 'ru')
        self.assertEqual(item['name'], '«Клад великого Лямбды»')  # quoted as in the game's log
        self.assertEqual(self.presenter.translate_text('Le trésor de Lambda'), item['name'])

    def test_final_trial_uses_the_champions_ballad_for_present_and_legacy_labels(self):
        item = self.rendered_item('coffres_donjons:MainFieldDungeon-1443111722', 'ru')
        expected = 'Финальное испытание Баллады о Воинах'
        self.assertEqual(item['interior_map_label'], expected)
        self.assertEqual(item['secteur'], expected)
        self.assertEqual(self.presenter.translate_text("Épreuve finale de l'Épée"), expected)
        self.assertEqual(item['content_origin'], 'champions_ballad')

    def test_revised_chest_summary_keeps_the_reviewed_russian_phrase(self):
        identity = 'coffres_monde:MainField-1007253771'
        summary = self.rendered_item(identity, 'ru')['guide']['summary']
        source = 'Coffre persistant de E-4 près de Quais. Contenu : Rubis doré.'
        self.assertEqual(summary, self.prose[source])

    def test_russian_horse_gear_and_dark_trousers_match_the_gameplay_labels(self):
        for identity, french_name, expected in (
            ('harnachements:filet-monstre', 'Filet monstrueux', 'Монстроузда'),
            ('harnachements:selle-monstre', 'Selle monstrueuse', 'Монстроседло'),
            ('harnachements:selle-extravagante', 'Selle extravagante', 'Роскошное седло'),
            ('equipements_particuliers:Armor_160_Lower', 'Pantalon noir', 'Штаны тьмы'),
        ):
            with self.subTest(identity=identity):
                item = self.rendered_item(identity, 'ru')
                self.assertEqual(item['name'], expected)
                self.assertIn(expected, item['guide']['title'])
                if identity.startswith('harnachements:'):
                    instruction = (f"Obtiens {french_name} par sa méthode d'acquisition, "
                                   "puis vérifie sa présence dans la liste des harnachements du relais.")
                    self.assertIn(expected, self.presenter.translate_text(instruction))

    def test_russian_quest_guides_inflect_names_in_context(self):
        cases = (
            ('quetes_secondaires:divingisbeauty', 'Грув', 'поговорите с Грувом'),
            ('quetes_secondaires:thesheeprustlers', 'Койин', 'Поговорите с Койин'),
            ('quetes_secondaires:goodsizedhorse', 'Зайл', 'рядом с Зайлом'),
        )
        for identity, npc, wording in cases:
            with self.subTest(identity=identity):
                guide = self.rendered_item(identity, 'ru')['guide']
                self.assertEqual(guide['quest_giver'], npc)
                self.assertTrue(any(wording in step for step in guide['detailed_steps']))

        sale = self.presenter.translate_text('Descends de cheval près de Zucchi et conclus la vente pour 300 rubis.')
        self.assertIn('рядом с Зайлом', sale)
        self.assertIn('300', sale)

    def test_corrected_walkthroughs_render_in_all_three_languages(self):
        cases = {
            'quetes_secondaires:rushroomrush': (2, (
                ('55 champis tempo', 'coffre derrière le relais'),
                ('55 Rushrooms', 'chest behind the stable'),
                ('55 прытковиков', 'сундук за конюшней'))),
            'quetes_secondaires:slatedforupgrades': (1, (
                ('vis antiques pour le détecteur', 'arbres antiques pour les bombes', 'cœurs antiques pour Cinetis'),
                ('Screws for Sheikah Sensor', 'Shafts for Remote Bomb', 'Cores for Stasis'),
                ('винта для локатора', 'вала для телебомбы', 'ядра для стазиса'))),
            'quetes_sanctuaires:thespringofwisdom': (2, (('son écaille',), ('Naydra’s Scale',), ('чешуйку',))),
            'quetes_secondaires:agiftfromthemonks': (1, (("Rona'Kahta",), ('Rona Kachta Shrine',), ('Рона-Кахта',))),
            'quetes_sanctuaires:alandscapeofastable': (2, (("Ta'Mur",), ('Tah Muhl Shrine',), ('Та-Мул',))),
            'quetes_secondaires:sunkentreasure': (1, (('en radeau', 'Polaris'), ('on a raft', 'Magnesis'), ('на плоту', 'Магнезисом'))),
            'quetes_secondaires:riddlesofhyrule': (1, (('champi piment',), ('Sunshroom',), ('жаромор',))),
        }
        for identity, (index, cases_by_locale) in cases.items():
            for locale, expected in zip(('fr', 'en', 'ru'), cases_by_locale):
                with self.subTest(identity=identity, locale=locale):
                    guide = self.rendered_item(identity, locale)['guide']
                    for text in expected:
                        self.assertIn(text, guide['detailed_steps'][index])
                        self.assertTrue(any(text in step['instruction'] for step in guide['steps']))

    def test_report_labels_are_translated_without_changing_coordinates_or_ids(self):
        for locale, bow, space, step, sector, enemy in [
            ('en', 'Bow', '3D position: ', 'Solution 1/3', 'Explore sector A-1.', '4 Stalkoblins'),
            ('ru', 'Лук', 'Координаты: ', 'Решение 1/3', 'Исследуйте сектор A-1.', '4 сталкоблина'),
        ]:
            with self.subTest(locale=locale):
                shrine = self.rendered_item('sanctuaires:Dungeon001', locale)
                self.assertIn(bow, shrine['guide']['prerequisites'])
                identity = 'korogus:MainField_Npc_HiddenKorokGround_3077381654'
                korok = self.rendered_item(identity, locale)
                raw_coordinates = next(line for line in self.items[identity]['guide']['preparation']
                                       if line.startswith('Position tridimensionnelle : '))
                self.assertIn(space + raw_coordinates.split(' : ', 1)[1], korok['guide']['preparation'])
                quest = self.rendered_item('quetes_secondaires:rushroomrush', locale)
                self.assertIn(step, [item['title'] for item in quest['guide']['steps']])
                chest = self.rendered_item('coffres_monde:AocField-452454445', locale)
                self.assertIn(sector, [item['instruction'] for item in chest['guide']['steps']])
                trials = self.rendered_item('epreuves_epee:epreuves-expert', locale)
                self.assertEqual(trials['guide']['trial_rooms'][0]['enemies'], enemy)

    def test_english_korok_guide_names_the_reward_in_each_field(self):
        identity = 'korogus:MainField_Npc_HiddenKorokGround_3077381654'
        guide = self.rendered_item(identity, 'en')['guide']
        self.assertEqual(guide['steps'][-1]['title'], 'Collect the Korok Seed')
        self.assertEqual(guide['steps'][-1]['instruction'],
                         'Talk to the Korok that appeared and collect the Korok Seed.')
        self.assertEqual(guide['completion']['condition'],
                         'You must receive the Korok Seed, and the save must record this Korok as found.')

    def test_standalone_guide_labels_preserve_technical_and_personal_values(self):
        rendered = self.presenter.present({
            'prerequisites': ['Cryonis'], 'dangers': ['Charge', 'Rotation', 'Laser', 'Projectiles'],
            'geo_points': [{'label': 'Point 2'}], 'flag': 'Cryonis', 'note_personnelle': 'Pirou',
        })
        self.assertEqual(rendered['prerequisites'], ['Крионис'])
        self.assertEqual(rendered['dangers'], ['Рывок', 'Атака с разворота', 'Лазер', 'Снаряды'])
        self.assertEqual(rendered['geo_points'], [{'label': 'Точка 2'}])
        self.assertEqual(rendered['flag'], 'Cryonis')
        self.assertEqual(rendered['note_personnelle'], 'Pirou')
        quest = self.rendered_item('quetes_secondaires:rushroomrush', 'ru')
        self.assertEqual(quest['guide']['quest_giver'], 'Пиру')

    def test_heros_cache_giver_location_and_directions_agree(self):
        for locale, giver, location, direction, rune in [
            ('fr', 'Asarim', 'Baie du Nord', 'au sud-est', 'Polaris'),
            ('en', 'Kass', 'Kitano Bay', 'southeast', 'Magnesis'),
            ('ru', 'Касс', 'Китанская бухта', 'юго-восток', 'Магнезисом'),
        ]:
            with self.subTest(locale=locale):
                quest = self.rendered_item('quetes_secondaires:theheroscache', locale)
                self.assertEqual(quest['quest_facts']['location'], location)
                guide = quest['guide']
                self.assertTrue(any(giver in line and location in line for line in guide['preparation']))
                self.assertIn(direction, guide['detailed_steps'][1])
                self.assertIn(rune, guide['detailed_steps'][2])

    def test_gerudo_region_name_is_not_substituted_into_quest_instructions(self):
        quest = next(item for item in self.items.values()
                     if item.get('quest_internal_id') == 'Gerudo_Ch_Poison')
        for locale, expected in [('fr', 'dans la cité Gerudo'), ('en', 'in Gerudo Town'),
                                 ('ru', 'в городе герудо')]:
            with self.subTest(locale=locale):
                step = self.rendered_item(quest['tracking_id'], locale)['guide']['detailed_steps'][0]
                self.assertIn(expected, step)
                self.assertNotIn('Contrées Gerudos', step)

    def test_upgrade_diagnostics_accept_display_values_without_case_agreement(self):
        for identity in ('legacy-diagnostic-3', 'legacy-diagnostic-4'):
            for value in ('1', '2', '4', '1\u00a0000'):
                with self.subTest(message=identity, value=value):
                    result, errors = self.bundle.format_pattern(
                        self.bundle.get_message(identity).value, {'value0': value})
                    self.assertEqual(errors, [])
                    self.assertTrue(result.startswith(f'Улучшение брони. Уровень (звёзд): {value}. '))

    def test_editorial_records_describe_the_committed_resources(self):
        editorial = read(ROOT / 'docs/RUSSIAN_EDITORIAL_REVIEW.json')
        source = (ROOT / 'botw_companion/locales/ru/messages.ftl').read_text(encoding='utf-8')
        prose = {}
        messages = {}
        for section in (editorial, editorial['maintainer_review_2026_11_09'],
                        editorial['context_review_2026_11_19'],
                        editorial['game_text_review_2026_11_26']):
            for entry in section['prose_changes']:
                key = entry['key']
                if key in prose:
                    self.assertEqual(entry['before'], prose[key])
                prose[key] = entry['after']
            for entry in section['ftl_changes']:
                key = entry['after'].partition(' = ')[0]
                if key in messages:
                    self.assertEqual(entry['before'], messages[key])
                messages[key] = entry['after']
        for key, expected in prose.items():
            with self.subTest(key=key):
                self.assertEqual(self.prose[key], expected)
        for key, expected in messages.items():
            with self.subTest(message=key):
                self.assertIn(expected, source)
