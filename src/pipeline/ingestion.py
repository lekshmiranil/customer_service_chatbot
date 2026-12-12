import csv
import hashlib
import io
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from src.pipeline.security import detect_prompt_injection, mask_sensitive_data

# Anchor all pipeline paths to the project root so CWD never changes behavior
PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_DIR = PROJECT_ROOT / "dataset" / "raw"
STAGING_DIR = PROJECT_ROOT / "dataset" / "staging"
QUARANTINE_DIR = PROJECT_ROOT / "dataset" / "quarantine"
QUARANTINE_LOG_PATH = QUARANTINE_DIR / "quarantine_log.jsonl"
MANIFEST_PATH = PROJECT_ROOT / "dataset" / "manifest.json"
VERSIONS_DIR = PROJECT_ROOT / "faiss_versions"
STAGING_BACKUP_DIR = PROJECT_ROOT / "dataset" / ".staging_backup"
SUPPORTED_EXTENSIONS = {".csv", ".txt", ".md"}
MAX_SNAPSHOTS = int(os.getenv("MAX_INDEX_SNAPSHOTS", "10"))

# Ensure directories exist
for d in [RAW_DATA_DIR, STAGING_DIR, QUARANTINE_DIR, VERSIONS_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def compute_file_hash(file_path: Path) -> str:
    """Compute SHA-256 hash to detect file contents and duplicates."""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def load_manifest() -> dict:
    """Load the document version manifest tracking active hashes."""
    if MANIFEST_PATH.exists():
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"version": 0, "documents": {}}


def save_manifest(manifest: dict):
    """Save the updated manifest state atomically."""
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=4)
    os.replace(tmp, MANIFEST_PATH)


def backup_staging():
    """Saves a copy of the staging folder so a failed attempt can be undone."""
    if STAGING_BACKUP_DIR.exists():
        shutil.rmtree(STAGING_BACKUP_DIR)
    shutil.copytree(STAGING_DIR, STAGING_BACKUP_DIR)


def restore_staging():
    """Puts the staging folder back to how it was before the attempt."""
    if STAGING_BACKUP_DIR.exists():
        if STAGING_DIR.exists():
            shutil.rmtree(STAGING_DIR)
        shutil.copytree(STAGING_BACKUP_DIR, STAGING_DIR)


