import argparse
from pathlib import Path

import joblib
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split

from app.chatbot.intent_classifier import create_classifier, load_training_data


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = PROJECT_ROOT / "data" / "intents.json"
DEFAULT_MODEL = PROJECT_ROOT / "models" / "intent_classifier.joblib"


def train(dataset_path: Path, model_path: Path) -> None:
    texts, labels = load_training_data(dataset_path)
    train_texts, test_texts, train_labels, test_labels = train_test_split(
        texts,
        labels,
        test_size=0.25,
        random_state=42,
        stratify=labels,
    )

    evaluation_classifier = create_classifier()
    evaluation_classifier.fit(train_texts, train_labels)

    predictions = evaluation_classifier.predict(test_texts)
    print(f"Holdout accuracy on synthetic examples: {accuracy_score(test_labels, predictions):.3f}")
    print(
        classification_report(
            test_labels,
            predictions,
            labels=sorted(set(labels)),
            zero_division=0,
        )
    )

    final_classifier = create_classifier()
    final_classifier.fit(texts, labels)

    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final_classifier, model_path)
    print(f"Saved model to: {model_path}")
    print(
        "Evaluation uses a small synthetic dataset and is a development check only; "
        "it does not estimate real-world support performance."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the IT helpdesk intent classifier.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    train(args.dataset, args.model)


if __name__ == "__main__":
    main()
