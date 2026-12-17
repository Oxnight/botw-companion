from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

project_root = Path(SPECPATH).parent
package_root = project_root / "botw_companion"
dsu_root = project_root / "botw_companion" / "dsu" / "linux"
datas = collect_data_files(
    "botw_companion",
    excludes=[
        "data/catalog.json",
        "dsu/windows/*",
        "dsu/macos/*",
        "dsu/linux/JoyConDSU",
        "dsu/linux/libSDL3.so.0",
    ],
)
datas.extend(collect_data_files("certifi"))
datas.extend(collect_data_files("babel"))
datas.extend(collect_data_files("pytz"))
datas.extend([
    (str(project_root / "LICENSE"), "."),
    (str(project_root / "THIRD_PARTY_NOTICES.md"), "."),
    (str(project_root / "DATA_SOURCES.md"), "."),
    (str(project_root / "PRIVACY.md"), "."),
    (str(project_root / "SECURITY.md"), "."),
    (str(project_root / "licenses"), "licenses"),
])

a = Analysis(
    [str(project_root / "linux_entry.py")],
    pathex=[str(project_root)],
    binaries=[
        (str(dsu_root / "JoyConDSU"), "botw_companion/dsu/linux"),
        (str(dsu_root / "libSDL3.so.0"), "botw_companion/dsu/linux"),
    ],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The application never uses these, and some of their system libraries are GPL.
    excludes=["readline", "curses", "_curses", "_curses_panel", "_gdbm", "_dbm", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BOTW Companion",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="BOTW Companion",
)
