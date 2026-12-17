"""The `reflown` command line.

Implements the user-facing subset of docs/specs/cli.md: `list`, `run`,
`verify`, `target`, `detect-burns`, `fetch` and `bench`. Figure and animation
regeneration are repository tools (tools/), not package commands, because
they write into the repository's docs/ tree.

Exit codes: 0 success, 1 verification failed or search did not converge,
2 usage error or unknown scenario, 3 missing optional dependency or kernel.
"""

import argparse
import sys


def _cmd_list(args):
    from reflown.scenario import available_scenarios, load_named_scenario

    names = available_scenarios()
    if not names:
        print("No scenarios found.")
        return 1
    for key in names:
        scenario = load_named_scenario(key)
        burns = sum(len(body.list_maneuvers) for body in scenario.bodies)
        print(
            f"{key:<16} {scenario.name:<16} epoch {scenario.epoch or '-':<26}"
            f"{len(scenario.bodies)} bodies, {burns} burns, "
            f"{len(scenario.milestones)} milestones"
        )
    return 0


def _cmd_verify(args):
    from reflown import verification
    from reflown.scenario import available_scenarios

    names = args.scenario or available_scenarios()
    if not names:
        print("No scenarios found.", file=sys.stderr)
        return 2

    failed = 0
    for index, name in enumerate(names):
        if index:
            print()
        failed = verification.main(["reflown verify", name]) or failed
    return failed


def _cmd_run(args):
    from reflown.viz import viewer

    return viewer.show(args.scenario, backend=args.backend) or 0


def _cmd_target(args):
    from reflown.targeting import main

    return main(args.args)


def _cmd_detect_burns(args):
    from reflown.detect_maneuvers import main

    return main(args.args)


def _cmd_fetch(args):
    from reflown.fetch import fetch_scenario
    from reflown.scenario import load_named_scenario

    scenario = load_named_scenario(args.scenario)
    print(f"Horizons caches for {scenario.name}:")
    fetch_scenario(
        scenario,
        only=args.only,
        kinds=args.kind,
        output_dir=args.output_dir,
        refresh=args.refresh,
        compare=args.compare,
        timeout=args.timeout,
    )
    return 0


def _cmd_bench(args):
    from reflown.bench import run_benchmark

    return run_benchmark(args.scenario, steps=args.steps, repeats=args.repeats)


def build_parser():
    from reflown import __version__

    parser = argparse.ArgumentParser(
        prog="reflown",
        description=__doc__.splitlines()[0],
    )
    parser.add_argument("--version", action="version", version=f"reflown {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="list the bundled scenarios")
    p.set_defaults(func=_cmd_list)

    p = sub.add_parser("verify", help="milestone and tracking report")
    p.add_argument("scenario", nargs="*", help="default: every scenario")
    p.set_defaults(func=_cmd_verify)

    p = sub.add_parser("run", help="run a scenario with the matplotlib view")
    p.add_argument("scenario", nargs="?", default="chandrayaan2")
    p.add_argument(
        "--backend",
        choices=("auto", "python", "rust"),
        default="auto",
        help="integrator backend (default: auto)",
    )
    p.set_defaults(func=_cmd_run)

    p = sub.add_parser(
        "target",
        help="search a manoeuvre target (needs scipy: pip install 'reflown[targeting]')",
    )
    p.add_argument(
        "args", nargs=argparse.REMAINDER, help="see `reflown target -- --help`"
    )
    p.set_defaults(func=_cmd_target)

    p = sub.add_parser(
        "detect-burns", help="derive burns from the reference ephemeris (online)"
    )
    p.add_argument(
        "args", nargs=argparse.REMAINDER, help="see `reflown detect-burns -- --help`"
    )
    p.set_defaults(func=_cmd_detect_burns)

    p = sub.add_parser("fetch", help="rebuild a scenario's Horizons caches (online)")
    p.add_argument("scenario")
    p.add_argument(
        "--only",
        action="append",
        metavar="CACHE",
        help="restrict to this cache name; repeatable",
    )
    p.add_argument(
        "--kind",
        action="append",
        choices=("initial_state", "trajectory", "maneuvers"),
        help="restrict to this kind of cache; repeatable",
    )
    p.add_argument(
        "--output-dir",
        metavar="DIR",
        help="write elsewhere than the package cache, to compare before replacing",
    )
    p.add_argument(
        "--refresh", action="store_true", help="replace files that already exist"
    )
    p.add_argument(
        "--compare",
        action="store_true",
        help="fetch and report the difference from the existing cache, write nothing",
    )
    p.add_argument("--timeout", type=float, default=120.0, help="per request, seconds")
    p.set_defaults(func=_cmd_fetch)

    p = sub.add_parser("bench", help="Python versus Rust timing")
    p.add_argument("scenario", nargs="?", default="chandrayaan2")
    p.add_argument("--steps", type=int, default=20000)
    p.add_argument("--repeats", type=int, default=3)
    p.set_defaults(func=_cmd_bench)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ImportError as error:
        # Optional dependencies are reported, not dumped as a traceback.
        print(f"Missing dependency: {error}", file=sys.stderr)
        return 3
    except Exception as error:
        from reflown.horizons import HorizonsError
        from reflown.scenario import ScenarioError

        if isinstance(error, ScenarioError):
            print(str(error), file=sys.stderr)
            return 2
        if isinstance(error, HorizonsError):
            # A retrieval that failed, not a programming error -- a traceback
            # would tell the user nothing they can act on.
            print(str(error), file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
