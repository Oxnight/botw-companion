$ErrorActionPreference = "Stop"

# This file is saved as UTF-8 with a byte order mark so that Windows PowerShell 5.1
# reads accented and Cyrillic text correctly. Other Windows languages see English.
$messages = @{
    en = @{
        NotWindows = "This installer must be run on Windows 10 or Windows 11."
        Incomplete = "The BOTW Companion clone is incomplete, or the installer is no longer in its windows folder."
        NoPython = "Windows Python was not found."
        RunFirst = "From PowerShell, first run:"
        Installed = "BOTW Companion is installed."
        UseShortcut = "Use the Desktop or Start menu shortcut."
        KeepClone = "The clone must stay in this location: {0}"
        MissingFolder = "The BOTW Companion folder was not found. Run the Windows installer again from the project clone."
        MissingPython = "Windows Python was not found. Create the .venv environment or install the embedded runtime, then run the installer again."
    }
    fr = @{
        NotWindows = "Cet installeur doit être exécuté sous Windows 10 ou Windows 11."
        Incomplete = "Le clone BOTW Companion est incomplet ou l'installeur n'est plus dans son dossier windows."
        NoPython = "Python Windows est introuvable."
        RunFirst = "Depuis PowerShell, exécute d'abord :"
        Installed = "BOTW Companion est installé."
        UseShortcut = "Utilise le raccourci du Bureau ou du menu Démarrer."
        KeepClone = "Le clone doit rester à cet emplacement : {0}"
        MissingFolder = "Le dossier BOTW Companion est introuvable. Relance l'installeur Windows depuis le clone du projet."
        MissingPython = "Python Windows est introuvable. Crée l'environnement .venv ou installe le runtime embarqué, puis relance l'installeur."
    }
    ru = @{
        NotWindows = "Этот установщик нужно запускать в Windows 10 или Windows 11."
        Incomplete = "Клон BOTW Companion неполон, или установщик больше не находится в своей папке windows."
        NoPython = "Python для Windows не найден."
        RunFirst = "Сначала выполните в PowerShell:"
        Installed = "BOTW Companion установлен."
        UseShortcut = "Используйте ярлык на рабочем столе или в меню «Пуск»."
        KeepClone = "Клон должен оставаться в этой папке: {0}"
        MissingFolder = "Папка BOTW Companion не найдена. Снова запустите установщик Windows из клона проекта."
        MissingPython = "Python для Windows не найден. Создайте окружение .venv или установите встроенную среду выполнения, затем снова запустите установщик."
    }
}
$language = (Get-UICulture).TwoLetterISOLanguageName
if (-not $messages.ContainsKey($language)) { $language = "en" }
$text = $messages[$language]

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    Write-Error $text.NotWindows
    exit 1
}

$scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDirectory
$projectManifest = Join-Path $projectRoot "pyproject.toml"
$packageDirectory = Join-Path $projectRoot "botw_companion"

if (-not (Test-Path -LiteralPath $projectManifest -PathType Leaf) -or
    -not (Test-Path -LiteralPath $packageDirectory -PathType Container)) {
    Write-Error $text.Incomplete
    exit 1
}

$pythonCandidates = @(
    (Join-Path $projectRoot "runtime\pythonw.exe"),
    (Join-Path $projectRoot "python\pythonw.exe"),
    (Join-Path $projectRoot ".venv\Scripts\pythonw.exe")
)
$pythonPath = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not $pythonPath) {
    Write-Host $text.NoPython -ForegroundColor Red
    Write-Host $text.RunFirst
    Write-Host "  py -3.12 -m venv .venv"
    Write-Host "  .\.venv\Scripts\python.exe -m pip install -e ."
    exit 1
}

$dataDirectory = Join-Path $env:LOCALAPPDATA "BOTW Companion"
$launcherDirectory = Join-Path $dataDirectory "Launcher"
$startMenuDirectory = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$desktopDirectory = [Environment]::GetFolderPath("Desktop")
$installedVbs = Join-Path $launcherDirectory "BOTW Companion.vbs"
$installedIcon = Join-Path $launcherDirectory "BOTW Companion.ico"
$configPath = Join-Path $dataDirectory "launcher.json"

New-Item -ItemType Directory -Force -Path $launcherDirectory | Out-Null
New-Item -ItemType Directory -Force -Path $startMenuDirectory | Out-Null
Copy-Item -LiteralPath (Join-Path $scriptDirectory "BOTW Companion.vbs") -Destination $installedVbs -Force
Copy-Item -LiteralPath (Join-Path $scriptDirectory "BOTW Companion.ico") -Destination $installedIcon -Force
[IO.File]::WriteAllText((Join-Path $launcherDirectory "project-root.txt"), $projectRoot, [Text.Encoding]::Unicode)
# The .vbs launcher cannot read UTF-8: hand it its two messages as Unicode text.
[IO.File]::WriteAllText((Join-Path $launcherDirectory "messages.txt"), ($text.MissingFolder + "`r`n" + $text.MissingPython), [Text.Encoding]::Unicode)

$configuration = if (Test-Path -LiteralPath $configPath -PathType Leaf) {
    Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
} else {
    [PSCustomObject]@{
        schema_version = 1
        project_root = $projectRoot
        port = 8765
        ryujinx_process_names = @("Ryujinx.exe", "Ryujinx.Ava.exe")
        cemu_process_names = @("Cemu.exe")
    }
}
if ($null -eq $configuration.PSObject.Properties["project_root"]) {
    $configuration | Add-Member -NotePropertyName project_root -NotePropertyValue $projectRoot
} else {
    $configuration.project_root = $projectRoot
}
$configuration | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $configPath -Encoding UTF8 -NoNewline

$wscript = Join-Path $env:WINDIR "System32\wscript.exe"
$shortcutHost = New-Object -ComObject WScript.Shell
foreach ($shortcutPath in @(
    (Join-Path $desktopDirectory "BOTW Companion.lnk"),
    (Join-Path $startMenuDirectory "BOTW Companion.lnk")
)) {
    $shortcut = $shortcutHost.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $wscript
    $shortcut.Arguments = '"' + $installedVbs + '"'
    $shortcut.WorkingDirectory = $projectRoot
    $shortcut.IconLocation = $installedIcon + ",0"
    $shortcut.Description = "BOTW Companion"
    $shortcut.Save()
}

Write-Host $text.Installed -ForegroundColor Green
Write-Host $text.UseShortcut
Write-Host ($text.KeepClone -f $projectRoot)
