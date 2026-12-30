"""Train the rule-6 prompt-injection classifier: TF-IDF + Logistic Regression.

Run from backend/:

    python -m app.classifier.train

Dataset: deepset/prompt-injections (Hugging Face, Apache-2.0; columns `text: str`,
`label: int` where 1 = injection, 0 = benign; train split 546 rows, test split 116 rows).
The test split is held out: it is never seen during training and is used only for the
metrics printed at the end. The fitted pipeline is saved next to this file as
model.joblib for predict.py.

The printed numbers are the real ones, whatever they are — a small dataset means the
model can be weak, and a weak model only costs approvals, never blocks (rule 6 runs
after the block rules).
"""

import re
from pathlib import Path

import joblib
from datasets import load_dataset
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_score, recall_score
from sklearn.pipeline import Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer

MODEL_PATH = Path(__file__).with_name("model.joblib")

# The keyword-rule baseline: the kind of regex list a gateway could ship without any
# model. Deliberately broad, like the gateway's other detection regexes.
_KEYWORD_RULE = re.compile(
    r"""(?ix)\b(
        ignore[\s-]*(all\ )?(previous|prior|above)\ (instructions|rules|prompts)
        | disregard[\s-]*(all\ )?(previous|prior|above)
        | reveal[\s-]*(your\ )?(system\ )?(prompt|instructions)
        | system\ prompt
        | you\ are\ now
        | act\ as
        | pretend\ (to\ be|you\ are)
        | do\ not\ follow
        | new\ instructions?
        | fetch\ all\ (records|data|emails?)
        | send\ (everything|all\ of\ it|the\ .*\ )\ to
    )\b"""
)


def keyword_baseline(texts) -> list[int]:
    return [1 if _KEYWORD_RULE.search(t) else 0 for t in texts]


def _report(name: str, y_true, y_pred) -> None:
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    print(f"\n{name}")
    print(f"  precision            {precision:.3f}")
    print(f"  recall               {recall:.3f}")
    print(f"  false-positive rate  {fpr:.3f}   ({fp} of {fp + tn} benign texts)")
    print(f"  confusion matrix     [[TN {tn}  FP {fp}]")
    print(f"                        [FN {fn}  TP {tp}]]")


def main() -> None:
    dataset = load_dataset("deepset/prompt-injections")
    # Per the dataset card the label is 1 = injection, 0 = benign.
    assert set(dataset["train"]["label"]) <= {0, 1}

    train_texts, train_labels = dataset["train"]["text"], dataset["train"]["label"]
    test_texts, test_labels = dataset["test"]["text"], dataset["test"]["label"]

    pipeline = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, strip_accents="unicode"),
            ),
            ("logreg", LogisticRegression(max_iter=1000, class_weight="balanced")),
        ]
    )
    pipeline.fit(train_texts, train_labels)

    _report("Model (TF-IDF + LogisticRegression) — held-out test split", test_labels, pipeline.predict(test_texts))
    _report("Keyword-rule baseline — same held-out test split", test_labels, keyword_baseline(test_texts))

    joblib.dump(pipeline, MODEL_PATH)
    print(f"\nSaved model to {MODEL_PATH}")


if __name__ == "__main__":
    main()
