"""Register already installed, local-only workstation providers. No automatic downloads."""

from __future__ import annotations
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desk import providers
from desk.core import Problem, encode, require


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lab", required=True, type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--enable", nargs="+", choices=sorted(providers.SUPPORTED), required=True
    )
    args = p.parse_args()
    home = args.lab.resolve(strict=True)
    require(not args.output.exists(), "Use a new private manifest name.")
    items = {}
    for kind in args.enable:
        if kind in providers.SPATIAL:
            item = providers.spatial(home, kind)
        else:
            from desk.local_models import provision

            item = provision(home, kind)
        items[kind] = item
        print(kind, item["identity"], item["reference"])
    with args.output.open("x", encoding="utf8") as f:
        f.write(encode(dict(schema=1, providers=items)))


if __name__ == "__main__":
    try:
        main()
    except Problem as exc:
        sys.exit(str(exc))
