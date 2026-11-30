from __future__ import annotations

import argparse
from functools import partial
import json
from pathlib import Path
import re
import sys
import time

from .analyzer import analyze
from .blood_moon import blood_moon_status
from .i18n import message
from .i18n.presentation import present, translate_text
from .launcher_support import saved_language
from .platforms import companion_data_dir
from .save import (
    SaveError,
    SaveSlot,
    identify_platform,
    identify_platform_data,
    load_save,
    parse_data,
    parse_inventory,
    parse_inventory_data,
)
from .server import serve
from .emulators import reliable_running_emulators
from .synchronization import ReliableSaveSync, SaveSnapshot


def _item_line(item: dict, language: str) -> str:
    text = partial(message, locale=language)
    name = item.get("name", item.get("id")) or text('cli-item')
    if item.get("categorie") in {"armures", "armures_max"}:
        state = item.get("etoiles", "☆☆☆☆") if item.get("possede") else text('cli-armor-not-owned')
        line = f"- {name} - {state}"
        upgrade = item.get("prochaine_amelioration")
        if upgrade:
            needs = ", ".join(
                f"{material['name']} {material['possede']}/{material['requis']}"
                for material in upgrade["materiaux"]
            )
            line += text('cli-armor-upgrade', level=upgrade['niveau_cible'], materials=needs)
        return line
    if "x" in item and "z" in item:
        roles = {"depart": 'cli-role-start', "objectif": 'cli-role-objective', "souvenir": 'cli-role-memory'}
        role = roles.get(item.get("location_role"))
        prefix = text(role) if role else ""
        nearby = text('cli-nearby', name=item.get('nearby_phrase') or item['nearby']) if item.get("nearby") else ""
        extra = len(item.get("geo_points", [])) - 1
        suffix = text('cli-additional-locations', count=extra) if extra > 0 else ""
        coordinates = text('cli-coordinates', x=item['x'], z=item['z'])
        return f"- {name} - {prefix}{coordinates}{nearby}{suffix}"
    return f"- {name}"


def _save_context(slot_path: Path, flags: dict[str, object]) -> dict:
    slot_number = int(slot_path.name) if slot_path.name.isdigit() else None
    flag_is_expert = bool(flags.get("IsLastPlayHardMode"))
    if slot_number in range(8):
        is_expert = slot_number in {6, 7}
        detection = (f"slot {slot_number} réservé au mode Expert" if is_expert else
                     f"slot {slot_number} réservé au mode normal")
    else:
        is_expert = flag_is_expert
        detection = ("flag IsLastPlayHardMode (numéro de slot indisponible)" if flag_is_expert else
                     "numéro de slot et indicateur Expert indisponibles")
    return {
        "mode": "expert" if is_expert else "normal",
        "is_expert": is_expert,
        "slot_number": slot_number,
        "detection": detection,
    }


def _build_payload(slot: SaveSlot, caption: dict[str, object], flags: dict[str, object],
                   inventory: list[dict[str, object]], platform_label: str) -> dict:
    # GameClear is stored in caption.sav to preserve the completion star
    # after Ganon, while ordinary progress comes from game_data.sav.
    analysis_flags = dict(flags)
    if type(caption.get("GameClear")) is bool:
        analysis_flags["GameClear"] = caption["GameClear"]
    context = _save_context(slot.path, analysis_flags)
    report = analyze(analysis_flags, inventory, context)
    report["lune_de_sang"] = blood_moon_status(flags)
    report["sauvegarde"] = {
        "slot": slot.path.name,
        "chemin": str(slot.path),
        "date": slot.date.isoformat(sep=" ", timespec="seconds"),
        "timestamp": slot.timestamp,
        "plateforme": platform_label,
        "emulateur": "Cemu" if "Cemu" in platform_label else "Ryujinx" if "Ryujinx" in platform_label else "Émulateur inconnu",
        "rubis": caption.get("CurrentRupee"),
        "temps_jeu_secondes": caption.get("PlayReport_PlayTime"),
        "mode": context["mode"],
        "detection_mode": context["detection"],
    }
    return report


