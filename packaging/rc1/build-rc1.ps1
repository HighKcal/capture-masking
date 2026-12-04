param(
    [string]$Python = "$env:LOCALAPPDATA/Programs/Python/Python312/python.exe",
    [string]$Cache = "$env:LOCALAPPDATA/capture-masking",
    [string]$CpuTorchTree,
    [string]$Sources = "$env:TEMP/capture-masking-dist01-sources",
    [string]$OutputZip = (Join-Path $PSScriptRoot '../../output/DIST-01/가림캡처-RC1-Windows-x64.zip')
)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $OutputZip) { throw 'Output ZIP already exists. Specify a new -OutputZip.' }
if (!$CpuTorchTree) {
    $uvArchives = Join-Path $env:LOCALAPPDATA 'uv/cache/archive-v0'
    $match = Get-ChildItem -LiteralPath $uvArchives -Directory | Where-Object {
        Test-Path -LiteralPath (Join-Path $_.FullName 'torch-2.7.1+cpu.dist-info/RECORD')
    } | Select-Object -First 1
    if (!$match) { throw 'Supply -CpuTorchTree pointing to the extracted pinned torch CPU wheel.' }
    $CpuTorchTree = $match.FullName
}
$pythonHome = Split-Path -Parent (Resolve-Path -LiteralPath $Python)
$work = Join-Path $env:TEMP ('capture-masking-rc1-build-' + [Guid]::NewGuid().ToString('N'))
$runtime = Join-Path $work 'runtime'
$stage = Join-Path $work 'package'
$sourceManifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'notices/corresponding-sources.json') -Raw -Encoding utf8 | ConvertFrom-Json
[IO.Directory]::CreateDirectory($Sources) | Out-Null
foreach ($source in $sourceManifest.sources) {
    $file = Join-Path $Sources $source.name
    if (!(Test-Path -LiteralPath $file)) {
        $pending = $file + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
        try {
            Invoke-WebRequest -Uri $source.url -OutFile $pending
            if ((Get-FileHash -LiteralPath $pending).Hash -ne $source.sha256) { throw 'Source archive hash mismatch' }
            Move-Item -LiteralPath $pending -Destination $file
        } finally { if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending } }
    }
    if ((Get-FileHash -LiteralPath $file).Hash -ne $source.sha256) { throw "Source archive differs: $file" }
}
& $Python -B -X utf8 (Join-Path $PSScriptRoot 'runtime_build.py') --output $runtime --python-home $pythonHome `
    --gui-site "$Cache/gui-selection-v0/venv/Lib/site-packages" `
    --ocr-site "$Cache/ocr-adapters-v0/env-rapid/Lib/site-packages" `
    --ner-site "$Cache/TXT-01/venv/Lib/site-packages" --cpu-torch-tree $CpuTorchTree
if ($LASTEXITCODE -ne 0) { throw 'Private runtime build or smoke test failed.' }
& $Python -B -X utf8 (Join-Path $PSScriptRoot 'build.py') --stage $stage --cache $Cache --runtime $runtime --sources $Sources --zip $OutputZip
if ($LASTEXITCODE -ne 0) { throw 'RC1 assembly failed.' }
Get-FileHash -Algorithm SHA256 -LiteralPath $OutputZip
