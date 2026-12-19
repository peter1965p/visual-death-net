"""Aufruf: vdnet [URL …] | vdnet --info | vdnet --update"""
import sys

from . import start, update


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if "--info" in a:
        print(start.info())
        return 0
    if "--update" in a:
        return update.kommandozeile()
    return start.starten([x for x in a if not x.startswith("--")])


if __name__ == "__main__":
    raise SystemExit(main())
