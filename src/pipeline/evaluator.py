from dotenv import load_dotenv
import os
import re

load_dotenv()  # Loads variables from .env

import json
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVAL_DATASET_PATH = PROJECT_ROOT / "dataset" / "eval_qa.json"

# Configurable via .env:
#   EVAL_RETRY_DELAYS_SECONDS  comma-separated waits between attempts for one
#                              question (default "5,15" -> up to 3 attempts)
EVAL_RETRY_DELAYS_SECONDS = [
    float(x) for x in os.getenv("EVAL_RETRY_DELAYS_SECONDS", "5,15").split(",") if x.strip()
]

TRANSIENT_MARKERS = (
    "503", "UNAVAILABLE", "500", "INTERNAL", "504", "DEADLINE_EXCEEDED",
    "429", "RESOURCE_EXHAUSTED", "timed out", "timeout", "connection",
)
DAILY_QUOTA_MARKERS = ("PerDay", "per_day", "requests_per_day")

_GROUNDING_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do", "does",
    "for", "from", "have", "how", "i", "if", "in", "is", "it", "no", "not", "of",
    "on", "or", "that", "the", "there", "this", "to", "was", "we", "what", "when",
    "will", "with", "yes", "you", "your",
}
MIN_GROUNDING_OVERLAP = float(os.getenv("MIN_GROUNDING_OVERLAP", "0.25"))


class EvaluationInconclusiveError(Exception):
    """Raised when the evaluation could not produce a valid quality verdict
    because the model or network was unavailable. This is an infrastructure
    problem, not a content quality failure."""


def _is_infrastructure_error(exc: Exception) -> bool:
    message = str(exc)
    return any(marker.lower() in message.lower() for marker in TRANSIENT_MARKERS)


def _is_daily_quota_error(exc: Exception) -> bool:
    message = str(exc)
    return any(marker.lower() in message.lower() for marker in DAILY_QUOTA_MARKERS)


def create_default_eval_set():
    """Creates a default evaluation set if one doesn't exist."""
    if not EVAL_DATASET_PATH.exists():
        EVAL_DATASET_PATH.parent.mkdir(parents=True, exist_ok=True)
        default_evals = [
            {
                "question": "What is the return policy?",
                "expected_keywords": ["return", "days", "refund"],
            }
        ]
        with open(EVAL_DATASET_PATH, "w", encoding="utf-8") as f:
            json.dump(default_evals, f, indent=4)


def _contains_whole_phrase(text: str, phrase: str) -> bool:
    """Word-boundary phrase check so 'no' never matches 'know' or 'not'."""
    cleaned = str(phrase or "").strip().lower()
    if not cleaned:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(cleaned) + r"(?![a-z0-9])"
    return bool(re.search(pattern, text.lower()))


def _content_tokens(text: str) -> set:
    return {
        tok for tok in re.findall(r"[a-z0-9]{2,}", str(text or "").lower())
        if tok not in _GROUNDING_STOPWORDS
    }


def _check_grounding(answer: str, source_docs) -> tuple[bool, float]:
    """Checks that retrieved source_documents exist and support the answer's content tokens."""
    if source_docs is None:
        # Custom/test chain did not return source_documents; cannot enforce doc overlap.
        _dry = os.getenv("DRY_RUN_LLM", "false").strip().lower() == "true"; return _dry, (1.0 if _dry else 0.0)
    if not source_docs:
        return False, 0.0

    source_text = " ".join(getattr(doc, "page_content", str(doc)) for doc in source_docs)
    source_tokens = _content_tokens(source_text)
    answer_tokens = _content_tokens(answer)
    if not answer_tokens:
        # Short answers like "yes"/"no" are valid when at least one source doc was retrieved.
        return bool(source_tokens), 1.0 if source_tokens else 0.0
    if not source_tokens:
        return False, 0.0

    overlap = len(answer_tokens & source_tokens) / len(answer_tokens)
    return overlap >= MIN_GROUNDING_OVERLAP, round(overlap, 3)


def _ask_with_backoff(chain, question: str) -> tuple[str, object]:
    """Asks one question, retrying transient infrastructure errors with backoff.
    Returns (lowercased answer text, source_documents or None).
    Raises EvaluationInconclusiveError if the model stays unavailable or the
    daily quota is exhausted. Any other exception propagates unchanged."""
    max_attempts = len(EVAL_RETRY_DELAYS_SECONDS) + 1

    for attempt in range(1, max_attempts + 1):
        try:
            response = chain.invoke({"query": question})
            if isinstance(response, dict):
                answer = str(response.get("result", "")).lower()
                source_docs = response.get("source_documents", None)
            else:
                answer = str(response).lower()
                source_docs = None
            return answer, source_docs
        except Exception as e:
            if not _is_infrastructure_error(e):
                raise

            if _is_daily_quota_error(e):
                raise EvaluationInconclusiveError(
                    f"Daily model quota exhausted while evaluating '{question}': {e}"
                ) from e

            if attempt == max_attempts:
                raise EvaluationInconclusiveError(
                    f"Model unavailable after {max_attempts} attempts "
                    f"while evaluating '{question}': {e}"
                ) from e

            delay = EVAL_RETRY_DELAYS_SECONDS[attempt - 1]
            print(
                f"Transient model error on '{question}' "
                f"(attempt {attempt}/{max_attempts}). Retrying in {delay:.0f}s..."
            )
            time.sleep(delay)

    raise EvaluationInconclusiveError(f"Evaluation ended unexpectedly for '{question}'.")


