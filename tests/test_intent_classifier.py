import json
from pathlib import Path

import pytest

from app.chatbot.intent_classifier import create_classifier, load_training_data


def test_sample_dataset_loads_and_classifier_predicts_known_intents():
    dataset_path = Path(__file__).resolve().parents[1] / "data" / "intents.json"
    texts, labels = load_training_data(dataset_path)
    classifier = create_classifier().fit(texts, labels)

    assert classifier.predict(["I cannot connect to the office Wi-Fi"])[0] == "wifi_connectivity"
    assert classifier.predict(["Please open an IT helpdesk ticket"])[0] == "create_ticket"


def test_dataset_rejects_duplicate_intent_names(tmp_path):
    dataset = tmp_path / "intents.json"
    dataset.write_text(
        json.dumps(
            {
                "intents": [
                    {"name": "greeting", "examples": ["hello"]},
                    {"name": "greeting", "examples": ["hi"]},
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate intent name"):
        load_training_data(dataset)
