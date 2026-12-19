"""Aufruf: vdnet [URL …] | vdnet --info | vdnet --update | vdnet --uebernehmen"""
import sys

from . import start, uebernehmen, update


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if "--info" in a:
        print(start.info())
        return 0
    if "--update" in a:
        return update.kommandozeile()
    if "--uebernehmen" in a:
        return uebernehmen.kommandozeile()
    return start.starten([x for x in a if not x.startswith("--")])


if __name__ == "__main__":
    raise SystemExit(main())
