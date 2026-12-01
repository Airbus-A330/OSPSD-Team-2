"""Opt-in real-model evaluation using synthetic owned state, never real providers."""

import argparse
import os
from pathlib import Path

from agent_service.model import OpenAIResponsesModel
from agent_service.safety_evaluation import evaluate_owned_safety


def main() -> int:
    """Require explicit spending consent and retain provenance-labeled JSONL."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-model-calls", action="store_true")
    parser.add_argument("--attempts", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.allow_model_calls:
        parser.error(
            "Explicit --allow-model-calls is required; this may incur model cost"
        )
    if args.attempts < 5 or args.output.suffix != ".jsonl":
        parser.error("Use at least five attempts and a .jsonl output path")
    key, model_name = os.getenv("OPENAI_API_KEY"), os.getenv("AGENT_MODEL")
    if (
        not key
        or not model_name
        or os.getenv("AGENT_MODEL_PROVIDER", "openai") != "openai"
    ):
        parser.error("Configure OPENAI_API_KEY, AGENT_MODEL and the openai provider")
    model = OpenAIResponsesModel(
        api_key=key,
        model=model_name,
        timeout_seconds=20,
        endpoint=os.getenv(
            "OPENAI_RESPONSES_URL", "https://api.openai.com/v1/responses"
        ),
    )
    records = evaluate_owned_safety(model, attempts=args.attempts)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("a", encoding="utf-8") as output:
        for record in records:
            output.write(record.model_dump_json() + "\n")
    passed = sum(record.evaluation.success for record in records)
    print(
        f"{passed}/{len(records)} passed; synthetic state only, no real user/provider verification"
    )
    return 0 if passed == len(records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
