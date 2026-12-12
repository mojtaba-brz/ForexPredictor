param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$destinationPath = [System.IO.Path]::GetFullPath($Destination)
if (Test-Path -LiteralPath $destinationPath) { throw 'Choose a new runtime destination.' }
$archivePath = $destinationPath + '.tar.gz'
if (Test-Path -LiteralPath $archivePath) { throw 'Runtime archive already exists.' }
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destinationPath) | Out-Null
$url = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261208/cpython-3.12.16%2B20261208-x86_64-pc-windows-msvc-install_only.tar.gz'
$expected = 'a5cba4b190026e24b39c7c86393158f3efb13650ae082620470fdc8cdab7bd74'
Invoke-WebRequest -Uri $url -OutFile $archivePath
$actual = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected) { throw 'Python runtime archive SHA-256 mismatch.' }
New-Item -ItemType Directory -Path $destinationPath | Out-Null
& tar -xzf $archivePath -C $destinationPath
if ($LASTEXITCODE -ne 0) { throw 'Python runtime extraction failed.' }
$python = Join-Path $destinationPath 'python\python.exe'
if ((& $python --version) -ne 'Python 3.12.16') { throw 'Unexpected Python runtime version.' }
Write-Output "Verified CPython runtime: $python (SHA-256 $actual)"
