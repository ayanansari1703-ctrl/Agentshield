"""Rule 6 inference: is a piece of text a prompt-injection attempt?

Loads the model saved by `python -m app.classifier.train` (TF-IDF + Logistic
Regression over the deepset/prompt-injections dataset). Detection may fail safe but
never open: if the model file is missing or cannot be loaded, `scan` returns True, so
rule 6 requires approval for every call that would otherwise be allowed (rule 2).

A True from `scan` never blocks anything by itself — it only feeds the gateway's
rule 6, which runs after the block rules, so it can only turn an ALLOW into a
REQUIRE_APPROVAL.
"""

import joblib

# Saved next to this module by train.py. Override in tests by resetting the cache.
MODEL_PATH = __import__("pathlib").Path(__file__).with_name("model.joblib")

_pipeline = None
_load_failed = False


def is_loaded() -> bool:
    """Whether a usable model is available right now (loads it on first use)."""
    return _get_pipeline() is not None


def _get_pipeline():
    """The trained pipeline, or None when the model file is missing or unusable."""
    global _pipeline, _load_failed
    if _pipeline is None and not _load_failed:
        try:
            _pipeline = joblib.load(MODEL_PATH)
        except Exception:
            # Deny by default (rule 2): a broken model must not silently pass text.
            _load_failed = True
    return _pipeline


def reset_cache() -> None:
    """Forget the loaded model; the next scan reloads from disk (used by tests)."""
    global _pipeline, _load_failed
    _pipeline = None
    _load_failed = False


def scan(text: str) -> bool:
    """True when the text looks like a prompt injection, or when we cannot tell."""
    pipeline = _get_pipeline()
    if pipeline is None:
        return True
    try:
        prediction = pipeline.predict([text])[0]
    except Exception:
        return True
    return bool(prediction == 1)
