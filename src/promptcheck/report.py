"""Print results as plain text."""

from .compare import Change, Comparison
from .runner import Results


def render(results: Results, comparison: Comparison | None = None) -> str:
    width = max(len(name) for name in results.cases)
    lines = []
    for name, result in results.cases.items():
        line = f"{name:<{width}}  {result.passed}/{result.runs} passed"
        if comparison:
            line += f"  {_describe(comparison.cases[name], result.passed / result.runs)}"
        lines.append(line.rstrip())
        lines += [f"    {problem}" for problem in result.problems]

    passed = sum(result.passed for result in results.cases.values())
    runs = sum(result.runs for result in results.cases.values())
    lines += ["", f"{passed} of {runs} runs passed ({passed / runs:.0%}) with {results.model}"]
    if comparison:
        lines.append(_summary(comparison))
    return "\n".join(lines)


def _describe(change: Change, rate: float) -> str:
    if change.before is None:
        return "new or changed, nothing to compare"
    old_rate = change.before.passed / change.before.runs
    was = f"was {change.before.passed}/{change.before.runs}"
    if change.worse:
        return f"WORSE, {was}"
    if rate < old_rate:
        return f"{was}, could be chance ({change.chance:.0%})"
    return f"better, {was}" if rate > old_rate else ""


def _summary(comparison: Comparison) -> str:
    if not any(change.before for change in comparison.cases.values()):
        return "Nothing could be compared with the baseline."
    if comparison.worse_overall:
        return f"Worse than the baseline: a drop this big has a {comparison.chance:.1%} chance."
    if comparison.worse:
        return "Worse than the baseline in the cases marked WORSE."
    return "No clear drop from the baseline."
