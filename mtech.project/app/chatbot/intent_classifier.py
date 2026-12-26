import json
from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline


def load_training_data(path: Path) -> tuple[list[str], list[str]]:
    """Load and validate intent examples from the project JSON dataset."""
    with path.open(encoding="utf-8") as dataset_file:
        data: Any = json.load(dataset_file)

    if not isinstance(data, dict) or not isinstance(data.get("intents"), list):
        raise ValueError("Dataset must contain an 'intents' list.")

    texts: list[str] = []
    labels: list[str] = []
    seen_intents: set[str] = set()

    for intent in data["intents"]:
        if not isinstance(intent, dict):
            raise ValueError("Each intent must be an object.")

        name = intent.get("name")
        examples = intent.get("examples")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each intent must have a non-empty name.")
        if name in seen_intents:
            raise ValueError(f"Duplicate intent name: {name}")
        if not isinstance(examples, list) or not examples:
            raise ValueError(f"Intent '{name}' must have at least one example.")
        if any(not isinstance(example, str) or not example.strip() for example in examples):
            raise ValueError(f"Intent '{name}' contains an empty or invalid example.")

        seen_intents.add(name)
        texts.extend(examples)
        labels.extend([name] * len(examples))

    if len(seen_intents) < 2:
        raise ValueError("Dataset must contain at least two distinct intents.")

    return texts, labels


def create_classifier() -> Pipeline:
    """Create a small, local text classification pipeline."""
    return Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    strip_accents="unicode",
                    ngram_range=(1, 2),
                ),
            ),
            (
                "classifier",
                LogisticRegression(max_iter=1000, random_state=42),
            ),
        ]
    )
