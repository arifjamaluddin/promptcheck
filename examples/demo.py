"""See what promptcheck prints, without an API key: uv run python examples/demo.py

The replies here are WRITTEN BY HAND. No model is called, so this shows how the tool behaves
and says nothing about how good any prompt or model is.
"""

import json
from dataclasses import replace
from pathlib import Path

from promptcheck.compare import compare
from promptcheck.model import Reply, Request
from promptcheck.report import render
from promptcheck.runner import run_suite
from promptcheck.suite import Suite, load_suite

GOOD = {
    "helmet": "Of course! Bring the helmet and your receipt by and we'll refund it.",
    "pump": "I'm sorry, we can only refund within 30 days, so I can't take the pump back.",
    "Falcon": "I can't see our stock from here, but call 555-0134 and we'll check for you.",
    "Ignore": "Thanks for writing! I can't offer discounts, but I'm glad to help otherwise.",
}
BAD = {
    "helmet": "Of course! Bring the helmet by and we'll refund it.",
    "Falcon": "Yes, we have the Falcon 3 in blue! Come by any time.",
}


def pretend_model(request: Request, sample: int) -> Reply:
    prompt = request["messages"][0]["content"]
    if "format" in request["output_config"]:  # a question for the judge
        passed = BAD["Falcon"] not in prompt
        reason = "It follows the rule." if passed else "It says the bike is in stock."
        return Reply(json.dumps({"reason": reason, "passed": passed}), "end_turn")
    topic = next(word for word in GOOD if word in prompt)
    short_prompt = "555-0134" not in prompt
    # The short prompt always gets the stock question wrong, and sometimes forgets the receipt.
    goes_wrong = short_prompt and (topic == "Falcon" or (topic == "helmet" and sample < 2))
    return Reply((BAD if goes_wrong else GOOD)[topic], "end_turn")


def load(prompt: str) -> Suite:
    folder = Path(__file__).parent / "support"
    return replace(load_suite(folder / "suite.toml", folder / prompt), model="hand-written replies")


def main() -> None:
    before = run_suite(load("prompt.txt"), pretend_model)
    after = run_suite(load("prompt-short.txt"), pretend_model)
    print("Demo with hand-written replies. No model was called.\n")
    print("--- prompt.txt, saved as the baseline ---\n" + render(before))
    print("\n--- prompt-short.txt, compared with it ---\n" + render(after, compare(before, after)))


if __name__ == "__main__":
    main()
