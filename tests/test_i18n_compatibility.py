import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from botw_companion.i18n import locale_resource
from botw_companion.i18n.presentation import translate_text, TECHNICAL_VALUE
from botw_companion.resources import load_catalog


class Snapshot(HTMLParser):
    def __init__(self):
        super().__init__()
        self.events = []
        self.ignore_script = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and values.get('name') == 'botw-localization-error':
            return
        if tag == 'script' and values.get('src', '').split('?')[0] in ('/locale.js', '/i18n.js'):
            self.ignore_script = True
            return
        self.events.append(['start', tag, attrs])

    def handle_endtag(self, tag):
        if tag == 'script' and self.ignore_script:
            self.ignore_script = False
            return
        self.events.append(['end', tag])

    def handle_data(self, value):
        if value.strip() and not self.ignore_script:
            self.events.append(['text', value.strip()])

    def digest(self):
        return hashlib.sha256(json.dumps(self.events, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()


class HtmlCompatibilityTests(unittest.TestCase):
    def test_french_term_inputs_match_canonical_names_by_stable_identity(self):
        package = Path(__file__).resolve().parents[1] / 'botw_companion'
        french = json.loads((package / 'locales/fr/game.json').read_text(encoding='utf-8'))
        catalog = load_catalog()
        names = {group + ':' + str(item['id']): item['name']
                 for group, items in catalog.items() if isinstance(items, list)
                 for item in items if isinstance(item, dict) and item.get('id') and item.get('name')}
        trials = {str(item['id']): item['trial'] for item in catalog['shrines']}
        self.assertEqual(french['names_by_id'], {key: names[key] for key in french['names_by_id']})
        self.assertEqual(french['trials_by_id'], {key: trials[key] for key in french['trials_by_id']})

    def test_generated_backend_cache_matches_captured_prose_and_preserves_protocol_values(self):
        fixtures = Path(__file__).with_name('fixtures')
        reference = json.loads((fixtures / 'corpus_compatibility.json').read_text(encoding='utf-8'))
        package = Path(__file__).resolve().parents[1] / 'botw_companion'
        prose = json.loads((package / 'locales/en/prose.json').read_text(encoding='utf-8'))['strings']
        source = json.loads((package / 'i18n/cache-source.json').read_text(encoding='utf-8'))
        added = set(reference.get('added_inputs', ()))
        self.assertLessEqual(added, prose.keys())
        self.assertTrue(added.isdisjoint(source))
        for key in added:
            self.assertNotEqual(translate_text(key, 'en'), key)
        added_sources = reference.get('added_message_sources', {})
        self.assertLessEqual(added_sources.keys(), set(source))
        self.assertTrue(added_sources.keys().isdisjoint(prose))
        for key, expected in added_sources.items():
            self.assertEqual(translate_text(key, 'en'), expected, key)
        keys = (set(prose) | set(source)) - added - added_sources.keys()
        presentation = {key: translate_text(key, 'en') for key in keys if not TECHNICAL_VALUE.fullmatch(key)}
        self.assertEqual(len(keys), reference['total_inputs'])
        self.assertEqual(len(presentation), reference['presentation_inputs'])
        # Assert each reviewed correction, then compare all other outputs with
        # the captured corpus. A catalog edit cannot silently reset the baseline.
        for source, correction in reference.get('reviewed_corrections', {}).items():
            self.assertEqual(presentation[source], correction['after'], source)
            presentation[source] = correction['before']
        for correction in reference.get('reviewed_repeated_phrases', []):
            before, after = correction['before'], correction['after']
            affected = [key for key, text in presentation.items()
                        if correction['source_contains'] in key and after in text]
            self.assertEqual(len(affected), correction['count'], after)
            for key in affected:
                self.assertEqual(presentation[key].count(after), 1, key)
                presentation[key] = presentation[key].replace(after, before)
        previous_octoroks = {number: name for name, numbers in reference['reviewed_sky_octoroks'].items()
                             for number in numbers}
        for index in range(1, 601):
            number = f'{index:03}'
            source = f'Octo aérien {number}'
            self.assertEqual(presentation[source], f'Sky Octorok {number}')
            presentation[source] = f'{previous_octoroks.get(number, "Air Octo")} {number}'
        french_coordinates = 'Position tridimensionnelle : '
        positions = [key for key in presentation if key.startswith(french_coordinates)]
        self.assertEqual(len(positions), reference['reviewed_3d_positions'])
        for key in positions:
            self.assertEqual(presentation[key], '3D position: ' + key.removeprefix(french_coordinates))
            presentation[key] = key
        digest = hashlib.sha256(json.dumps(presentation, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
        self.assertEqual(digest, reference['presentation_sha256'])
        for key in keys:
            if TECHNICAL_VALUE.fullmatch(key):
                self.assertEqual(translate_text(key, 'en'), key)

    def test_both_published_documents_preserve_all_original_dom_attributes_and_text(self):
        reference = json.loads(Path(__file__).with_name('fixtures').joinpath('html_compatibility.json').read_text(encoding='utf-8'))
        for locale, expected in reference['locales'].items():
            with self.subTest(locale=locale):
                parser = Snapshot()
                document = locale_resource('index.html', locale).read_text(encoding='utf-8')
                parser.feed(document)
                application_entry = ['start', 'script', [('id', 'applicationEntry'),
                                     ('type', 'text/plain'), ('data-src', '/app.js?lang=' + locale)]]
                self.assertEqual(parser.events.count(application_entry), 1)
                parser.events[parser.events.index(application_entry)] = [
                    'start', 'script', [('src', '/app.js?lang=' + locale)]]
                placeholders = {
                    'en': {
                        'search': ('Search objectives', 'Search for a shrine, a quest, a region...'),
                        'manualReviewSearch': ('Objective, note, or region', 'Search for a goal, a note, a region...'),
                    },
                    'fr': {
                        'search': ('Rechercher un objectif', 'Rechercher un sanctuaire, une quête, une région…'),
                        'manualReviewSearch': ('Objectif, note ou région', 'Rechercher un objectif, une note, une région…'),
                    },
                }[locale]
                for identifier, (current, original) in placeholders.items():
                    attrs, = [event[2] for event in parser.events
                              if event[:2] == ['start', 'input'] and ('id', identifier) in event[2]]
                    self.assertIn(('placeholder', current), attrs)
                    attrs[attrs.index(('placeholder', current))] = ('placeholder', original)
                original, revised = {
                    'en': ('Elements that prevent 100%', 'Objectives left to reach 100%'),
                    'fr': ('Éléments empêchant le 100 %', 'Objectifs à terminer pour atteindre 100 %'),
                }[locale]
                current = ['text', revised]
                self.assertEqual(parser.events.count(current), 1)
                parser.events[parser.events.index(current)] = ['text', original]
                reviewed_labels = {
                    'en': [('RYUJINX SYNC', 'SAVE SYNCHRONIZATION'),
                           ('Displayable on Hyrule', 'On the Hyrule map')],
                    'fr': [('SYNCHRONISATION RYUJINX', 'SYNCHRONISATION DE LA SAUVEGARDE'),
                           ('Affichables sur Hyrule', 'Sur la carte d’Hyrule'),
                           # The French game's own name for the Expansion Pass.
                           ('Expansion Pass complet', "Pass d'extension complet"),
                           ('Bonus Expansion Pass', "Bonus du pass d'extension")],
                }[locale]
                for original, revised in reviewed_labels:
                    current = ['text', revised]
                    self.assertEqual(parser.events.count(current), 1)
                    parser.events[parser.events.index(current)] = ['text', original]
                if locale == 'en':
                    for original, revised in [
                        ('No lens manually checked.', 'No objectives have been checked manually.'),
                        ('Placements in Expert Mode', 'Placements in Master Mode'),
                        ('Move the map  =  wheel to zoom', 'Drag to pan • Scroll to zoom'),
                        ('TRACKING MANUEL LOCAL', 'LOCAL MANUAL TRACKING'),
                        ('Without contact information', 'Missing coordinates'),
                        ('Use the open form', 'Use the open objective'),
                        ('Add goals from results or a record.',
                         'Add objectives from the search results or an objective’s details.'),
                        ('Emptying the session', 'Clear session'),
                        ('Launching the essential journey', 'Start the guided tour'),
                        ('Find an explanation of each function or launch the guided route in the interface.',
                         'Learn how each feature works or take a guided tour of the interface.'),
                    ]:
                        current = ['text', revised]
                        self.assertEqual(parser.events.count(current), 1)
                        parser.events[parser.events.index(current)] = ['text', original]
                    zoom_out, = [attrs for kind, tag, attrs in
                                 (event for event in parser.events if event[0] == 'start')
                                 if tag == 'button' and ('id', 'zoomOut') in attrs]
                    self.assertIn(('title', 'Zoom out'), zoom_out)
                    zoom_out[zoom_out.index(('title', 'Zoom out'))] = ('title', 'Dezoomer')
                    map_reset, = [attrs for kind, tag, attrs in
                                  (event for event in parser.events if event[0] == 'start')
                                  if tag == 'button' and ('id', 'mapReset') in attrs]
                    self.assertIn(('aria-label', 'Show the full map'), map_reset)
                    map_reset[map_reset.index(('aria-label', 'Show the full map'))] = ('aria-label', 'Show All Map')
                if locale == 'en':
                    # Wording corrections from the full trilingual review; each
                    # one is pinned with its number of occurrences.
                    for original, revised, count in [
                        ('Loading the latest save...', 'Loading the latest save…', 1),
                        ('SLOT ANALYSIS', 'ANALYZED SLOT', 1),
                        ('Date Unknown', 'Unknown date', 1),
                        ('Source of the gyroscope', 'Gyroscope source', 1),
                        ('Detection of the controllers...', 'Detecting controllers…', 1),
                        ('QUALITY OF SIGNAL', 'SIGNAL QUALITY', 1),
                        ('Age of the sample', 'Sample age', 1),
                        ('Jitter', 'Receive jitter', 1),
                        ('Jitter sent', 'Send jitter', 1),
                        ('Packages sent', 'Packets sent', 1),
                        ('Valid/refused calibrations', 'Valid / rejected calibrations', 1),
                        ('Check all', 'Check every', 1),
                        ('Analysis of the last save.', 'Analyzing the latest save.', 1),
                        ('Measurement of the last save', 'Reading from the latest save', 1),
                        ('OFFICIAL PERCENTAGE OF THE MAP', 'OFFICIAL MAP COMPLETION PERCENTAGE', 1),
                        ('Cover', 'Coverage', 1),
                        ('CONTROL OF PERSONAL CASES', 'MANUAL CHECKBOXES', 1),
                        ('Automatically validated + manually', 'Completed automatically and manually', 1),
                        ('Updated Xenoblade', 'Xenoblade update', 1),
                        ('Mode of save', 'Save game mode', 1),
                        ('All modes (warned)', 'All modes (advanced)', 1),
                        ('Without natural location', 'No natural location', 1),
                        ('Privileged Teleports', 'Prefer teleportation', 1),
                        ('POINT OF START', 'STARTING POINT', 1),
                        ('Reset the Start', 'Reset the starting point', 1),
                        ('SAVE', 'SAVE:', 1),
                    ]:
                        current = ['text', revised]
                        self.assertEqual(parser.events.count(current), count, revised)
                        for _ in range(count):
                            parser.events[parser.events.index(current)] = ['text', original]
                    # The first "Analyzing…" was already worded this way.
                    analyzing = [index for index, event in enumerate(parser.events)
                                 if event == ['text', 'Analyzing…']]
                    self.assertEqual(len(analyzing), 3)
                    for index in analyzing[1:]:
                        parser.events[index] = ['text', 'Ongoing analysis']
                    for original, revised, count in [
                        ('Legend of the States', 'Status legend', 1),
                        ('Source of the gyroscope', 'Gyroscope source', 1),
                        ('Synchronization commands', 'Synchronization controls', 1),
                        ('Search for a goal', 'Search objectives', 1),
                    ]:
                        matches = [event[2] for event in parser.events if event[0] == 'start'
                                   and ('aria-label', revised) in event[2]]
                        self.assertEqual(len(matches), count, revised)
                        for attrs in matches:
                            attrs[attrs.index(('aria-label', revised))] = ('aria-label', original)
                # Russian was added to the selector after the baseline; it is the only
                # permitted difference, and exactly one such option must exist.
                option = [['start', 'option', [('value', 'ru')]], ['text', 'Русский (бета)'], ['end', 'option']]
                starts = [i for i in range(len(parser.events) - 2) if parser.events[i:i + 3] == option]
                self.assertEqual(len(starts), 1)
                del parser.events[starts[0]:starts[0] + 3]
                self.assertEqual(parser.digest(), expected['events_sha256'])
                self.assertLess(document.index('/locale.js?'), document.index('/i18n.js'))
                self.assertLess(document.index('/i18n.js'), document.index('/language.js'))
                self.assertLess(document.index('/language.js'), document.index('/browser_session.js'))
                self.assertLess(document.index('/browser_session.js'), document.index('id="applicationEntry"'))
