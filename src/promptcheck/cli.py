"""The promptcheck command.

Exit codes: 0 when fine, 1 when worse than the baseline, 2 when the check itself couldn't run.
"""

import argparse
import sys
from pathlib import Path

import anthropic
from pydantic import ValidationError

from .checks import JudgeError
from .compare import compare
from .model import Model, cached, claude, write_atomically
from .report import render
from .runner import Results, run_suite
from .suite import load_suite

CACHE = Path(".promptcheck/cache")


def main(argv: list[str] | None = None, model: Model | None = None) -> int:
    parser = argparse.ArgumentParser(prog="promptcheck", description="Regression tests for prompts")
    parser.add_argument("suite", type=Path, help="the TOML file that lists the cases")
    parser.add_argument("--prompt", type=Path, help="use this prompt file instead of the suite's")
    parser.add_argument("--save", type=Path, metavar="FILE", help="save the results as a baseline")
    parser.add_argument("--baseline", type=Path, metavar="FILE", help="compare with saved results")
    parser.add_argument("--fresh", action="store_true", help="ask again instead of using the cache")
    args = parser.parse_args(argv)

    try:
        suite = load_suite(args.suite, args.prompt)
        # Read the baseline first: a bad file should fail before any paid calls.
        baseline = (
            Results.model_validate_json(args.baseline.read_text("utf-8")) if args.baseline else None
        )
        model = model or claude()
        results = run_suite(suite, model if args.fresh else cached(model, CACHE))
    except (OSError, ValueError, ValidationError, JudgeError) as error:
        return _fail(str(error))
    except anthropic.AuthenticationError:
        return _fail("the API key was rejected; check ANTHROPIC_API_KEY")
    except anthropic.RateLimitError:
        return _fail("rate limited; wait a minute and run it again (finished replies are cached)")
    except anthropic.APIStatusError as error:
        return _fail(f"the API returned an error ({error.status_code}): {error.message}")
    except anthropic.APIConnectionError:
        return _fail("couldn't reach the API; check your connection")

    comparison = compare(baseline, results) if baseline else None
    print(render(results, comparison))
    if args.save:
        write_atomically(args.save, results.model_dump_json(indent=2) + "\n")
        print(f"Saved to {args.save}")
    return 1 if comparison and comparison.worse else 0


def _fail(message: str) -> int:
    print(f"promptcheck: {message}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
