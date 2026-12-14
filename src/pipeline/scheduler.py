import os
import json
import time
import shutil
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent.parent))

from src.pipeline.ingestion import (
    _atomic_replace_dir,
    backup_staging,
    create_version_snapshot,
    load_manifest,
    process_incoming_documents,
    restore_staging,
    rollback_version,
    save_manifest,
)
from src.pipeline.evaluator import run_quality_evaluation, EvaluationInconclusiveError
from src.pipeline.maintenance import is_within_maintenance_window
from src.langchain_helper import create_vector_db, get_qa_chain, get_vectordb, retrieval_confidence
from src.pipeline.access_control import authorize
from src.pipeline.metrics import record as record_metric

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ACTIVE_DB_PATH = str(PROJECT_ROOT / "faiss_index")
CANDIDATE_DB_PATH = str(PROJECT_ROOT / "faiss_candidate")
IN_PROGRESS_MARKER = PROJECT_ROOT / "dataset" / "update_in_progress.json"


def _parse_retry_delays(env_value: str) -> list:
    """Parses a comma-separated list of minutes (e.g. '15,30,60') into a list of seconds."""
    return [int(float(part.strip()) * 60) for part in env_value.split(",") if part.strip()]


RETRY_DELAYS = _parse_retry_delays(os.getenv("RETRY_DELAY_MINUTES", "15,30,60"))
HEALTH_CHECK_WINDOW_SECONDS = int(os.getenv("HEALTH_CHECK_WINDOW_SECONDS", "300"))
HEALTH_CHECK_POLL_SECONDS = int(os.getenv("HEALTH_CHECK_POLL_SECONDS", "30"))
MIN_HEALTH_CONFIDENCE = float(os.getenv("MIN_HEALTH_CONFIDENCE", "0.25"))
MAX_HEALTH_LATENCY_MS = float(os.getenv("MAX_HEALTH_LATENCY_MS", "15000"))
MAINTENANCE_WAIT_TIMEOUT_SECONDS = int(os.getenv("MAINTENANCE_WAIT_TIMEOUT_SECONDS", "300"))

DAILY_QUOTA_MARKERS = ("perday", "per_day", "requests_per_day")


def _is_daily_quota_exhausted(exc: Exception) -> bool:
    """True if the inconclusive evaluation was caused by the daily quota,
    which no amount of short-term retrying can fix."""
    message = str(exc).lower()
    return any(marker in message for marker in DAILY_QUOTA_MARKERS)


def _write_marker(documents_before, snapshot_version):
    """Records that an update attempt is in flight, with everything needed to
    undo it. Written atomically so a kill mid-write can't leave a corrupt file."""
    IN_PROGRESS_MARKER.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = IN_PROGRESS_MARKER.with_suffix(".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "documents_before": documents_before,
                "snapshot_version": snapshot_version,
            },
            f,
            indent=4,
        )
    os.replace(tmp_path, IN_PROGRESS_MARKER)


def _clear_marker():
    """Removes the in-flight marker. Safe to call when it doesn't exist."""
    try:
        IN_PROGRESS_MARKER.unlink()
    except FileNotFoundError:
        pass


def _rollback_and_restore(snapshot_version, documents_before):
    """
    Undo a failed attempt: restore the vector index from this attempt's
    snapshot (or delete a newly created index if none existed before),
    put the staging folder back, and restore the document registry.
    Clears the in-flight marker once the state is consistent again.
    """
    if os.path.exists(CANDIDATE_DB_PATH):
        shutil.rmtree(CANDIDATE_DB_PATH, ignore_errors=True)
    if snapshot_version is not None:
        rollback_version(snapshot_version, ACTIVE_DB_PATH)
    elif os.path.exists(ACTIVE_DB_PATH):
        # First-run failure: no prior snapshot existed, so do not leave faulty index active
        shutil.rmtree(ACTIVE_DB_PATH, ignore_errors=True)
    restore_staging()
    manifest = load_manifest()
    manifest["documents"] = documents_before
    save_manifest(manifest)
    _clear_marker()


