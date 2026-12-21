#!/bin/sh
# Run from any working directory, without a system Python.
set -eu
dir=${0%/*}
[ "$dir" != "$0" ] || dir=.
CDPATH= cd -P "$dir/.."
for arg do
    case "$arg" in
        -h|--help) echo 'Usage: sh scripts/bootstrap.sh [--device cpu|cuda] [--llm] [--agent codex|claude|both]'; exit 0 ;;
        --check) echo 'Use scripts/setup_experiments.py --device cpu|cuda --check for a local probe.' >&2; exit 1 ;;
    esac
done

fail() { echo "$1" >&2; exit 1; }

download_uv() (
    case "${UV_OFFLINE:-}" in 1|[Tt][Rr][Uu][Ee]|[Yy][Ee][Ss]|[Oo][Nn]) fail 'uv is unavailable and UV_OFFLINE forbids downloading it.' ;; esac
    case "$(uname -m)" in
        x86_64|amd64) arch=x86_64 ;;
        arm64|aarch64) arch=aarch64 ;;
        *) fail 'Automatic uv installation requires x86_64 or arm64.' ;;
    esac
    case "$(uname -s)" in
        Darwin) target="$arch-apple-darwin" ;;
        Linux) target="$arch-unknown-linux-gnu"
            if [ -f "/lib/ld-musl-$arch.so.1" ]; then target="$arch-unknown-linux-musl"; fi ;;
        *) fail 'Automatic uv installation requires Linux or macOS.' ;;
    esac
    name="uv-$target.tar.gz"
    url="https://github.com/astral-sh/uv/releases/latest/download/$name"
    echo "Downloading the latest stable uv to $bin" >&2
    mkdir -p "$bin"
    work=$(mktemp -d "$bin/.download-XXXXXXXX")
    trap 'rm -f "$work/archive" "$work/uv"; rmdir "$work"' 0
    trap 'exit 1' HUP INT TERM
    expected=$(curl -q -fsSL --proto '=https' --max-time 60 "$url.sha256")
    curl -q -fsSL --proto '=https' --max-time 240 -o "$work/archive" "$url"
    if command -v sha256sum >/dev/null; then
        actual=$(sha256sum < "$work/archive")
    else
        actual=$(shasum -a 256 < "$work/archive")
    fi
    [ "$expected" = "${actual%% *}  $name" ] || fail 'uv archive SHA256 mismatch.'
    # Extract one member to stdout. Publish only a complete file without overwriting.
    tar -xOzf "$work/archive" "uv-$target/uv" > "$work/uv"
    [ -s "$work/uv" ] || fail 'Missing uv executable.'
    chmod 755 "$work/uv"
    ln "$work/uv" "$uv"
)

export UV_PYTHON_INSTALL_DIR="$PWD/.uv-python" UV_PYTHON_DOWNLOADS=manual UV_NO_CONFIG=1 UV_NO_CACHE=1
[ ! -L "$UV_PYTHON_INSTALL_DIR" ] || fail 'Refusing a linked .uv-python directory.'
bin="$PWD/.uv-bin"
uv=$(command -v uv || :)
if [ -z "$uv" ] || [ "$uv" = "$bin/uv" ]; then
    uv="$bin/uv"
    [ ! -L "$bin" ] && [ ! -L "$uv" ] || fail 'Refusing a linked local uv path.'
    if [ ! -e "$uv" ]; then download_uv; fi
fi
case "$uv" in /*) ;; *) fail 'Expected an absolute uv executable path.' ;; esac
[ -f "$uv" ] && [ -x "$uv" ] || fail "Expected an executable file at $uv"
if [ ! -d "$UV_PYTHON_INSTALL_DIR" ] || ! python=$("$uv" python find --managed-python --system --no-project 3.15.3 2>/dev/null); then
    "$uv" python install --install-dir "$UV_PYTHON_INSTALL_DIR" --no-bin --no-registry 3.15.3 >&2
    python=$("$uv" python find --managed-python --system --no-project 3.15.3)
fi
# Resolve the directory with shell builtins. uv can return a link such as bin/python3.
bindir=$(CDPATH= cd -P "${python%/*}" && pwd -P)
base=${bindir%/bin}
target=$bindir/python3.15
case "$target" in
    "$UV_PYTHON_INSTALL_DIR"/cpython-3.15.3-*/bin/python3.15)
        if [ "${base%/*}" = "$UV_PYTHON_INSTALL_DIR" ] && [ ! -L "$target" ] && [ "$python" -ef "$target" ]; then
            exec "$target" -E -s -B -X utf8 "$PWD/scripts/bootstrap.py" "$@"
        fi ;;
esac
echo 'Expected project-local Python 3.15.3.' >&2
exit 1
