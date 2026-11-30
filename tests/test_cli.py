from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
from unittest.mock import patch

from botw_companion.cli import _build_payload, _save_context, build_parser, main
from botw_companion.launcher_support import remember_language
from botw_companion.save import SaveSlot


class CliProfileTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='botw-cli-test-'))
        self.enterContext(patch.dict(os.environ, {'BOTW_COMPANION_DATA_DIR': directory}))
        remember_language(Path(directory), 'en')

    def test_slots_six_and_seven_are_expert_slots(self):
        for slot in (6, 7):
            with self.subTest(slot=slot):
                context = _save_context(Path(f"/saves/{slot}"), {})
                self.assertEqual(context["mode"], "expert")
                self.assertIn(f"slot {slot}", context["detection"])

    def test_numbered_normal_slot_has_priority_over_last_play_flag(self):
        context = _save_context(Path("/saves/1"), {"IsLastPlayHardMode": True})
        self.assertEqual(context["mode"], "normal")
        self.assertEqual(context["detection"], "slot 1 réservé au mode normal")

    def test_master_mode_flag_is_fallback_for_an_isolated_folder(self):
        context = _save_context(Path("/saves/export"), {"IsLastPlayHardMode": True})
        self.assertEqual(context["mode"], "expert")
        self.assertIn("numéro de slot indisponible", context["detection"])

    def test_normal_slot_without_flag_stays_normal(self):
        context = _save_context(Path("/saves/1"), {})
        self.assertEqual(context["mode"], "normal")

    def test_caption_game_clear_is_merged_into_analysis(self):
        with (
            patch("botw_companion.cli.analyze", return_value={}) as analyze,
            patch("botw_companion.cli.blood_moon_status", return_value={}),
        ):
            _build_payload(
                SaveSlot(Path("/saves/1"), 0),
                {"GameClear": True},
                {"GameClear": False, "GanonQuest_Finished": False},
                [],
                "Ryujinx Windows",
            )
        self.assertIs(analyze.call_args.args[0]["GameClear"], True)
        self.assertIs(analyze.call_args.args[0]["GanonQuest_Finished"], False)

    def test_cli_help_follows_the_saved_language_and_keeps_command_tokens(self):
        with redirect_stdout(StringIO()) as stdout:
            with self.assertRaises(SystemExit) as raised:
                main(['reste', '--help'])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn('Ryujinx or Cemu save folder', stdout.getvalue())
        self.assertIn('--categorie', stdout.getvalue())

    def test_help_localizes_python_headings_and_keeps_option_names(self):
        text = build_parser('fr').format_help()
        self.assertIn('Utilisation\u00a0:', text)
        self.assertIn('\ncommandes:\n', text)
        self.assertIn('{analyse,reste,surveille,interface}', text)
        with redirect_stdout(StringIO()) as stdout:
            with self.assertRaises(SystemExit) as raised:
                build_parser('fr').parse_args(['reste', '--help'])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn('arguments positionnels:', stdout.getvalue())
        self.assertIn('--categorie CATÉGORIE', stdout.getvalue())

    def test_parse_errors_localize_python_messages_without_running_commands(self):
        cases = (
            ([], 'une commande est requise'),
            (['inconnue'], "commande inconnue 'inconnue'"),
            (['analyse', '--inconnue'], 'arguments non reconnus\u00a0: --inconnue'),
            (['reste'], 'arguments obligatoires manquants\u00a0: --categorie'),
            (['reste', '--categorie'], '--categorie\u00a0: une valeur est attendue'),
            (['analyse', '--profil', 'audit (choose from other)'],
             "'audit (choose from other)' (choix possibles\u00a0: automatique, base, dlc, amiibo, expert)"),
        )
        remember_language(Path(os.environ['BOTW_COMPANION_DATA_DIR']), 'fr')
        with patch('botw_companion.cli._payload') as payload:
            for args, expected in cases:
                with self.subTest(args=args), redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()) as stderr:
                    with self.assertRaises(SystemExit) as raised:
                        main(args)
                    self.assertEqual(raised.exception.code, 2)
                    self.assertEqual(stdout.getvalue(), '')
                    self.assertIn('Utilisation\u00a0:', stderr.getvalue())
                    self.assertIn(expected, stderr.getvalue())
            payload.assert_not_called()

    def test_parse_messages_follow_application_language_over_the_python_locale(self):
        system_templates = {
            'unrecognized arguments: %s': 'SYSTEM unknown %s',
            'argument %(argument_name)s: %(message)s': 'SYSTEM %(message)s [%(argument_name)s]',
            'expected one argument': 'SYSTEM expected value',
        }
        with patch('argparse._', side_effect=lambda template: system_templates.get(template, template)):
            for args, expected in (
                (['analyse', '--bad'], 'unrecognized arguments: --bad'),
                (['reste', '--categorie'], 'argument --categorie: expected one argument'),
            ):
                with self.subTest(args=args), redirect_stderr(StringIO()) as stderr:
                    with self.assertRaises(SystemExit) as raised:
                        build_parser('en').parse_args(args)
                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn(expected, stderr.getvalue())
                    self.assertNotIn('SYSTEM', stderr.getvalue())

    def test_recognized_arguments_keep_destination_names_and_legacy_options(self):
        parser = build_parser('fr')
        typed = parser.parse_args(['analyse', '/tmp/synthetic', '--formule-carte', 'dlc', '--profil', 'expert', '--json'])
        self.assertEqual(vars(typed), {'commande': 'analyse', 'sauvegarde': '/tmp/synthetic',
                                      'formule_carte': 'dlc', 'profil': 'expert', 'as_json': True})
        self.assertEqual(parser.parse_args(['reste', '--cat', 'sanctuaires']).categorie, 'sanctuaires')
        self.assertTrue(parser.parse_args(['interface', '--arreter-avec-ryujinx']).arreter_avec_emulateur)

    def test_watch_reports_a_persistent_failure_once_without_printing_another_summary(self):
        usable = {"report": {"safe": True}, "synchronisation": {"report_revision": 1, "candidate_status": None}}
        failed = {"report": usable["report"], "synchronisation": {
            "report_revision": 1, "candidate_status": "fichier_corrompu",
            "status_label": "Sauvegarde corrompue ou non analysable",
            "error": "Format de sauvegarde BOTW non reconnu",
        }}
        with (
            patch('botw_companion.cli.ReliableSaveSync') as sync,
            patch('botw_companion.cli._print_summary') as summary,
            patch('botw_companion.cli.time.sleep', side_effect=[None, None, KeyboardInterrupt]),
            redirect_stdout(StringIO()) as stdout,
            redirect_stderr(StringIO()) as stderr,
        ):
            sync.return_value.check.side_effect = [usable, failed, failed]
            self.assertEqual(main(['surveille', '/synthetic']), 130)
        self.assertEqual(summary.call_count, 1)
        self.assertNotIn('New save detected.', stdout.getvalue())
        self.assertEqual(stderr.getvalue().splitlines(), [
            'The save is corrupted or could not be analyzed — BOTW save format not recognized',
        ])

    def test_cli_listing_localizes_game_names_and_preserves_json_and_category_ids(self):
        item = {'id': 'Dungeon001', 'name': "Sanctuaire de Jino'Yoh", 'categorie': 'sanctuaires',
                'x': -10, 'z': 50.5, 'location_role': 'depart', 'geo_points': [{}, {}]}
        data = {'label': 'Sanctuaires', 'restants': [item]}
        with patch('botw_companion.cli._payload', return_value={'categories': {'sanctuaires': data}}):
            with redirect_stdout(StringIO()) as stdout:
                self.assertEqual(main(['reste', '--categorie', 'sanctuaires']), 0)
            self.assertIn('Remaining objectives in Shrines: 1', stdout.getvalue())
            self.assertIn('- Jee Noh Shrine - Start: X -10.0, Z 50.5 - Additional locations: 1', stdout.getvalue())
            with redirect_stdout(StringIO()) as stdout:
                self.assertEqual(main(['reste', '--categorie', 'sanctuaires', '--json']), 0)
            self.assertEqual(json.loads(stdout.getvalue()), data)
            with redirect_stderr(StringIO()) as stderr:
                self.assertEqual(main(['reste', '--categorie', 'invalid']), 2)
            self.assertIn('Unknown category. Available identifiers: sanctuaires', stderr.getvalue())