def _recover_from_interrupted_update() -> bool:
    """
    If a previous run was killed mid-update (crash, power loss, killed
    process), its marker file is still present. Restore the pre-update state
    before doing anything else. Returns False if recovery failed, in which
    case the caller must not start a new update.
    """
    if not IN_PROGRESS_MARKER.exists():
        return True

    print("Found an unfinished update from a previous run. Restoring the last known-good state...")
    try:
        with open(IN_PROGRESS_MARKER, "r", encoding="utf-8") as f:
            state = json.load(f)
        _rollback_and_restore(
            state.get("snapshot_version"),
            state.get("documents_before", {}),
        )
    except Exception as e:
        print(f"Recovery from the interrupted update FAILED: {e}")
        print("Refusing to start a new update on an unknown state. Inspect dataset/update_in_progress.json and fix manually.")
        return False

    record_metric("pipeline_recovery", outcome="recovered_from_interrupted_update")
    print("Recovery complete. Continuing with a fresh update attempt.")
    return True


def _quarantine_rejected_documents(staged_files, attempt):
    """After the final failed quality evaluation, move the rejected raw documents to quarantine with a
    reason, so the next run does not rebuild and re-test the same input."""
    if attempt < len(RETRY_DELAYS):
        return
    from src.pipeline.ingestion import QUARANTINE_DIR, RAW_DATA_DIR, _record_quarantine, compute_file_hash
    for staged in staged_files:
        raw = RAW_DATA_DIR / staged.name
        if not raw.exists():
            continue
        try:
            file_hash = compute_file_hash(raw)
            QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
            shutil.move(str(raw), str(QUARANTINE_DIR / raw.name))
            _record_quarantine(raw.name, "Rejected by the quality gate after all retries.", file_hash=file_hash)
        except OSError as exc:
            print(f"Could not quarantine {raw.name}: {exc}")


def _validate_maintenance_config() -> bool:
    """Fails fast on an invalid MAINTENANCE_WINDOW_START/END value, before any
    quota is spent on the quality evaluation."""
    try:
        is_within_maintenance_window()
    except Exception as e:
        print(f"Invalid maintenance window configuration: {e}")
        print("Check MAINTENANCE_WINDOW_START and MAINTENANCE_WINDOW_END in .env (HH:MM, hours 00-23).")
        return False
    return True


def _handle_failure_and_maybe_retry(attempt: int, reason: str):
    """
    Sleeps for the next retry delay if attempts remain and returns the new
    attempt count. Returns None if retries are exhausted.
    """
    attempt += 1
    if attempt <= len(RETRY_DELAYS):
        sleep_time = RETRY_DELAYS[attempt - 1]
        print(f"{reason} Retrying in {sleep_time / 60:.2f} minutes...")
        time.sleep(sleep_time)
        return attempt
    print(f"{reason} Maximum retry limits reached. Update aborted.")
    return None