def _payload(path: str | None) -> dict:
    slot, caption, flags = load_save(path)
    game_data_path = slot.path / "game_data.sav"
    return _build_payload(
        slot,
        caption,
        flags,
        parse_inventory(game_data_path),
        identify_platform(game_data_path),
    )


def _payload_snapshot(snapshot: SaveSnapshot) -> dict:
    caption = parse_data(snapshot.caption_data, snapshot.slot_path / "caption.sav")
    flags = parse_data(snapshot.game_data, snapshot.slot_path / "game_data.sav")
    slot = SaveSlot(snapshot.slot_path, snapshot.internal_timestamp)
    return _build_payload(
        slot,
        caption,
        flags,
        parse_inventory_data(snapshot.game_data, snapshot.slot_path / "game_data.sav"),
        identify_platform_data(snapshot.game_data),
    )


def _map_for_mode(payload: dict, mode: str) -> dict:
    official = payload["carte_officielle"]
    selected = official["selected_mode"] if mode == "automatique" else mode
    return {**official, **official.get("scenarios", {}).get(selected, {}), "selected_mode": selected}


def _profile_for_mode(payload: dict, mode: str) -> dict:
    profiles = {item["id"]: item for item in payload["referentiel_100"]["profiles"]}
    return profiles[mode]


def _print_summary(payload: dict, map_mode: str, profile_mode: str, language: str) -> None:
    text = partial(message, locale=language)
    save = payload["sauvegarde"]
    print(text('cli-latest-save', slot=save['slot'], date=save['date']))
    print(text('cli-platform', platform=translate_text(save['plateforme'], language)))
    print(text('cli-save-path', path=save['chemin']))
    for name, data in payload["categories"].items():
        label = translate_text(data['label'], language) if data.get('label') else name
        remaining = text('cli-remaining', count=data['total'] - data['faits'])
        print(f"{label:32} {data['faits']:>4} / {data['total']:<4}  {remaining}")
    official = _map_for_mode(payload, map_mode)
    visibility = text('cli-map-visible' if official['visible_dans_le_jeu'] else 'cli-map-estimate')
    print('\n' + text('cli-map-progress', done=official['faits'], total=official['total'],
                      percent=official['pourcentage'], visibility=visibility))
    formula = text('cli-map-dlc' if official['selected_mode'] == 'dlc' else 'cli-map-base')
    selection = text('cli-map-automatic' if map_mode == 'automatique' else 'cli-map-forced')
    print(text('cli-map-formula', formula=formula, selection=selection))
    profile = _profile_for_mode(payload, profile_mode)
    label = translate_text(profile['label'], language)
    progress = profile["progress"]
    print()
    if profile.get("available") is False:
        print(text('cli-profile-unavailable', label=label, reason=translate_text(progress['mode'], language)))
    elif progress.get("faits") is not None:
        percent = 100 * progress["faits"] / progress["total"] if progress["total"] else 0
        print(text('cli-profile-progress', label=label, done=progress['faits'], total=progress['total'], percent=percent))
    else:
        print(text('cli-profile-mixed', label=label, done=progress['faits_automatiques'],
                   automatic=progress['total_automatique'], manual=progress['total_manuel'], total=progress['total']))
    reference = payload.get("referentiel_100")
    if reference:
        audit = reference["audit"]
        print(text('cli-reference-summary', categories=audit['categories'], groups=audit['axes'],
                   incomplete=audit['obligatoires_incompletes']))
        print(translate_text(reference['global_score']['reason'], language))


def _watch(path: str | None, interval: float, map_mode: str, profile_mode: str, language: str) -> None:
    sync = ReliableSaveSync(path, lambda: _payload(path), snapshot_payload_factory=_payload_snapshot)
    previous_revision = 0
    previous_problem = None
    print(message('cli-watching', language))
    while True:
        result = sync.check(include_report=True)
        payload = result["report"]
        state = result["synchronisation"]
        revision = state["report_revision"]
        problem = (state["status_label"], state["error"]) if state["candidate_status"] else None
        if problem and problem != previous_problem:
            parts = [translate_text(label, language) for label in dict.fromkeys(problem) if label]
            print(" — ".join(parts), file=sys.stderr)
        previous_problem = problem
        if payload is not None and revision != previous_revision:
            if previous_revision:
                print('\n' + message('cli-new-save', language))
            _print_summary(payload, map_mode, profile_mode, language)
            previous_revision = revision
        time.sleep(interval)


