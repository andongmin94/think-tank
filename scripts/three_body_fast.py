"""Optional three-body column accelerator. The standard commands stay Python-only.

Run once per process. The selected launcher, source and binary join the solver
manifest, so a fast study cannot silently replay with another build.
"""
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import sys

from _publication_files import ensure_unlinked
import _three_body as solver
import three_body_convergence as convergence

BINARY = "_tt3.pyd" if sys.platform == "win32" else "_tt3.so"
FILES = (Path(__file__).name, "_tt3.c", BINARY)


@contextmanager
def accelerated():
    """A command uses one kernel for every solve, including independent checks."""
    for name in FILES:
        path = Path(__file__).with_name(name)
        ensure_unlinked(path)
        if not path.is_file():
            raise ValueError(f"3체 가속 계산 파일이 없습니다. {name}")
    spec = importlib.util.spec_from_file_location("_tt3", Path(__file__).with_name(BINARY))
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)

    def column(self, functions, new):
        data, images = new
        self.elements += len(functions) * len(images)
        return native.column(functions, images, 8 * data[3] * data[4], self.w1, self.w2, self.w3, *self.pairs)

    previous, code = solver._Hamiltonian.column, convergence.CODE
    try:
        solver._Hamiltonian.column = column
        convergence.CODE = (*code, *FILES)
        yield
    finally:
        solver._Hamiltonian.column = previous
        convergence.CODE = code


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=("convergence", "selection", "refinement", "dissociation"))
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == "selection":
        import basis_selection as task
    elif args.command == "refinement":
        import refinement as task
    elif args.command == "dissociation":
        import dissociation as task
    else:
        task = convergence
    if args.command in ("selection", "refinement"):
        if any(arg == "--bodies" or arg.startswith("--bodies=") for arg in args.args):
            parser.error("3체 전용 명령이므로 --bodies를 생략하세요.")
        args.args.extend(("--bodies", "3"))
    try:
        with accelerated():
            return task.main(args.args)
    except (ImportError, OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
