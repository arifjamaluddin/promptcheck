import json
import runpy
from pathlib import Path

import pytest

from promptcheck.checks import JudgeError, problem_with
from promptcheck.cli import main
from promptcheck.compare import chance_of_drop, compare
from promptcheck.model import Reply, cached
from promptcheck.runner import CaseResult, Results, run_suite
from promptcheck.suite import Check, load_suite

SUITE = """
prompt = "prompt.txt"
repeat = 6
[[case]]
name = "greets"
input = { who = "Ana" }
check = [{ contains = "hello" }]
"""


@pytest.fixture
def suite_file(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "prompt.txt").write_text("Say hello to {{ who }}")
    (tmp_path / "suite.toml").write_text(SUITE)
    return tmp_path / "suite.toml"


def always(text: str, stop_reason: str = "end_turn"):
    return lambda request, sample: Reply(text, stop_reason)


def result(passed: int, runs: int = 5, fingerprint: str = "x") -> CaseResult:
    return CaseResult(fingerprint=fingerprint, runs=runs, passed=passed, problems=[])


def results(**cases: CaseResult) -> Results:
    return Results(model="m", cases=cases)


# Checks


@pytest.mark.parametrize(
    ("check", "good", "bad"),
    [
        ({"contains": "Refund"}, "a refund", "no"),
        ({"not_contains": "sorry"}, "ok", "So Sorry"),
        ({"matches": r"^\d+$"}, "42", "42 apples"),
        ({"max_words": 2}, "two words", "now three words"),
    ],
)
def test_simple_checks(check, good, bad):
    def run(reply):
        return problem_with(Check(**check), "p", reply, always("unused"), "m", 0)

    assert run(good) is None
    assert run(bad)


def test_judge_passes_on_its_reason():
    judge = always(json.dumps({"reason": "Too rude.", "passed": False}))
    assert problem_with(Check(judge="Is kind"), "p", "r", judge, "m", 0) == "judge: Too rude."


def test_a_judge_without_a_verdict_is_an_error_not_a_failed_reply():
    with pytest.raises(JudgeError):
        problem_with(Check(judge="Is kind"), "p", "r", always("", "refusal"), "m", 0)


# Suites


def test_fills_in_the_prompt(suite_file: Path):
    suite = load_suite(suite_file)
    assert suite.prompt_for(suite.cases[0]) == "Say hello to Ana"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("who =", "whom =", "no input for who"),
        ("contains", "contians", "contians"),
        ('contains = "hello"', "", "exactly one rule"),
        ('contains = "hello"', 'matches = "("', "not a valid pattern"),
    ],
)
def test_mistakes_in_a_suite_are_explained(suite_file: Path, old, new, message, capsys):
    suite_file.write_text(SUITE.replace(old, new))
    assert main([str(suite_file)], always("hello")) == 2
    assert message in capsys.readouterr().err


# Running


def test_counts_passes_over_repeats(suite_file: Path):
    def model(request, sample):
        return Reply("hello" if sample % 2 else "bye", "end_turn")

    case = run_suite(load_suite(suite_file), model).cases["greets"]
    assert (case.passed, case.runs, case.problems) == (3, 6, ["doesn't contain 'hello'"])


def test_a_cut_off_reply_fails_even_if_its_text_would_pass(suite_file: Path):
    case = run_suite(load_suite(suite_file), always("hello", "max_tokens")).cases["greets"]
    assert case.passed == 0


def test_cache_keeps_repeats_apart_and_asks_once_each(tmp_path: Path):
    calls = []

    def model(request, sample):
        calls.append(sample)
        return Reply(f"reply {sample}", "end_turn")

    ask = cached(model, tmp_path / "cache")
    assert [ask({"a": 1}, n).text for n in (0, 1, 0, 1)] == ["reply 0", "reply 1"] * 2
    assert calls == [0, 1]
    ask({"a": 2}, 0)
    assert calls == [0, 1, 0]


# Comparing


def test_chance_matches_known_values():
    # Checked by hand: 5/5 to 0/5 is 1 arrangement out of C(10, 5) = 252.
    assert chance_of_drop(5, 5, 0, 5) == pytest.approx(1 / 252)
    # 5/5 to 4/5: with a single failure, it lands in the new runs half of the time.
    assert chance_of_drop(5, 5, 4, 5) == pytest.approx(0.5)
    assert chance_of_drop(3, 5, 5, 5) == pytest.approx(1.0)
    assert chance_of_drop(0, 0, 0, 0) == 1.0


def test_one_unlucky_run_is_not_a_regression():
    assert not compare(results(a=result(5)), results(a=result(4))).worse


def test_a_case_that_breaks_is_a_regression():
    change = compare(results(a=result(5), b=result(5)), results(a=result(0), b=result(5)))
    assert change.cases["a"].worse and not change.cases["b"].worse


def test_small_drops_in_many_cases_add_up():
    before = results(**{f"c{n}": result(5) for n in range(8)})
    after = results(**{f"c{n}": result(4) for n in range(8)})
    change = compare(before, after)
    assert change.worse_overall and not any(case.worse for case in change.cases.values())


def test_an_edited_case_is_not_compared_with_its_old_score():
    change = compare(results(a=result(5)), results(a=result(0, fingerprint="edited")))
    assert change.cases["a"].before is None and not change.worse


# The whole command


def test_save_then_compare(suite_file: Path, capsys):
    base = str(suite_file.parent / "base.json")
    assert main([str(suite_file), "--save", base], always("hello")) == 0
    # The cache still has the good replies, so ask again to see the change.
    assert main([str(suite_file), "--baseline", base, "--fresh"], always("bye")) == 1
    assert "WORSE, was 6/6" in capsys.readouterr().out


def test_a_missing_key_is_explained(suite_file: Path, monkeypatch, capsys):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(suite_file.parent))  # ignore a saved sign-in
    assert main([str(suite_file)]) == 2
    assert "set ANTHROPIC_API_KEY" in capsys.readouterr().err


def test_a_missing_baseline_fails_before_any_call(suite_file: Path):
    def model(request, sample):
        raise AssertionError("should not be called")

    assert main([str(suite_file), "--baseline", "nope.json"], model) == 2


def test_the_demo_runs(capsys):
    demo = Path(__file__).parent.parent / "examples/demo.py"
    runpy.run_path(str(demo), run_name="__main__")
    assert "0/5 passed  WORSE, was 5/5" in capsys.readouterr().out