def _record_quarantine(filename: str, reason: str, file_hash: str = ""):
    """Persists quarantine metadata without storing sensitive document contents."""
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "filename": filename,
        "reason": reason,
        "sha256": file_hash,
    }
    try:
        QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
        with open(QUARANTINE_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def _decode_and_validate_text(raw_bytes: bytes, suffix: str) -> str:
    """Validates UTF-8 text (rejecting binary/null bytes) and CSV schema."""
    if b"\x00" in raw_bytes:
        raise ValueError("Binary content (null bytes) detected in document.")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Invalid UTF-8 encoding: {exc}") from exc

    if not text.strip():
        raise ValueError("Document contains no readable text.")

    if suffix == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        if len(rows) < 2:
            raise ValueError("CSV must contain a header row and at least one data row.")
        header = [col.strip() for col in rows[0]]
        if not any(header):
            raise ValueError("CSV header row is empty.")
        expected_cols = len(header)
        non_empty_rows = [r for r in rows[1:] if any(cell.strip() for cell in r)]
        if not non_empty_rows:
            raise ValueError("CSV has no non-empty data rows.")
        if any(len(r) != expected_cols for r in non_empty_rows):
            raise ValueError("CSV has inconsistent column counts across rows.")

    return text


def process_incoming_documents() -> list:
    """
    Scans the raw directory, skips duplicates, quarantines invalid or
    suspicious files (empty, binary/malformed, or prompt-injection text),
    masks sensitive data, and stages new or modified files.
    """
    manifest = load_manifest()
    documents_registry = manifest.get("documents", {})
    staged_files = []

    known_hashes = {metadata["hash"] for metadata in documents_registry.values()}

    if not RAW_DATA_DIR.exists():
        print("Raw data directory missing.")
        return staged_files

    for file_path in sorted(RAW_DATA_DIR.glob("*.*")):
        file_hash = ""
        try:
            if file_path.stat().st_size == 0:
                raise ValueError("File is empty.")

            if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                raise ValueError(f"Unsupported file type '{file_path.suffix}'.")

            file_hash = compute_file_hash(file_path)

            existing = documents_registry.get(file_path.name)
            if existing and existing["hash"] == file_hash:
                print(f"Skipping duplicate/unchanged file: {file_path.name}")
                continue

            if file_hash in known_hashes:
                print(f"Skipping duplicate content (different filename): {file_path.name}")
                continue

            raw_bytes = file_path.read_bytes()
            text = _decode_and_validate_text(raw_bytes, file_path.suffix.lower())

            if detect_prompt_injection(text):
                raise ValueError("Possible prompt injection detected in document content.")

            masked_text = mask_sensitive_data(text)
            if masked_text != text:
                print(f"Masked sensitive data in {file_path.name}")

            target_path = STAGING_DIR / file_path.name
            target_path.write_text(masked_text, encoding="utf-8")

            documents_registry[file_path.name] = {
                "hash": file_hash,
                "status": "staged",
                "version": manifest.get("version", 0) + 1,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            known_hashes.add(file_hash)
            staged_files.append(target_path)
            print(f"Staged new/modified file: {file_path.name}")

        except Exception as e:
            QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
            quarantine_path = QUARANTINE_DIR / file_path.name
            shutil.move(str(file_path), str(quarantine_path))
            _record_quarantine(file_path.name, str(e), file_hash=file_hash)
            print(f"Quarantined invalid file '{file_path.name}' due to error: {e}")

    manifest["documents"] = documents_registry
    save_manifest(manifest)
    return staged_files


def _prune_old_snapshots():
    """Keeps at most MAX_SNAPSHOTS version folders, preserving the newest ones."""
    if MAX_SNAPSHOTS <= 0 or not VERSIONS_DIR.exists():
        return
    versions = []
    for p in VERSIONS_DIR.iterdir():
        if p.is_dir() and re.fullmatch(r"v\d+", p.name):
            versions.append((int(p.name[1:]), p))
    versions.sort(key=lambda item: item[0])
    while len(versions) > MAX_SNAPSHOTS:
        _, oldest = versions.pop(0)
        shutil.rmtree(oldest, ignore_errors=True)


def create_version_snapshot(current_index_path: str) -> str:
    """Creates an isolated snapshot of the vector index, manifest, and staging."""
    manifest = load_manifest()
    new_version_num = manifest.get("version", 0) + 1
    version_folder = VERSIONS_DIR / f"v{new_version_num}"

    if os.path.exists(current_index_path):
        if version_folder.exists():
            shutil.rmtree(version_folder)
        version_folder.mkdir(parents=True, exist_ok=True)
        shutil.copytree(current_index_path, version_folder / "index")
        if STAGING_DIR.exists():
            shutil.copytree(STAGING_DIR, version_folder / "staging")
        manifest["version"] = new_version_num
        save_manifest(manifest)
        shutil.copy2(MANIFEST_PATH, version_folder / "manifest.json")
        _prune_old_snapshots()
        print(f"Created rollback vector database snapshot: {version_folder}")
        return str(version_folder)

    return None


def _atomic_replace_dir(src_dir: Path, dst_dir: Path):
    """Copies src_dir to a sibling temp folder and swaps into dst_dir."""
    dst_dir = Path(dst_dir)
    next_dir = dst_dir.with_name(f"{dst_dir.name}_next")
    old_dir = dst_dir.with_name(f"{dst_dir.name}_old")
    for p in (next_dir, old_dir):
        if p.exists():
            shutil.rmtree(p)
    shutil.copytree(src_dir, next_dir)
    if dst_dir.exists():
        os.replace(dst_dir, old_dir)
    try:
        os.replace(next_dir, dst_dir)
    except Exception:
        if old_dir.exists() and not dst_dir.exists():
            os.replace(old_dir, dst_dir)
        raise
    finally:
        if old_dir.exists():
            shutil.rmtree(old_dir, ignore_errors=True)


def rollback_version(target_version: int, active_index_path: str) -> bool:
    """Rolls back the active vector database, manifest, and staging to a previous snapshot."""
    target_folder = VERSIONS_DIR / f"v{target_version}"
    if not target_folder.exists():
        print(f"Rollback failed: Version v{target_version} does not exist.")
        return False

    # Support both new structured snapshots (vN/index) and legacy flat snapshots (vN/)
    index_src = target_folder / "index" if (target_folder / "index").is_dir() else target_folder
    _atomic_replace_dir(index_src, Path(active_index_path))

    snap_staging = target_folder / "staging"
    if snap_staging.is_dir():
        _atomic_replace_dir(snap_staging, STAGING_DIR)

    snap_manifest = target_folder / "manifest.json"
    if snap_manifest.is_file():
        restored = json.loads(snap_manifest.read_text(encoding="utf-8"))
        restored["rolled_back_to"] = target_version
        save_manifest(restored)
    else:
        manifest = load_manifest()
        manifest["version"] = target_version
        manifest["rolled_back_to"] = target_version
        save_manifest(manifest)

    print(f"Successfully rolled back vector database, manifest, and staging to version {target_version}")
    return True