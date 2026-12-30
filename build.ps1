$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path '.venv\Scripts\python.exe')) {
        python -m venv .venv
        if ($LASTEXITCODE) {throw 'Could not create the virtual environment.'}
    }
    $python = '.\.venv\Scripts\python.exe'
    & $python -m pip install --disable-pip-version-check -r requirements.txt 'pyinstaller>=6.11,<7'
    if ($LASTEXITCODE) {throw 'Dependency installation failed.'}
    & $python -m PyInstaller --noconfirm --windowed --onefile --name WinDoctor --version-file version_info.txt --icon art\WinDoctor.ico --add-data 'art;art' --add-data 'theme.qss;.' --add-data 'report.css;.' --add-data 'LICENSE;.' gui.py
    if ($LASTEXITCODE) {throw 'Packaging failed.'}
} finally {
    Pop-Location
}
