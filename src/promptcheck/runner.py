"""Run every case several times and count how often it passes."""

from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from .checks import problem_with
from .model import Model, build_request
from .suite import Case, Suite


class CaseResult(BaseModel):
    fingerprint: str
    runs: int
    passed: int
    problems: list[str]
    """What went wrong, once per kind of problem."""


class Results(BaseModel):
    model: str
    cases: dict[str, CaseResult]


def run_suite(suite: Suite, model: Model, workers: int = 8) -> Results:
    """The same prompt can pass once and fail the next time, so one run says little."""
    jobs = [(case, sample) for case in suite.cases for sample in range(suite.repeat)]
    pool = ThreadPoolExecutor(workers)
    try:
        outcomes = list(pool.map(lambda job: _run_once(suite, *job, model), jobs))
    finally:
        # After an error, don't start the calls that are still waiting: they cost money.
        pool.shutdown(cancel_futures=True)

    cases = {}
    for number, case in enumerate(suite.cases):
        own = outcomes[number * suite.repeat : (number + 1) * suite.repeat]
        cases[case.name] = CaseResult(
            fingerprint=case.fingerprint,
            runs=len(own),
            passed=sum(not problems for problems in own),
            problems=list(dict.fromkeys(problem for problems in own for problem in problems)),
        )
    return Results(model=suite.model, cases=cases)


def _run_once(suite: Suite, case: Case, sample: int, model: Model) -> list[str]:
    prompt = suite.prompt_for(case)
    reply = model(build_request(prompt, suite.model, suite.effort), sample)
    if reply.stop_reason != "end_turn":
        return [f"no complete reply ({reply.stop_reason})"]
    problems = (
        problem_with(check, prompt, reply.text, model, suite.model, sample) for check in case.check
    )
    return [problem for problem in problems if problem]
