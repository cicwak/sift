param(
    [string]$Version = 'v0.1.0',
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'sift\bin')
)
$ErrorActionPreference = 'Stop'
$cpu = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$arch = switch ($cpu) {
    'AMD64' { 'x64' }
    'ARM64' { 'arm64' }
    default { throw "Unsupported architecture: $cpu" }
}
$asset = "sift-windows-$arch.exe"
$base = "https://github.com/cicwak/sift/releases/download/$Version"
$tmp = Join-Path $InstallDir ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Force $tmp | Out-Null
try {
    $bin = Join-Path $tmp $asset
    Invoke-WebRequest -UseBasicParsing "$base/$asset" -OutFile $bin
    $manifest = (Invoke-WebRequest -UseBasicParsing "$base/SHA256SUMS").Content
    if ($manifest -is [byte[]]) { $manifest = [Text.Encoding]::UTF8.GetString($manifest) }
    $pattern = '(?m)^([a-fA-F0-9]{64})  ' + [regex]::Escape($asset) + '\r?$'
    if ($manifest -notmatch $pattern) { throw "Missing checksum for $asset" }
    if ((Get-FileHash $bin -Algorithm SHA256).Hash -ne $Matches[1]) { throw "Checksum mismatch for $asset" }
    & $bin --version
    if ($LASTEXITCODE -ne 0) { throw "Executable failed to start" }
    Move-Item -Force $bin (Join-Path $InstallDir 'sift.exe')
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($InstallDir -notin ($userPath -split ';')) {
        [Environment]::SetEnvironmentVariable('Path', "$InstallDir;$userPath", 'User')
    }
    if ($InstallDir -notin ($env:Path -split ';')) { $env:Path = "$InstallDir;$env:Path" }
    Write-Output "Installed $InstallDir\sift.exe"
} finally {
    Remove-Item -Recurse -Force $tmp
}
