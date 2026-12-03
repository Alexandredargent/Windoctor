$ErrorActionPreference = 'Stop'
python -m pip install -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --clean --onefile --windowed --name WinDoctor gui.py
exit $LASTEXITCODE
