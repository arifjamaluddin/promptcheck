"""Load a test suite from a TOML file."""

import hashlib
import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def _valid_regex(pattern: str) -> str:
    try:
        re.compile(pattern)
    except re.error as error:
        raise ValueError(f"not a valid pattern: {error}") from error
    return pattern


class Check(BaseModel):
    """One rule about a reply. Exactly one field is set."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    contains: str | None = None
    not_contains: str | None = None
    matches: Annotated[str, AfterValidator(_valid_regex)] | None = None
    max_words: Annotated[int, Field(gt=0)] | None = None
    judge: str | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "Check":
        if len(self.model_fields_set) != 1:
            raise ValueError("a check needs exactly one rule, such as { contains = 'refund' }")
        return self


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    input: dict[str, str]
    check: Annotated[list[Check], Field(min_length=1)]

    @property
    def fingerprint(self) -> str:
        """Changes with the input or the checks, because old scores then stop being comparable."""
        content = self.model_dump(exclude={"name"}, exclude_unset=True)
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:16]


class _SuiteFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str
    model: str = "claude-opus-5-6"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    repeat: Annotated[int, Field(gt=0)] = 5
    case: Annotated[list[Case], Field(min_length=1)]


@dataclass(frozen=True)
class Suite:
    template: str
    model: str
    effort: str
    repeat: int
    cases: list[Case]

    def prompt_for(self, case: Case) -> str:
        return PLACEHOLDER.sub(lambda match: case.input[match[1]], self.template)


def load_suite(path: Path, prompt: Path | None = None) -> Suite:
    """`prompt` replaces the prompt file named in the suite, to try out another version."""
    file = _SuiteFile.model_validate(tomllib.loads(path.read_text("utf-8")))
    template = (prompt or path.parent / file.prompt).read_text("utf-8")

    names = [case.name for case in file.case]
    if repeated := {name for name in names if names.count(name) > 1}:
        raise ValueError(f"case names must be unique: {', '.join(sorted(repeated))}")
    wanted = set(PLACEHOLDER.findall(template))
    for case in file.case:
        if missing := wanted - case.input.keys():
            raise ValueError(f"case {case.name!r} has no input for {', '.join(sorted(missing))}")
    return Suite(template, file.model, file.effort, file.repeat, file.case)
