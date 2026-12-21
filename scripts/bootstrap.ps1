# Windows PowerShell 5.1 and PowerShell 7. Only uv is required on PATH.
$ErrorActionPreference = 'Stop'
$root = [IO.Directory]::GetParent($PSScriptRoot).FullName
$uv = Get-Command -Name uv.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $uv) { throw 'Install uv first: https://docs.astral.sh/uv/getting-started/installation/' }

function Assert-LocalRuntimePath([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Refusing a linked Python runtime: $Path"
    }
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
    if (-not (Test-Path -LiteralPath $expected -PathType Leaf)) {
        & $uv.Source python install --install-dir $runtime --no-bin --no-registry 3.15.3 |
            ForEach-Object { [Console]::Error.WriteLine($_) }
        if ($LASTEXITCODE -ne 0) { throw 'uv could not install Python 3.15.3.' }
    }
    $python = & $uv.Source python find --managed-python --system --no-project 3.15.3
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
