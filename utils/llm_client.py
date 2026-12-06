"""Thin wrapper around the OpenAI API so the LLM provider can be swapped in one place."""
import json
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
_client = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set. Copy .env.example to .env and add your key.")
        _client = OpenAI()
    return _client


def _model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def chat_json(system: str, user: str) -> dict:
    """Ask the model for a JSON object and parse it."""
    resp = _get_client().chat.completions.create(
        model=_model(),
        temperature=0,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return json.loads(resp.choices[0].message.content)


def chat_text(system: str, user: str) -> str:
    resp = _get_client().chat.completions.create(
        model=_model(),
        temperature=0.2,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
    )
    return resp.choices[0].message.content.strip()
