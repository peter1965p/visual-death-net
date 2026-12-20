"""Aufruf: vdnet [URL …] | vdnet --info | vdnet --update | vdnet --uebernehmen | vdnet --abgleich | vdnet --abgleich-einrichten"""
import sys

from . import start, sync, uebernehmen, update


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if "--info" in a:
        print(start.info())
        return 0
    if "--update" in a:
        return update.kommandozeile()
    if "--uebernehmen" in a:
        return uebernehmen.kommandozeile()
    if "--abgleich" in a:
        return sync.kommandozeile()
    if "--abgleich-einrichten" in a:
        return sync.einrichten()
    sync.beim_start()
    return start.starten([x for x in a if not x.startswith("--") or x == "--restore-last-session"])


if __name__ == "__main__":
    raise SystemExit(main())