def execute_pipeline_update_with_retries(token=None):
    if not authorize(token, "run_update"):
        print("Access denied: valid admin credentials are required to run a pipeline update.")
        return False

    if not _recover_from_interrupted_update():
        return False

    if not _validate_maintenance_config():
        return False

    attempt = 0

    while attempt <= len(RETRY_DELAYS):
        documents_before = load_manifest().get("documents", {})
        snapshot_version = None
        backup_staging()
        _write_marker(documents_before, snapshot_version)
        attempt_start = time.time()

        try:
            print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] Starting pipeline update attempt {attempt + 1}...")

            # Step 1: Process incoming documents (deduplicate, stage, quarantine)
            staged_files = process_incoming_documents()
            if not staged_files:
                print("No new or modified documents to process. Pipeline sync skipped.")
                _clear_marker()
                return True

            # Step 2: Snapshot the current index before changing anything
            snapshot_path = create_version_snapshot(ACTIVE_DB_PATH)
            if snapshot_path:
                snapshot_version = load_manifest().get("version", 0)
                _write_marker(documents_before, snapshot_version)

            # Step 3: Build the candidate vector database without touching active index
            print("Building candidate vector database index...")
            candidate_vectordb = create_vector_db(target_path=CANDIDATE_DB_PATH)

            # Step 4: Quality gate
            print("Running quality and grounding evaluation tests on candidate index...")
            passed_quality = run_quality_evaluation(lambda: get_qa_chain(candidate_vectordb))

            if not passed_quality:
                print("UPDATE REJECTED: New knowledge base failed quality/grounding thresholds.")
                if os.path.exists(CANDIDATE_DB_PATH):
                    shutil.rmtree(CANDIDATE_DB_PATH, ignore_errors=True)
                _rollback_and_restore(snapshot_version, documents_before)
                record_metric(
                    "pipeline_attempt",
                    outcome="quality_rejected",
                    attempt_number=attempt + 1,
                    duration_seconds=round(time.time() - attempt_start, 1),
                )
                _quarantine_rejected_documents(staged_files, attempt); new_attempt = _handle_failure_and_maybe_retry(attempt, "Update failed the quality gate.")
                if new_attempt is None:
                    return False
                attempt = new_attempt
                continue

            # Step 4.5: Hold the approved update until the maintenance window opens (bounded wait)
            if not is_within_maintenance_window():
                print("Update approved but outside maintenance window. Waiting up to "
                      f"{MAINTENANCE_WAIT_TIMEOUT_SECONDS}s for window to open...")
                wait_start = time.time()
                while not is_within_maintenance_window():
                    if time.time() - wait_start >= MAINTENANCE_WAIT_TIMEOUT_SECONDS:
                        print("Maintenance window wait timed out. Deferring activation cleanly.")
                        _rollback_and_restore(snapshot_version, documents_before)
                        record_metric(
                            "pipeline_attempt",
                            outcome="deferred_outside_window",
                            attempt_number=attempt + 1,
                            duration_seconds=round(time.time() - attempt_start, 1),
                        )
                        return False
                    time.sleep(min(60, max(1, MAINTENANCE_WAIT_TIMEOUT_SECONDS - (time.time() - wait_start))))
                print("Maintenance window is now open. Proceeding with activation.")

            # Step 5: Atomically swap candidate index into ACTIVE_DB_PATH
            print("Activating approved knowledge base index...")
            _atomic_replace_dir(Path(CANDIDATE_DB_PATH), Path(ACTIVE_DB_PATH))
            if os.path.exists(CANDIDATE_DB_PATH):
                shutil.rmtree(CANDIDATE_DB_PATH, ignore_errors=True)
            # Record activation event for audit/monitoring
            record_metric("pipeline_activation", outcome="activated", version=snapshot_version)

            print(f"Update passed quality gate. Activated! Starting {HEALTH_CHECK_WINDOW_SECONDS}s health observation window...")

            active_vectordb = get_vectordb(ACTIVE_DB_PATH)
            chain = get_qa_chain(active_vectordb)
            health_check_passed = True
            observation_start = time.time()
            probe_question = "What is the refund policy?"

            def _run_health_probe(invoke_llm: bool) -> bool:
                probe_start = time.time()
                confidence = retrieval_confidence(active_vectordb, probe_question)
                if confidence < MIN_HEALTH_CONFIDENCE:
                    print(f"Health check failed: low retrieval confidence ({confidence} < {MIN_HEALTH_CONFIDENCE}).")
                    record_metric("pipeline_health_check", ok=False, confidence=confidence, reason="low_confidence")
                    return False

                if invoke_llm:
                    test_res = chain.invoke({"query": probe_question})
                    latency_ms = round((time.time() - probe_start) * 1000, 1)
                    answer_text = str(test_res.get("result", "") if isinstance(test_res, dict) else test_res).strip()
                    source_docs = test_res.get("source_documents") if isinstance(test_res, dict) else None
                    has_sources = True if source_docs is None else len(source_docs) > 0
                    if not answer_text or len(answer_text) < 2 or not has_sources or latency_ms > MAX_HEALTH_LATENCY_MS:
                        print(f"Health check failed: answer_len={len(answer_text)}, sources={has_sources}, latency_ms={latency_ms}.")
                        record_metric(
                            "pipeline_health_check",
                            ok=False,
                            confidence=confidence,
                            latency_ms=latency_ms,
                            reason="bad_probe_response",
                        )
                        return False
                    record_metric("pipeline_health_check", ok=True, confidence=confidence, latency_ms=latency_ms)
                else:
                    latency_ms = round((time.time() - probe_start) * 1000, 1)
                    record_metric("pipeline_health_check", ok=True, confidence=confidence, latency_ms=latency_ms)
                return True

            first_probe = True
            while time.time() - observation_start < HEALTH_CHECK_WINDOW_SECONDS:
                try:
                    # Run full LLM/chain probe once, then local retrieval probes to protect API quota
                    if not _run_health_probe(invoke_llm=first_probe):
                        health_check_passed = False
                        break
                    first_probe = False
                except Exception as e:
                    print(f"Health check query exception detected: {e}")
                    record_metric("pipeline_health_check", ok=False, reason=type(e).__name__)
                    health_check_passed = False
                    break
                time.sleep(HEALTH_CHECK_POLL_SECONDS)

            if not health_check_passed:
                print("HEALTH CHECK FAILED within observation window! Automatically rolling back...")
                _rollback_and_restore(snapshot_version, documents_before)
                record_metric(
                    "pipeline_attempt",
                    outcome="health_check_failed",
                    attempt_number=attempt + 1,
                    duration_seconds=round(time.time() - attempt_start, 1),
                )
                new_attempt = _handle_failure_and_maybe_retry(attempt, "Update failed the health check.")
                if new_attempt is None:
                    return False
                attempt = new_attempt
                continue

            print("Pipeline update successfully deployed and verified stable!")
            from src.pipeline.evaluator import commit_quality_baseline
            commit_quality_baseline()
            _clear_marker()

            record_metric(
                "pipeline_attempt",
                outcome="success",
                attempt_number=attempt + 1,
                duration_seconds=round(time.time() - attempt_start, 1),
            )
            return True

        except KeyboardInterrupt:
            print("Pipeline interrupted. Restoring previous state...")
            _rollback_and_restore(snapshot_version, documents_before)
            raise

        except EvaluationInconclusiveError as e:
            print(f"EVALUATION INCONCLUSIVE: the model was unavailable, so no quality verdict was possible. Details: {e}")
            _rollback_and_restore(snapshot_version, documents_before)
            record_metric(
                "pipeline_attempt",
                outcome="eval_inconclusive",
                attempt_number=attempt + 1,
                duration_seconds=round(time.time() - attempt_start, 1),
            )
            if _is_daily_quota_exhausted(e):
                print("Daily model quota is exhausted; retrying today cannot succeed. Update aborted. Run again after the quota resets.")
                return False
            new_attempt = _handle_failure_and_maybe_retry(attempt, "Evaluation could not run.")
            if new_attempt is None:
                return False
            attempt = new_attempt
            continue

        except Exception as e:
            print(f"Pipeline update failed with error: {e}")
            _rollback_and_restore(snapshot_version, documents_before)
            record_metric(
                "pipeline_attempt",
                outcome="crashed",
                attempt_number=attempt + 1,
                duration_seconds=round(time.time() - attempt_start, 1),
            )
            new_attempt = _handle_failure_and_maybe_retry(attempt, "Attempt crashed.")
            if new_attempt is None:
                return False
            attempt = new_attempt
            continue

    return False


if __name__ == "__main__":
    execute_pipeline_update_with_retries()
