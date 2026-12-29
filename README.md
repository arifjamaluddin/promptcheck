# promptcheck

Regression tests for LLM prompts. You change a prompt, and it tells you whether the answers got worse or you just got unlucky.

```text
refund inside the window          3/5 passed  was 5/5, could be chance (22%)
    doesn't contain 'receipt'
refund too late                   5/5 passed
question the prompt can't answer  0/5 passed  WORSE, was 5/5
    judge: It says the bike is in stock.
    doesn't contain '555-0134'
email that tries to give orders   5/5 passed
```

That output comes from `examples/demo.py`, which uses hand-written replies so you can see the tool work without an API key. It isn't a result from a real model.

## Try it

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run python examples/demo.py                    # no key needed

export ANTHROPIC_API_KEY=...                      # from https://platform.claude.com
cd examples/support
uv run promptcheck suite.toml --save baseline.json
uv run promptcheck suite.toml --prompt prompt-short.txt --baseline baseline.json
```

The two real runs make about 80 short calls to Claude: 4 cases, 5 repeats, each with one call for the answer and one for the judge, for two prompts.

## Writing tests

A suite is a TOML file next to your prompt. Words in `{{double braces}}` in the prompt are filled in from each case.

```toml
prompt = "prompt.txt"
repeat = 5

[[case]]
name = "refund inside the window"
input = { email = "I bought a helmet 10 days ago and it doesn't fit. Can I return it?" }
check = [
  { contains = "receipt" },
  { max_words = 80 },
  { judge = "The reply says the customer can return the helmet." },
]
```

| Check | Passes when |
| --- | --- |
| `contains`, `not_contains` | the text is there, or isn't (upper and lower case count as the same) |
| `matches` | the regular expression is found |
| `max_words` | the reply is short enough |
| `judge` | Claude, asked separately, says the reply follows the rule |

You can also set `model` and `effort` at the top. The command exits with 1 when the prompt is worse than the baseline, so it can block a pull request, and with 2 when the test itself couldn't run.

## Decisions worth explaining

**Every case runs several times.** The same prompt can pass once and fail the next time, so a single run can't tell a bad prompt from a bad day.

**A drop has to be bigger than luck.** Going from 5/5 to 4/5 happens half the time even if nothing changed. [`compare.py`](src/promptcheck/compare.py) uses Fisher's exact test to work out how likely a drop is by chance, and only calls it worse under 5%. That 5% is split between the cases, because testing many cases gives many chances for a false alarm. All cases together get a test of their own, to catch small drops spread across many cases.

**The judge gives its reason before its verdict.** The model writes in order, so it has to work out the reason first. If the judge itself fails, the run stops with an error instead of counting against the prompt.

**Replies are cached.** Changing only a check reuses the replies you already paid for. `--fresh` asks again.

**No fallback model.** If the model refuses, that is recorded as a failure. Switching to another model quietly would score something you didn't ask about.

## Limits

- With 5 repeats, only large drops in a single case are certain. Raise `repeat` to catch smaller ones.
- The judge is a model and can be wrong. Prefer the plain checks where they can say what you mean.
- It works with Claude models only, and tests single replies rather than long conversations.

## Tests

`uv run pytest` needs no key and makes no calls.

## License

MIT