_PARSE_DIAGNOSTICS = (
    ('unrecognized arguments: %s', 'cli-arg-unrecognized', {'%s': 'arguments'}),
    ('the following arguments are required: %s', 'cli-arg-required', {'%s': 'arguments'}),
    ('expected one argument', 'cli-arg-missing-value', {}),
    ('invalid choice: %(value)r (choose from %(choices)s)', 'cli-arg-invalid-choice',
     {'%(value)r': 'value', '%(choices)s': 'choices'}),
    ('invalid %(type)s value: %(value)r', 'cli-arg-invalid-type',
     {'%(type)s': 'type', '%(value)r': 'value'}),
    ('ambiguous option: %(option)s could match %(matches)s', 'cli-arg-ambiguous',
     {'%(option)s': 'option', '%(matches)s': 'matches'}),
    ('ignored explicit argument %r', 'cli-arg-unexpected-value', {'%r': 'value'}),
)


def _match_argparse(template: str, detail: str, fields: dict[str, str]):
    # Match the wording of this interpreter, including any system gettext
    # translation, while passing the original argument values through intact.
    pattern = re.escape(argparse._(template))
    for placeholder, name in fields.items():
        capture = '.*' if placeholder.endswith('r') else '.*?'
        pattern = pattern.replace(re.escape(placeholder), f'(?P<{name}>{capture})', 1)
    return re.fullmatch(pattern, detail, re.DOTALL)


class _CliHelpFormatter(argparse.HelpFormatter):
    def __init__(self, prog, *, text):
        super().__init__(prog)
        self._text = text

    def add_usage(self, usage, actions, groups, prefix=None):
        if prefix is None:
            prefix = self._text('cli-arg-usage')
        super().add_usage(usage, actions, groups, prefix)


class _CliParser(argparse.ArgumentParser):
    def __init__(self, language, **options):
        self._text = partial(message, locale=language)
        super().__init__(formatter_class=partial(_CliHelpFormatter, text=self._text), **options)
        self._positionals.title = self._text('cli-arg-positionals')
        self._optionals.title = self._text('cli-arg-options')

    def _localized_detail(self, detail):
        wrapped = _match_argparse('argument %(argument_name)s: %(message)s', detail,
                                  {'%(argument_name)s': 'argument', '%(message)s': 'detail'})
        argument = wrapped['argument'] if wrapped else None
        body = wrapped['detail'] if wrapped else detail
        for template, key, fields in _PARSE_DIAGNOSTICS:
            match = _match_argparse(template, body, fields)
            if match is None:
                continue
            values = match.groupdict()
            if key == 'cli-arg-required' and values['arguments'] == 'commande':
                return self._text('cli-arg-command-required')
            if key == 'cli-arg-invalid-choice' and argument == 'commande':
                return self._text('cli-arg-unknown-command', **values)
            if key == 'cli-arg-invalid-type' and values['type'] in {'int', 'float'}:
                value_type = values.pop('type')
                key = 'cli-arg-invalid-int' if value_type == 'int' else 'cli-arg-invalid-float'
            localized = self._text(key, **values)
            return (self._text('cli-arg-labeled-error', argument=argument, detail=localized)
                    if argument else localized)
        return detail

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, self._text('cli-arg-error', program=self.prog, detail=self._localized_detail(message)) + '\n')


