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
python=$(/usr/bin/realpath "$python")
case "$python" in
    "$UV_PYTHON_INSTALL_DIR"/cpython-3.15.3-*/bin/python3.15) ;;
    *) echo 'Expected project-local Python 3.15.3.' >&2; exit 1 ;;
esac
exec "$python" -E -s -B -X utf8 "$PWD/scripts/bootstrap.py" "$@"
