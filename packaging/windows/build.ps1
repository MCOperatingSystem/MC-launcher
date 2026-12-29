# Builds out\mcos-launcher-VERSION-windows-setup.exe (GitHub Actions, windows-latest), or
# out\mcos-launcher-VERSION-windows-arm64-setup.exe on a PC with an ARM processor (windows-11-arm):
# PyInstaller makes the program, Prism Launcher's official build goes in, Inno Setup makes the installer.
# prepare.py and fetch-prism.py come first.
param([string]$Version = "0.0.0")
$ErrorActionPreference = "Stop"
$arm = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -eq "Arm64"
Set-Location (Resolve-Path "$PSScriptRoot\..\..")
python -m pip install --disable-pip-version-check pyinstaller pillow PyQt6 psutil
if ($LASTEXITCODE -ne 0) { throw "pip failed" }
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build-win packaging\windows\app.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Copy-Item -Recurse prism "dist\MCOS Launcher\_internal\prism"
if ($env:MCOS_SIGN) { & $env:MCOS_SIGN "dist\MCOS Launcher" }
$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { choco install innosetup -y --no-progress }
$for = if ($arm) { "/DArm64" } else { "/DX64" }
$sign = if ($env:MCOS_ISCC) { @("/DSign", $env:MCOS_ISCC) } else { @() }
& $iscc @sign "/DAppVersion=$Version" $for packaging\windows\app.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Get-ChildItem out