def build_parser(language: str | None = None) -> argparse.ArgumentParser:
    text = partial(message, locale=language)
    parser = _CliParser(language, description=text('cli-description'), add_help=False)
    help_text = text('cli-help')
    parser.add_argument('-h', '--help', action='help', help=help_text)
    sub = parser.add_subparsers(dest="commande", required=True, title=text('cli-arg-commands'),
                                parser_class=partial(_CliParser, language))
    analyse = sub.add_parser("analyse", help=text('cli-help-analyse'), add_help=False)
    reste = sub.add_parser("reste", help=text('cli-help-reste'), add_help=False)
    watch = sub.add_parser("surveille", help=text('cli-help-surveille'), add_help=False)
    interface = sub.add_parser("interface", help=text('cli-help-interface'), add_help=False)
    folder_help = text('cli-help-save-folder')
    for command in (analyse, reste, watch, interface):
        command.add_argument('-h', '--help', action='help', help=help_text)
        command.add_argument("sauvegarde", nargs="?", metavar=text('cli-arg-save-folder'), help=folder_help)
    json_help = text('cli-help-json')
    for command in (analyse, reste):
        command.add_argument("--json", action="store_true", dest="as_json", help=json_help)
    for command in (analyse, watch):
        command.add_argument("--formule-carte", choices=("automatique", "base", "dlc"), default="automatique",
                             help=text('cli-help-map-mode'))
        command.add_argument("--profil", choices=("automatique", "base", "dlc", "amiibo", "expert"),
                             default="automatique", help=text('cli-help-profile'))
    reste.add_argument("--categorie", required=True, metavar=text('cli-arg-category'), help=text('cli-help-category'))
    watch.add_argument("--intervalle", type=float, default=3.0, metavar=text('cli-arg-seconds'),
                       help=text('cli-help-interval'))
    interface.add_argument("--port", type=int, default=8765, metavar=text('cli-arg-port'), help=text('cli-help-port'))
    interface.add_argument("--sans-navigateur", action="store_true", help=text('cli-help-no-browser'))
    interface.add_argument(
        "--arreter-avec-emulateur", "--arreter-avec-ryujinx",
        dest="arreter_avec_emulateur", action="store_true", help=argparse.SUPPRESS,
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    language = saved_language(companion_data_dir())
    args = build_parser(language).parse_args(argv)
    try:
        if args.commande == "surveille":
            _watch(args.sauvegarde, max(args.intervalle, 0.5), args.formule_carte, args.profil, language)
            return 0
        if args.commande == "interface":
            factory = lambda: _payload(args.sauvegarde)
            sync = ReliableSaveSync(
                args.sauvegarde,
                factory,
                snapshot_payload_factory=_payload_snapshot,
            )
            selected_emulator: list[str | None] = [None]

            def selected_emulator_running() -> bool:
                source = sync.source_emulator()
                if source:
                    selected_emulator[0] = source
                active = reliable_running_emulators()
                if selected_emulator[0] in {"ryujinx", "cemu"}:
                    return any(backend.id == selected_emulator[0] for backend in active)
                if len(active) == 1:
                    selected_emulator[0] = active[0].id
                return bool(active)

            serve(factory, port=args.port, open_browser=not args.sans_navigateur,
                  sync_controller=sync,
                  monitor_emulator=args.arreter_avec_emulateur,
                  emulator_running=selected_emulator_running)
            return 0
        payload = _payload(args.sauvegarde)
        if args.commande == "analyse":
            print(json.dumps(payload, ensure_ascii=False, indent=2) if args.as_json else "", end="")
            if not args.as_json:
                _print_summary(payload, args.formule_carte, args.profil, language)
            return 0
        category = args.categorie.lower().replace(" ", "_")
        data = payload["categories"].get(category)
        if data is None:
            choices = ", ".join(payload["categories"])
            print(message('cli-error', language,
                          detail=message('cli-unknown-category', language, choices=choices)), file=sys.stderr)
            return 2
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            items = present(data['restants'], language)
            label = translate_text(data['label'], language) if data.get('label') else category
            print(message('cli-remaining-in-category', language, label=label, count=len(items)))
            for item in items:
                print(_item_line(item, language))
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, SaveError) as exc:
        detail = translate_text(str(exc), language) if isinstance(exc, SaveError) else str(exc)
        print(message('cli-error', language, detail=detail), file=sys.stderr)
        return 2
