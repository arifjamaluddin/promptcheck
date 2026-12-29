"""Tell a real drop in quality from bad luck."""

from dataclasses import dataclass
from math import comb

from .runner import CaseResult, Results

ALPHA = 0.05


@dataclass(frozen=True)
class Change:
    before: CaseResult | None
    """None when there is no fair comparison: the case is new, or its input or checks changed."""
    chance: float
    """How likely a drop this big is if the prompt didn't really get worse."""
    worse: bool


@dataclass(frozen=True)
class Comparison:
    cases: dict[str, Change]
    chance: float
    worse_overall: bool

    @property
    def worse(self) -> bool:
        return self.worse_overall or any(change.worse for change in self.cases.values())


def compare(before: Results, after: Results) -> Comparison:
    pairs = {}
    for name, result in after.cases.items():
        old = before.cases.get(name)
        pairs[name] = (old if old and old.fingerprint == result.fingerprint else None, result)
    comparable = [(old, new) for old, new in pairs.values() if old]

    # Testing 20 cases at 5% each would raise about one false alarm per run, so split the 5%.
    limit = ALPHA / max(1, len(comparable))
    cases = {}
    for name, (old, new) in pairs.items():
        chance = chance_of_drop(old.passed, old.runs, new.passed, new.runs) if old else 1.0
        cases[name] = Change(old, chance, worse=chance < limit)

    # Small drops in many cases can matter too, even when no single case is clear by itself.
    overall = chance_of_drop(
        sum(old.passed for old, _ in comparable),
        sum(old.runs for old, _ in comparable),
        sum(new.passed for _, new in comparable),
        sum(new.runs for _, new in comparable),
    )
    return Comparison(cases, overall, worse_overall=overall < ALPHA)


def chance_of_drop(passed_before: int, before: int, passed_after: int, after: int) -> float:
    """Fisher's exact test, one-sided.

    Say the prompt change made no difference. Then the passes are spread at random over all the
    runs, old and new. This is the chance that the new runs get this few passes, or fewer.
    """
    passes = passed_before + passed_after
    ways = sum(
        comb(after, k) * comb(before, passes - k)
        for k in range(max(0, passes - before), passed_after + 1)
    )
    return ways / comb(before + after, passes)
