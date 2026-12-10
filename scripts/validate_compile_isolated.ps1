param([Parameter(Mandatory=$true)][string]$OutputDirectory,
      [string]$MetaEditor = 'C:\Program Files\MetaTrader 5\metaeditor64.exe')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$evidenceRoot = [System.IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $evidenceRoot) { throw 'Evidence directory must be fresh' }
New-Item -ItemType Directory -Path $evidenceRoot | Out-Null
$sourceRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('IndicatorLabCompile-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $sourceRoot | Out-Null
Get-ChildItem -LiteralPath (Join-Path $projectRoot 'mt5') -File | Where-Object { $_.Extension -in @('.mq5','.mqh') } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $sourceRoot
}
$compilerPath = (Get-Item -LiteralPath $MetaEditor).FullName
$records = @()
foreach ($sourceFile in (Get-ChildItem -LiteralPath $sourceRoot -Filter '*.mq5')) {
    $logPath = Join-Path $evidenceRoot ($sourceFile.BaseName + '.log')
    $binaryPath = [System.IO.Path]::ChangeExtension($sourceFile.FullName,'.ex5')
    $startedAt = [DateTime]::UtcNow
    $compiler = Start-Process -FilePath $compilerPath -WindowStyle Hidden -PassThru -ArgumentList @(
        ('/compile:"' + $sourceFile.FullName + '"'),('/log:"' + $logPath + '"'))
    if (-not $compiler.WaitForExit(30000)) { throw 'Compiler exceeded bounded observation; inspect retained process' }
    if (-not (Test-Path -LiteralPath $logPath)) { throw 'Compiler did not produce evidence' }
    $result = Get-Content -LiteralPath $logPath | Select-String '^Result:'
    if ($result -notmatch 'Result: 0 errors, 0 warnings,') { throw ('Unclean compile: ' + $sourceFile.Name + ' ' + $result) }
    if (-not (Test-Path -LiteralPath $binaryPath)) { throw ('No isolated binary: ' + $binaryPath) }
    if ((Get-Item -LiteralPath $binaryPath).LastWriteTimeUtc -lt $startedAt.AddSeconds(-2)) { throw 'Stale binary' }
    Copy-Item -LiteralPath $binaryPath -Destination $evidenceRoot
    $records += [ordered]@{ source=$sourceFile.Name; source_sha256=(Get-FileHash -LiteralPath $sourceFile.FullName -Algorithm SHA256).Hash.ToLower(); binary_sha256=(Get-FileHash -LiteralPath $binaryPath -Algorithm SHA256).Hash.ToLower(); result=[string]$result; log=$logPath }
    Write-Output ($sourceFile.Name + ': ' + $result)
}
[ordered]@{ success=$true; compiler=$compilerPath; compiler_version=(Get-Item -LiteralPath $compilerPath).VersionInfo.FileVersion; isolated_source_root=$sourceRoot; deployment_performed=$false; sources=$records } | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $evidenceRoot 'results.json') -Encoding UTF8
