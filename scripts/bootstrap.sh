#!/bin/sh
# Run from any working directory, without a system Python.
set -eu
dir=${0%/*}
[ "$dir" != "$0" ] || dir=.
CDPATH= cd -P "$dir/.."
command -v uv >/dev/null || { echo 'Install uv first: https://docs.astral.sh/uv/getting-started/installation/' >&2; exit 1; }
export UV_PYTHON_INSTALL_DIR="$PWD/.uv-python" UV_PYTHON_DOWNLOADS=manual UV_NO_CONFIG=1 UV_NO_CACHE=1
[ ! -L "$UV_PYTHON_INSTALL_DIR" ] || { echo 'Refusing a linked .uv-python directory.' >&2; exit 1; }
if [ ! -d "$UV_PYTHON_INSTALL_DIR" ] || ! python=$(uv python find --managed-python --system --no-project 3.15.3 2>/dev/null); then
    uv python install --install-dir "$UV_PYTHON_INSTALL_DIR" --no-bin --no-registry 3.15.3 >&2
    python=$(uv python find --managed-python --system --no-project 3.15.3)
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
