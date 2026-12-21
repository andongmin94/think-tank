# Windows PowerShell 5.1 and PowerShell 7, Windows x64.
$ErrorActionPreference = 'Stop'
$root = [IO.Directory]::GetParent($PSScriptRoot).FullName
if ($args -contains '--help' -or $args -contains '-h') {
    'Usage: scripts/bootstrap.ps1 [--device cpu|cuda] [--llm] [--agent codex|claude|both]'
    return
}
if ($args -contains '--check') { throw 'Use scripts/setup_experiments.py --device cpu|cuda --check for a local probe.' }

function Assert-LocalRuntimePath([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing a linked runtime path: $Path"
    }
}

function Get-UvExecutable {
    $globalUv = Get-Command -Name uv.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $bin = Join-Path $root '.uv-bin'
    $exe = Join-Path $bin 'uv.exe'
    if ($globalUv -and $globalUv.Source -ne $exe) { return $globalUv.Source }
    Assert-LocalRuntimePath $bin
    Assert-LocalRuntimePath $exe
    if (Test-Path -LiteralPath $exe -PathType Leaf) { return $exe }
    if (Test-Path -LiteralPath $exe) { throw "Expected a file at $exe" }
    if ($env:UV_OFFLINE -in '1','true','yes','on') { throw 'uv is unavailable and UV_OFFLINE forbids downloading it.' }

    $ProgressPreference = 'SilentlyContinue'
    $name = 'uv-x86_64-pc-windows-msvc.zip'
    $url = "https://github.com/astral-sh/uv/releases/latest/download/$name"
    [Console]::Error.WriteLine("Downloading the latest stable uv to $bin")
    $work = Join-Path $bin ([Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($work)
    $archive = Join-Path $work $name
    $checksum = Join-Path $work 'sha256'
    $staged = Join-Path $work 'uv.exe'
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "$url.sha256" -OutFile $checksum -TimeoutSec 60
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive -TimeoutSec 240
        $sha = [Security.Cryptography.SHA256]::Create()
        $stream = [IO.File]::OpenRead($archive)
        try {
            $actual = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
        } finally {
            $stream.Dispose()
            $sha.Dispose()
        }
        if ([IO.File]::ReadAllText($checksum).Trim() -ne "$actual  $name") { throw 'uv archive SHA256 mismatch.' }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [IO.Compression.ZipFile]::OpenRead($archive)
        try {
            [IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry('uv.exe'), $staged)
        } finally {
            $zip.Dispose()
        }
        # Publish only the verified executable. Move fails if another file appeared.
        [IO.File]::Move($staged, $exe)
    } finally {
        foreach ($file in $archive,$checksum,$staged) { [IO.File]::Delete($file) }
        [IO.Directory]::Delete($work)
    }
    return $exe
}

$runtime = Join-Path $root '.uv-python'
$settings = @{ UV_PYTHON_DOWNLOADS = 'manual'; UV_PYTHON_INSTALL_DIR = $runtime; UV_NO_CONFIG = '1'; UV_NO_CACHE = '1' }
$previous = @{}
$encoding = [Console]::OutputEncoding
Push-Location -LiteralPath $root
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $settings[$name], 'Process')
    }
    Assert-LocalRuntimePath $runtime
    $base = Join-Path $runtime 'cpython-3.15.3-windows-x86_64-none'
    $expected = Join-Path $base 'python.exe'
    Assert-LocalRuntimePath $base
    Assert-LocalRuntimePath $expected
    $uv = Get-UvExecutable
    if (-not (Test-Path -LiteralPath $expected -PathType Leaf)) {
        & $uv python install --install-dir $runtime --no-bin --no-registry 3.15.3 |
            ForEach-Object { [Console]::Error.WriteLine($_) }
        if ($LASTEXITCODE -ne 0) { throw 'uv could not install Python 3.15.3.' }
    }
    $python = & $uv python find --managed-python --system --no-project 3.15.3
    if ($LASTEXITCODE -ne 0 -or $python -isnot [string] -or $python -ne $expected) {
        throw 'Expected project-local Python 3.15.3 for Windows x64.'
    }
    Assert-LocalRuntimePath $base
    Assert-LocalRuntimePath $expected
    & $python -E -s -B -X utf8 (Join-Path $PSScriptRoot 'bootstrap.py') @args
    $code = $LASTEXITCODE
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    [Console]::OutputEncoding = $encoding
    Pop-Location
}
exit $code
