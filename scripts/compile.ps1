param(
    [string]$MetaEditor = 'C:\Program Files\MetaTrader 5\metaeditor64.exe',
    [ValidateSet('IndicatorLabWorker', 'ReferenceClose', 'ReferenceMissing', 'ReferenceTyped', 'ReferenceTiming', 'ReferenceProfiles', 'ReferenceSource')]
    [string[]]$Sources = @('IndicatorLabWorker', 'ReferenceClose', 'ReferenceMissing', 'ReferenceTyped', 'ReferenceTiming', 'ReferenceProfiles', 'ReferenceSource')
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$artifactRoot = Join-Path $projectRoot 'artifacts'
New-Item -ItemType Directory -Force -Path $artifactRoot | Out-Null
$stagingRoot = Join-Path $projectRoot 'build\mt5'
New-Item -ItemType Directory -Force -Path $stagingRoot | Out-Null
$mqlDirectory = Get-Item -LiteralPath $projectRoot
while ($null -ne $mqlDirectory -and $mqlDirectory.Name -ne 'MQL5') {
    $mqlDirectory = $mqlDirectory.Parent
}
foreach ($sourceName in $Sources) {
    $sourceFile = Join-Path $projectRoot ('mt5\' + $sourceName + '.mq5')
    $compileLog = Join-Path $artifactRoot ('compile-' + $sourceName + '.log')
    if (Test-Path -LiteralPath $compileLog) { Remove-Item -LiteralPath $compileLog }
    $startedAt = [DateTime]::UtcNow
    $compiler = Start-Process -FilePath $MetaEditor -WindowStyle Hidden -PassThru -ArgumentList @(
        ('/compile:"' + $sourceFile + '"'), ('/log:"' + $compileLog + '"')
    )
    if (-not $compiler.WaitForExit(30000)) {
        throw "MetaEditor exceeded 30 seconds; inspect its process and log."
    }
    if (-not (Test-Path -LiteralPath $compileLog)) { throw "Compiler did not produce $compileLog" }
    $result = Get-Content -LiteralPath $compileLog | Select-String '^Result:'
    Write-Output "$sourceName : $result"
    if ($result -notmatch 'Result: 0 errors, 0 warnings,') { throw 'Compilation was not clean.' }
    $candidates = @((Join-Path $projectRoot ('mt5\' + $sourceName + '.ex5')))
    if ($null -ne $mqlDirectory) {
        $relativeSource = $sourceFile.Substring($mqlDirectory.FullName.Length + 1)
        $relativeBinary = [System.IO.Path]::ChangeExtension($relativeSource, '.ex5')
        $section = if ($sourceName -eq 'IndicatorLabWorker') { 'Experts' } else { 'Indicators' }
        $candidates += Join-Path (Join-Path $mqlDirectory.FullName $section) $relativeBinary
    }
    $fresh = @($candidates | Where-Object {
        (Test-Path -LiteralPath $_) -and
        (Get-Item -LiteralPath $_).LastWriteTimeUtc -ge $startedAt.AddSeconds(-2)
    })
    if ($fresh.Count -eq 0) { throw "No fresh $sourceName.ex5 found at compiler output locations." }
    $publishedBinary = Join-Path $stagingRoot ($sourceName + '.ex5')
    Copy-Item -LiteralPath $fresh[0] -Destination $publishedBinary -Force
    Write-Output "Staged: $publishedBinary"
}
