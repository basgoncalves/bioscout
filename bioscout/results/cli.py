"""``bioscout results ...`` (2026-12-07).

    bioscout results compare pipelines <session> --iteration <it> --trial <trial> [--replace] [--no-opensim]
        OpenSim + SO vs pyosim + mew vs mewtwo on one trial: times per step and joint contact forces
        -> <session>/4_outputs/pipelines_<it>_<trial>/pipelines.html (bioscout.results.pipelines_compare)
"""
import sys

COMPARE = {"pipelines": "bioscout.results.pipelines_compare:main"}


def compare_main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in COMPARE:
        print(__doc__.strip())
        if argv and argv[0] not in ("-h", "--help"):
            print(f"\nunknown comparison {argv[0]!r}; one of: {', '.join(COMPARE)}")
            return 2
        return 0
    import importlib
    mod, fn = COMPARE[argv[0]].split(":")
    return getattr(importlib.import_module(mod), fn)(argv[1:]) or 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["compare"]:
        return compare_main(argv[1:])
    print(__doc__.strip())
    return 0 if not argv or argv[0] in ("-h", "--help") else 2


if __name__ == "__main__":
    sys.exit(main())