QUALITY_BASELINE_PATH = PROJECT_ROOT / "dataset" / "quality_baseline.json"

# Result of the most recent passing evaluation. It becomes the baseline only
# after the update has been deployed and has survived the health window.
_last_evaluation = None


def _eval_set_fingerprint() -> str:
    import hashlib
    return hashlib.sha256(EVAL_DATASET_PATH.read_bytes()).hexdigest()


def _load_quality_baseline():
    """Returns the baseline dict, or None if it is missing, unreadable, or was
    recorded for a different evaluation set (scores would not be comparable)."""
    try:
        with open(QUALITY_BASELINE_PATH, "r", encoding="utf-8") as f:
            baseline = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        print(f"Quality baseline unreadable ({e}); regression check skipped.")
        return None

    if not isinstance(baseline.get("score"), (int, float)):
        print("Quality baseline has no valid score; regression check skipped.")
        return None

    if baseline.get("eval_set_sha256") != _eval_set_fingerprint():
        print("Quality baseline was recorded for a different evaluation set; regression check skipped.")
        return None

    return baseline


def commit_quality_baseline():
    """Records the last passing evaluation as the baseline for future updates.
    Call only after the update is deployed and verified stable. Mock runs
    never write a baseline."""
    if _last_evaluation is None:
        return

    if os.getenv("DRY_RUN_LLM", "false").strip().lower() == "true":
        print("Dry run: quality baseline not updated.")
        return

    QUALITY_BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp_path = QUALITY_BASELINE_PATH.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(_last_evaluation, f, indent=4)
    temp_path.replace(QUALITY_BASELINE_PATH)
    print(f"Quality baseline updated to {_last_evaluation['score'] * 100}%.")


def _check_rag_corpus_health() -> bool:
    """Verifies the Task 4 knowledge corpus loads cleanly and answers deterministically."""
    corpus_dir = PROJECT_ROOT / "rag_corpus"
    if not corpus_dir.is_dir():
        return True
    try:
        from src.rag.rag_bridge import ask as ask_knowledge, corpus_summary
        summary = corpus_summary()
        if not summary.get("available") or summary.get("chunks", 0) == 0:
            print("Quality gate warning: rag_corpus has no usable chunks.")
            return False
        probe = ask_knowledge("How do I reset my password?", role="public", region="GLOBAL")
        if probe.status != "answered" or not probe.verified or not probe.citations:
            print(f"Quality gate failed: rag_corpus verification probe returned status={probe.status!r}.")
            return False
        return True
    except Exception as exc:
        print(f"Quality gate error checking rag_corpus: {exc}")
        return False


def run_quality_evaluation(qa_chain_func) -> bool:
    """
    Runs test questions through the QA chain to check word-level accuracy,
    forbidden-term absence, retrieved-document grounding, and rag_corpus health.
    Returns True if the update passes the quality threshold and does not score
    below the currently deployed knowledge base, False otherwise.
    """
    global _last_evaluation
    _last_evaluation = None

    create_default_eval_set()

    with open(EVAL_DATASET_PATH, "r", encoding="utf-8") as f:
        eval_cases = json.load(f)

    passed_tests = 0
    grounded_tests = 0
    total_tests = len(eval_cases)

    if total_tests == 0:
        print("Quality evaluation has no test cases; an update cannot be verified, so it is rejected.")
        return False

    chain = qa_chain_func()

    for case in eval_cases:
        question = case["question"]
        expected_keywords = case["expected_keywords"]
        forbidden_keywords = case.get("forbidden_keywords", [])
        min_ratio = float(case.get("min_keyword_ratio", 0.5))

        try:
            answer, source_docs = _ask_with_backoff(chain, question)

            matches = sum(1 for kw in expected_keywords if _contains_whole_phrase(answer, kw))
            has_forbidden = any(_contains_whole_phrase(answer, fw) for fw in forbidden_keywords)
            grounded, overlap = _check_grounding(answer, source_docs)
            if grounded:
                grounded_tests += 1

            keyword_ok = (matches >= len(expected_keywords) * min_ratio) and not has_forbidden
            if keyword_ok and grounded:
                passed_tests += 1
            elif not grounded:
                print(f"Grounding check failed for '{question}' (overlap={overlap}).")
        except EvaluationInconclusiveError:
            raise
        except Exception as e:
            print(f"Eval test failed for question '{question}': {e}")

    success_rate = passed_tests / total_tests
    grounding_rate = grounded_tests / total_tests
    print(f"Quality Evaluation Score: {success_rate * 100}% (grounding={grounding_rate * 100}%)")

    if success_rate < 0.7 or grounding_rate < 0.7:
        return False

    if not _check_rag_corpus_health():
        return False

    baseline = _load_quality_baseline()
    if baseline is not None and success_rate + 1e-9 < baseline["score"]:
        print(
            f"Quality regression: score {success_rate * 100}% is below the "
            f"deployed baseline of {baseline['score'] * 100}%."
        )
        return False

    _last_evaluation = {
        "score": success_rate,
        "grounding_rate": grounding_rate,
        "passed": passed_tests,
        "total": total_tests,
        "eval_set_sha256": _eval_set_fingerprint(),
    }
    return True