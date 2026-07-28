# Build optional page-performance addon zip (NOT bundled into X.tools.exe).
# Output: pack/dist/pagePerformance-addon.zip  (same folder as X.tools.exe)
#
# Layout inside zip (extract to EXE_DIR/addons/pagePerformance/):
#   manifest.json, node/, bin/, src/, config/, node_modules/, ms-playwright/, ...

param(
    [string]$NodeVersion = "22.19.0",
    [string]$OutDir = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Src = Join-Path $RepoRoot "pagePerformance"
if (-not (Test-Path $Src)) {
    throw "Source not found: $Src"
}

if (-not $OutDir) {
    $OutDir = Join-Path $RepoRoot "pack\dist"
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$StagingRoot = Join-Path $env:TEMP ("xtools-perf-addon-" + [guid]::NewGuid().ToString("N"))
$Staging = Join-Path $StagingRoot "pagePerformance"
New-Item -ItemType Directory -Force -Path $Staging | Out-Null

Write-Host "==> Staging source -> $Staging"
$excludeDirs = @("node_modules", "reports", ".workbuddy", ".git")
Get-ChildItem -Path $Src -Force | ForEach-Object {
    if ($_.PSIsContainer -and ($excludeDirs -contains $_.Name)) {
        return
    }
    if ($_.Name -eq ".DS_Store") { return }
    Copy-Item -Path $_.FullName -Destination (Join-Path $Staging $_.Name) -Recurse -Force
}

# Empty reports dir for runtime output
New-Item -ItemType Directory -Force -Path (Join-Path $Staging "reports") | Out-Null

$NodeZipName = "node-v$NodeVersion-win-x64.zip"
$NodeUrl = "https://nodejs.org/dist/v$NodeVersion/$NodeZipName"
$NodeZip = Join-Path $StagingRoot $NodeZipName
$NodeExtract = Join-Path $StagingRoot "node-extract"

Write-Host "==> Download portable Node $NodeVersion"
Invoke-WebRequest -Uri $NodeUrl -OutFile $NodeZip -UseBasicParsing
if (Test-Path $NodeExtract) { Remove-Item $NodeExtract -Recurse -Force }
Expand-Archive -Path $NodeZip -DestinationPath $NodeExtract -Force
$NodeFolder = Get-ChildItem $NodeExtract -Directory | Select-Object -First 1
if (-not $NodeFolder) { throw "Failed to extract Node zip" }
$NodeDest = Join-Path $Staging "node"
if (Test-Path $NodeDest) { Remove-Item $NodeDest -Recurse -Force }
Move-Item -Path $NodeFolder.FullName -Destination $NodeDest

$NodeExe = Join-Path $NodeDest "node.exe"
$NpmCmd = Join-Path $NodeDest "npm.cmd"
$NpxCmd = Join-Path $NodeDest "npx.cmd"
if (-not (Test-Path $NodeExe)) { throw "node.exe missing after extract" }

$BrowsersPath = Join-Path $Staging "ms-playwright"
New-Item -ItemType Directory -Force -Path $BrowsersPath | Out-Null
$env:PLAYWRIGHT_BROWSERS_PATH = $BrowsersPath

Write-Host "==> npm ci --omit=dev --ignore-scripts"
Push-Location $Staging
try {
    & $NpmCmd ci --omit=dev --ignore-scripts
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed: $LASTEXITCODE" }

    Write-Host "==> playwright install chromium (PLAYWRIGHT_BROWSERS_PATH=$BrowsersPath)"
    # Use local CLI — global `npx playwright` may be an older version and install wrong revision.
    & $NodeExe ".\node_modules\playwright\cli.js" install chromium
    if ($LASTEXITCODE -ne 0) { throw "playwright install failed: $LASTEXITCODE" }
}
finally {
    Pop-Location
}

$Pkg = Get-Content (Join-Path $Staging "package.json") -Raw | ConvertFrom-Json
$Version = if ($Pkg.version) { $Pkg.version } else { "1.0.0" }

$Manifest = @{
    name         = "pagePerformance"
    version      = $Version
    entry        = "bin/perf-server.js"
    nodeRel      = "node/node.exe"
    defaultPort  = 17890
    browsersPath = "ms-playwright"
    minNode      = $NodeVersion
} | ConvertTo-Json -Depth 4
Set-Content -Path (Join-Path $Staging "manifest.json") -Value $Manifest -Encoding UTF8

$ZipPath = Join-Path $OutDir "pagePerformance-addon.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }

Write-Host "==> Compress $ZipPath"
# Zip contents should extract as folder pagePerformance/ when user unzips into addons/
Compress-Archive -Path $Staging -DestinationPath $ZipPath -CompressionLevel Optimal

$sizeMb = [math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
Write-Host "==> Done: $ZipPath ($sizeMb MB)"
Write-Host "    Extract to: <X.tools.exe dir>\addons\  (so path is addons\pagePerformance\manifest.json)"

Remove-Item $StagingRoot -Recurse -Force -ErrorAction SilentlyContinue
