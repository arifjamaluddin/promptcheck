"""Calls to Claude, with a cache on disk."""

import hashlib
import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import anthropic


@dataclass(frozen=True)
class Reply:
    text: str
    stop_reason: str


Request = dict[str, Any]
Model = Callable[[Request, int], Reply]
"""Takes a request and a sample number. The number tells repeats of one request apart."""


def build_request(prompt: str, model: str, effort: str, schema: dict | None = None) -> Request:
    config: dict[str, Any] = {"effort": effort}
    if schema:
        config["format"] = {"type": "json_schema", "schema": schema}
    return {
        "model": model,
        "max_tokens": 16_000,
        "output_config": config,
        "messages": [{"role": "user", "content": prompt}],
    }


def claude(client: anthropic.Anthropic | None = None) -> Model:
    client = client or anthropic.Anthropic()
    if not (client.api_key or client.auth_token or client.credentials):
        raise ValueError("no API key found; set ANTHROPIC_API_KEY")

    def call(request: Request, sample: int) -> Reply:
        # A refusal is a result worth seeing in a test, so there is no fallback to another model:
        # that would quietly score a model the suite didn't name.
        message = client.messages.create(**request)
        text = "".join(block.text for block in message.content if block.type == "text")
        return Reply(text, message.stop_reason or "unknown")

    return call


def cached(model: Model, folder: Path) -> Model:
    """Reuse replies to requests already made, so changing only a check costs nothing."""

    def call(request: Request, sample: int) -> Reply:
        key = json.dumps([request, sample], sort_keys=True).encode()
        file = folder / f"{hashlib.sha256(key).hexdigest()}.json"
        if file.exists():
            return Reply(**json.loads(file.read_text("utf-8")))
        reply = model(request, sample)
        write_atomically(file, json.dumps(asdict(reply)))
        return reply

    return call


def write_atomically(file: Path, text: str) -> None:
    """Write to a second file and rename it, so stopping halfway never leaves a broken file."""
    file.parent.mkdir(parents=True, exist_ok=True)
    draft = file.with_suffix(f".{os.getpid()}.tmp")
    draft.write_text(text, "utf-8")
    draft.replace(file)
