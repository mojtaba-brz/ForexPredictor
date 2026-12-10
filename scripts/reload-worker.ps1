param(
    [Parameter(Mandatory = $true)]
    [string]$Chart,
    [string]$ExpectedBridge = '0.16',
    [switch]$AttachOnly
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$labPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $labPython)) { throw 'Create the project virtual environment first.' }
$mqlDirectory = Get-Item -LiteralPath $projectRoot
while ($null -ne $mqlDirectory -and $mqlDirectory.Name -ne 'MQL5') {
    $mqlDirectory = $mqlDirectory.Parent
}
if ($null -eq $mqlDirectory) { throw 'This helper requires the repository inside the selected terminal MQL5 directory.' }
$uiTools = Join-Path $projectRoot 'artifacts\windows-ui-tools'
if (-not (Test-Path -LiteralPath $uiTools)) {
    throw 'Install scripts/requirements-windows-ui.txt into artifacts/windows-ui-tools first; see docs/WORKER_AUTOMATION.md.'
}
$runId = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ') + '-' + [Guid]::NewGuid().ToString('N').Substring(0, 8)
$report = Join-Path $projectRoot ('artifacts\worker-ui\' + $runId + '.json')
$refreshReport = Join-Path $projectRoot ('artifacts\worker-ui\' + $runId + '-navigator.json')
$refreshArguments = @(
    (Join-Path $PSScriptRoot 'refresh_mt5_navigator.py'),
    '--terminal-data', $mqlDirectory.Parent.FullName, '--output', $refreshReport
)
& $labPython @refreshArguments
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$arguments = @(
    (Join-Path $PSScriptRoot 'attach_mt5_worker.py'),
    '--terminal-data', $mqlDirectory.Parent.FullName,
    '--chart', $Chart,
    '--expected-bridge', $ExpectedBridge,
    '--output', $report
)
if (-not $AttachOnly) { $arguments += '--reload' }
& $labPython @arguments
exit $LASTEXITCODE
