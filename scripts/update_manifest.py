#!/usr/bin/env python3
"""Automatically keep manifest.json in sync with uploaded payload archives.

Run by .github/workflows/update-manifest.yml on every push to main. For each
added/modified payload file (already a per-file 7z archive, stored under its
original extension), this script:

  * materializes Git LFS objects when the editable copy is only a pointer,
  * verifies the 7z archive and extracts it to a temporary directory,
  * recalculates archive_size/archive_sha256 and size/sha256,
  * sets or bumps that file's JSON `version` only when its content changed,
  * removes manifest entries for deleted payload files,
  * recalculates total_files, total_bytes and stored_bytes,
  * writes manifest.json.

Only stdlib Python + the `7z` executable are required.

Usage:
  python scripts/update_manifest.py --base <sha> --head <sha>
  python scripts/update_manifest.py --all
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

MANIFEST_NAME = "manifest.json"
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"

# Root-level repository/support files that are not payload entries.
RESERVED_ROOT_FILES = {
    MANIFEST_NAME,
    "README.md",
    "LICENSE.md",
    "LICENSING.md",
    "SECURITY.md",
    "SUPPORT.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
}
RESERVED_PREFIXES = (".github/", "scripts/")

HASH_CHUNK = 1024 * 1024


def log(message: str) -> None:
    print(message, flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def run_git(repo: Path, args: list[str]) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {stderr}")
    return proc.stdout


def resolve_commit(repo: Path, ref: str) -> str:
    out = run_git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    return out.decode("utf-8", errors="replace").strip()


def is_payload_path(rel: str) -> bool:
    """True for a payload path; repository support/docs files are ignored."""
    if not rel or rel.endswith("/"):
        return False
    if rel in RESERVED_ROOT_FILES:
        return False
    if any(rel.startswith(prefix) for prefix in RESERVED_PREFIXES):
        return False
    if rel.startswith("."):
        return False
    return True


def list_changed_paths(repo: Path, base: str, head: str) -> list[tuple[str, str]]:
    """Return (status, path) pairs from git diff; renames are split D + A."""
    out = run_git(
        repo,
        ["diff", "--name-status", "-z", "--no-renames", base, head],
    )
    tokens = out.split(b"\0")
    changes: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        status_raw = tokens[index]
        if not status_raw:
            index += 1
            continue
        if index + 1 >= len(tokens):
            raise RuntimeError("Unexpected git diff output while parsing changes")
        status = status_raw.decode("utf-8", errors="replace")
        path = tokens[index + 1].decode("utf-8", errors="replace")
        changes.append((status[0], path))
        index += 2
    return changes


def list_tracked_paths(repo: Path) -> list[str]:
    out = run_git(repo, ["ls-files", "-z"])
    return [
        part.decode("utf-8", errors="replace")
        for part in out.split(b"\0")
        if part
    ]


def is_lfs_pointer(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(64).startswith(LFS_POINTER_PREFIX)
    except FileNotFoundError:
        return False


def ensure_real_file(repo: Path, rel: str) -> Path:
    path = repo / rel
    if not path.is_file():
        raise RuntimeError(f"Payload file is missing from the checkout: {rel}")
    if is_lfs_pointer(path):
        log(f"[lfs] Fetching Git LFS object for {rel} ...")
        proc = subprocess.run(
            ["git", "-C", str(repo), "lfs", "pull", f"--include={rel}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"git lfs pull failed for {rel}:\n{proc.stdout.strip()}"
            )
        if is_lfs_pointer(path):
            raise RuntimeError(
                f"{rel} is still a Git LFS pointer after git lfs pull"
            )
    return path


def find_7zip(explicit: str | None) -> str:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    env_7z = os.environ.get("SEVENZIP")
    if env_7z:
        candidates.append(env_7z)
    for name in ("7z", "7zz", "7za"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if Path(candidate).is_file() or shutil.which(candidate):
            return candidate
    raise RuntimeError(
        "7-Zip executable not found. Install p7zip-full or pass --sevenzip / set SEVENZIP."
    )


def inspect_archive(sevenzip: str, archive: Path) -> dict[str, int | str]:
    """Read archive metadata and extract once to hash the original file."""
    with archive.open("rb") as handle:
        signature = handle.read(len(SEVEN_ZIP_SIGNATURE))
    if signature != SEVEN_ZIP_SIGNATURE:
        raise RuntimeError(
            f"{archive.name} is not a valid per-file 7z archive. "
            "Compress it with 7z (LZMA2) and keep the original filename/extension "
            "before uploading."
        )

    archive_size = archive.stat().st_size
    archive_sha256 = sha256_file(archive)

    with tempfile.TemporaryDirectory(prefix="wsa-manifest-7z-") as tmp:
        proc = subprocess.run(
            [sevenzip, "x", "-y", "-bd", f"-o{tmp}", str(archive)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"7z extraction failed for {archive}:\n{proc.stdout.strip()}"
            )

        extracted: list[Path] = []
        for root, _dirs, files in os.walk(tmp):
            for name in files:
                candidate = Path(root) / name
                if candidate.is_symlink():
                    raise RuntimeError(
                        f"Archive {archive} contains a symlink; refusing to process."
                    )
                extracted.append(candidate)

        if len(extracted) != 1:
            raise RuntimeError(
                f"Expected exactly one file inside {archive}, found {len(extracted)}. "
                "Per-file payload archives must contain only the original file."
            )

        original = extracted[0]
        size = original.stat().st_size
        sha256 = sha256_file(original)

    return {
        "archive_size": archive_size,
        "archive_sha256": archive_sha256,
        "size": size,
        "sha256": sha256,
    }


def uses_lfs_url(repo: Path, rel: str, old_entry: dict | None) -> bool:
    old_url = old_entry.get("url", "") if isinstance(old_entry, dict) else ""
    if "media.githubusercontent.com" in old_url:
        return True
    out = run_git(repo, ["check-attr", "filter", "--", rel])
    line = out.decode("utf-8", errors="replace").strip()
    return line.endswith("filter: lfs")


def build_url(repo: Path, manifest: dict, rel: str, old_entry: dict | None) -> str:
    base = str(manifest.get("base_url", "")).rstrip("/") + "/"
    encoded_path = urllib.parse.quote(rel, safe="/")
    if uses_lfs_url(repo, rel, old_entry):
        if "raw.githubusercontent.com/" in base:
            media_base = base.replace(
                "raw.githubusercontent.com/", "media.githubusercontent.com/media/"
            )
        elif "media.githubusercontent.com/media/" in base:
            media_base = base
        else:
            media_base = base
        return media_base + encoded_path
    return base + encoded_path


def bump_version(version: str) -> str:
    """1.2 -> 1.2.1, 1.2.1 -> 1.2.2, 2407.40000.4.0 -> 2407.40000.4.1."""
    version = str(version).strip() or "1.0.0"
    parts = version.split(".")
    if len(parts) >= 3 and parts[-1].isdigit():
        parts[-1] = str(int(parts[-1]) + 1)
        return ".".join(parts)
    if len(parts) < 3 and all(part.isdigit() for part in parts):
        return version + ".1"
    match = re.search(r"(\d+)(\D*)$", version)
    if match:
        return (
            version[: match.start(1)]
            + str(int(match.group(1)) + 1)
            + match.group(2)
        )
    return version + ".1"


def make_entry(
    manifest: dict,
    repo: Path,
    rel: str,
    metadata: dict[str, int | str],
    version: str,
    old_entry: dict | None,
) -> dict:
    entry = {
        "name": Path(rel.replace("\\", "/")).name,
        "path": rel,
        "url": build_url(repo, manifest, rel, old_entry),
        "version": version,
        "compression": "7z",
        "archive_size": int(metadata["archive_size"]),
        "archive_sha256": str(metadata["archive_sha256"]),
        "size": int(metadata["size"]),
        "sha256": str(metadata["sha256"]),
    }
    return entry


def add_missing_version(entry: dict, version: str) -> dict:
    if entry.get("version"):
        return entry
    updated: dict = {}
    placed = False
    for key, value in entry.items():
        if key == "version":
            continue
        updated[key] = value
        if key == "url":
            updated["version"] = version
            placed = True
    if not placed:
        updated["version"] = version
    return updated


def serialize_manifest(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def write_manifest(path: Path, content: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Update manifest.json metadata for uploaded 7z payload files."
    )
    parser.add_argument("--base", help="Base commit/ref to compare against")
    parser.add_argument("--head", default="HEAD", help="Head commit/ref (default: HEAD)")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Rebuild metadata for every tracked payload archive",
    )
    parser.add_argument(
        "--repo",
        default=str(Path(__file__).resolve().parents[1]),
        help="Repository root (default: repository containing this script)",
    )
    parser.add_argument("--sevenzip", help="Explicit path to 7z/7zz/7za")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute changes but do not write manifest.json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    args = parse_args(argv)
    repo = Path(args.repo).resolve()
    manifest_path = repo / MANIFEST_NAME
    if not manifest_path.is_file():
        raise RuntimeError(f"manifest.json not found in {repo}")

    original_text = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(original_text)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise RuntimeError("manifest.json must be an object with a 'files' array")

    base_version = str(manifest.get("version") or "1.0.0")
    files: list[dict] = list(manifest["files"])
    order: list[str] = []
    entries: dict[str, dict] = {}
    for entry in files:
        if not isinstance(entry, dict) or "path" not in entry:
            raise RuntimeError("manifest.json contains an invalid file entry")
        rel = str(entry["path"])
        if rel in entries:
            raise RuntimeError(f"Duplicate manifest path: {rel}")
        entries[rel] = entry
        order.append(rel)

    # Every existing entry must carry its own version.
    version_backfilled = 0
    for rel in order:
        entry = entries[rel]
        if not entry.get("version"):
            entries[rel] = add_missing_version(entry, base_version)
            version_backfilled += 1

    removed: list[str] = []
    changed: list[tuple[str, str, str]] = []

    if args.all:
        sevenzip = find_7zip(args.sevenzip)
        tracked = list_tracked_paths(repo)
        payload_tracked = [rel for rel in tracked if is_payload_path(rel)]
        payload_set = set(payload_tracked)
        for rel in list(order):
            if rel not in payload_set:
                entries.pop(rel, None)
                order.remove(rel)
                removed.append(rel)
        process_paths = sorted(payload_tracked)
        mode = "all"
    else:
        if not args.base:
            raise RuntimeError("--base is required unless --all is used")
        base_sha = resolve_commit(repo, args.base)
        head_sha = resolve_commit(repo, args.head)
        changes = list_changed_paths(repo, base_sha, head_sha)
        mode = f"{base_sha[:12]}..{head_sha[:12]}"
        sevenzip = None
        process_paths = []
        for status, rel in changes:
            if status == "D":
                if rel in entries:
                    entries.pop(rel, None)
                    order.remove(rel)
                    removed.append(rel)
                continue
            if not is_payload_path(rel):
                continue
            if status in ("A", "M", "T", "C"):
                process_paths.append(rel)
        # Preserve diff order but collapse duplicates (e.g. multiple commits).
        seen: set[str] = set()
        deduped: list[str] = []
        for rel in process_paths:
            if rel not in seen:
                seen.add(rel)
                deduped.append(rel)
        process_paths = deduped

    new_paths: list[str] = []
    if process_paths:
        if sevenzip is None:
            sevenzip = find_7zip(args.sevenzip)
        for rel in process_paths:
            rel = rel.replace("\\", "/")
            archive = ensure_real_file(repo, rel)
            metadata = inspect_archive(sevenzip, archive)
            old_entry = entries.get(rel)
            if old_entry is None:
                version = base_version
                old_version = None
            else:
                old_version = str(old_entry.get("version") or base_version)
                same_content = (
                    old_entry.get("archive_size") == metadata["archive_size"]
                    and old_entry.get("archive_sha256") == metadata["archive_sha256"]
                    and old_entry.get("size") == metadata["size"]
                    and old_entry.get("sha256") == metadata["sha256"]
                )
                if same_content:
                    version = old_version
                elif old_entry.get("version"):
                    version = bump_version(old_version)
                else:
                    # Legacy entry with no version: its old content was the
                    # baseline version, so the replacement is the next bump.
                    version = bump_version(base_version)
            entry = make_entry(manifest, repo, rel, metadata, version, old_entry)
            if old_entry is None:
                new_paths.append(rel)
            entries[rel] = entry
            changed.append((rel, old_version or "(new)", version))

    # Rebuild ordered list, preserving existing order and appending new entries
    # sorted by path.
    old_order = [
        str(entry["path"])
        for entry in files
        if str(entry["path"]) in entries and str(entry["path"]) not in new_paths
    ]
    order = old_order + sorted(
        [rel for rel in new_paths if rel in entries], key=lambda p: p.lower()
    )

    manifest["files"] = [entries[rel] for rel in order]
    manifest["total_files"] = len(manifest["files"])
    manifest["total_bytes"] = sum(int(entry.get("size", 0)) for entry in manifest["files"])
    manifest["stored_bytes"] = sum(
        int(entry.get("archive_size", 0)) for entry in manifest["files"]
    )

    new_text = serialize_manifest(manifest)
    manifest_changed = new_text != original_text
    if manifest_changed and not args.dry_run:
        write_manifest(manifest_path, new_text)

    for rel in removed:
        log(f"Removed: {rel}")
    for rel, old_version, new_version in changed:
        archive = entries[rel]
        log(
            f"Updated: {rel} | version {old_version} -> {new_version} | "
            f"archive {archive['archive_size']} bytes | file {archive['size']} bytes | "
            f"sha256 {archive['sha256']}"
        )
    if version_backfilled:
        log(f"Backfilled version {base_version} on {version_backfilled} existing entries.")
    log(
        f"Manifest: {manifest['total_files']} files, "
        f"total_bytes={manifest['total_bytes']}, "
        f"stored_bytes={manifest['stored_bytes']} ({mode})"
    )
    if args.dry_run:
        log("Dry run: manifest.json was not written.")
    elif manifest_changed:
        log("manifest.json updated.")
    else:
        log("manifest.json is already up to date.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
