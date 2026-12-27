$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path 'reference.wav')) { throw 'Copy the exact approved reference WAV as reference.wav' }
if ((Get-FileHash 'reference.wav' -Algorithm SHA256).Hash.ToLower() -ne '3417152b03472d4c075bfb7f4f3c375085d90ac3191a18c094e2ea80e4499c82') {throw 'Wrong reference file'}
$os = Get-CimInstance Win32_OperatingSystem
if ($os.FreePhysicalMemory -lt 6MB) {throw 'Less than 6 GB free RAM. Close other software or use a better machine; no installation started.'}
if (!(Test-Path '.venv\Scripts\python.exe')) {
    py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Install genuine Python 3.11 from python.org first.' }
}
& '.venv\Scripts\python.exe' -m pip install 'chatterbox-tts==0.1.7'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& '.venv\Scripts\python.exe' server.py
