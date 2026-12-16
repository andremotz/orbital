"""The `orbital` command line.

Implements the user-facing subset of docs/specs/cli.md: `list`, `run`,
`verify`, `target`, `detect-burns` and `bench`. Figure and animation
regeneration are repository tools (tools/), not package commands, because
they write into the repository's docs/ tree.

Exit codes: 0 success, 1 verification failed or search did not converge,
2 usage error or unknown scenario, 3 missing optional dependency or kernel.
"""

import argparse
import sys


def _cmd_list(args):
    from orbital.scenario import available_scenarios, load_named_scenario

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
    from orbital import verification
    from orbital.scenario import available_scenarios

    names = args.scenario or available_scenarios()
    if not names:
        print("No scenarios found.", file=sys.stderr)
        return 2

    failed = 0
    for index, name in enumerate(names):
        if index:
            print()
        failed = verification.main(["orbital verify", name]) or failed
    return failed


def _cmd_run(args):
    from orbital.viz import viewer

    return viewer.show(args.scenario, backend=args.backend) or 0


def _cmd_target(args):
    from orbital.targeting import main

    return main(args.args)


def _cmd_detect_burns(args):
    from orbital.detect_maneuvers import main

    return main(args.args)


def _cmd_bench(args):
    from orbital.bench import run_benchmark

    return run_benchmark(args.scenario, steps=args.steps, repeats=args.repeats)


def build_parser():
    from orbital import __version__

    parser = argparse.ArgumentParser(
        prog="orbital",
        description=__doc__.splitlines()[0],
    )
    parser.add_argument("--version", action="version", version=f"orbital {__version__}")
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
        help="search a manoeuvre target (needs scipy: pip install 'orbital[targeting]')",
    )
    p.add_argument(
        "args", nargs=argparse.REMAINDER, help="see `orbital target -- --help`"
    )
    p.set_defaults(func=_cmd_target)

    p = sub.add_parser(
        "detect-burns", help="derive burns from the reference ephemeris (online)"
    )
    p.add_argument(
        "args", nargs=argparse.REMAINDER, help="see `orbital detect-burns -- --help`"
    )
    p.set_defaults(func=_cmd_detect_burns)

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
        from orbital.scenario import ScenarioError

        if isinstance(error, ScenarioError):
            print(str(error), file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
