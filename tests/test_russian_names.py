from pathlib import Path
import unittest

from botw_companion.i18n.presentation import Presenter
from tools.i18n import read

ROOT = Path(__file__).resolve().parents[1]


class RussianNameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = read(ROOT / 'botw_companion/locales/ru/game.json')
        cls.source = read(ROOT / 'botw_companion/locales/fr/game.json')
        cls.english = read(ROOT / 'botw_companion/locales/en/game.json')

    def test_names_and_trials_cover_all_canonical_identities(self):
        self.assertEqual(self.game.keys(), self.source.keys())
        for section, entries in self.source.items():
            with self.subTest(section=section):
                actual = self.game[section]
                self.assertEqual(actual.keys(), entries.keys())
                self.assertTrue(all(isinstance(value, str) and value.strip()
                                    for value in actual.values()))

    def test_name_presentation_preserves_technical_and_personal_values(self):
        # The same glossary the build ships with the locale.
        prose = read(ROOT / 'botw_companion/locales/ru/prose.json')['strings']
        glossary = read(ROOT / 'botw_companion/i18n/legacy-glossary.json')
        reference = {
            **self.game,
            'strings': {},
            'glossary': {key: prose[key] for key in glossary},
            'patterns': [],
        }
        presenter = Presenter('ru', reference=reference)
        for key, expected in self.game['names_by_id'].items():
            category, identity = key.split(':', 1)
            original = {
                'category': category, 'id': identity,
                'name': self.english['names_by_id'][key],
                'flag': 'Clear_Dungeon000', 'hash': 123,
                'acteur': 'Enemy_Lynel_Gold', 'x': 1.25, 'z': -2.5,
                'note_personnelle': 'Apple, Dungeon135 and my own note',
                'source_url': 'https://example.invalid/Apple',
            }
            with self.subTest(identity=key):
                result = presenter.present(original)
                self.assertEqual(result, {**original, 'name': expected})
        for identity, expected in self.game['trials_by_id'].items():
            original = {'category': 'shrines', 'id': identity,
                        'trial': self.english['trials_by_id'][identity]}
            with self.subTest(trial=identity):
                self.assertEqual(presenter.present(original), {**original, 'trial': expected})
