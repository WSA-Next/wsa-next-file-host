#!/usr/bin/env python3
"""Automatically keep manifest.json in sync with uploaded payload archives.

Run by .github/workflows/update-manifest.yml on every push to main. For each
added/modified payload file (already a per-file 7z archive, stored under its
original extension), this script:

  * materializes Git LFS objects when the editable copy is only a pointer,
  * verifies the 7z archive and extracts it to a temporary directory,
  * reads the file version from its per-file sidecar metadata
    (`<payload-path>.meta.json`, containing {"version": "1.2"}); a missing
    sidecar is created from the manifest's top-level version,
  * recalculates archive_size/archive_sha256 and size/sha256,
  * signs each manifest entry with the WSA Next code-signing certificate
    using RSA-SHA256 over the canonical entry payload,
  * removes manifest entries and sidecars for deleted payload files,
  * recalculates total_files, total_bytes and stored_bytes,
  * writes manifest.json.

Only stdlib Python, the `7z` executable and `openssl` are required. The signing
private key is supplied by the workflow through encrypted repository secrets:
`SIGNING_PFX_BASE64` (base64-encoded password-protected PFX) and
`SIGNING_PFX_PASSWORD`. For local use, `SIGNING_KEY_PEM` may hold the private
key PEM directly.

Usage:
  python scripts/update_manifest.py --base <sha> --head <sha>
  python scripts/update_manifest.py --all
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

MANIFEST_NAME = "manifest.json"
META_SUFFIX = ".meta.json"
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"

SIGNING_SCHEME = "wsa-next-file-v1"
SIGNATURE_ALGORITHM = "RSA-SHA256"
SIGNING_CERT_SHA256 = (
    "ada8ed0e09111719af946a8544352a015a3884fab83a169050007f7b17e0ec01"
)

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


def is_meta_path(rel: str) -> bool:
    return rel.endswith(META_SUFFIX)


def meta_rel_for(rel: str) -> str:
    return rel + META_SUFFIX


def payload_for_meta(rel: str) -> str:
    return rel[: -len(META_SUFFIX)]


def is_payload_path(rel: str) -> bool:
    """True for a payload path; sidecars, docs and support files are ignored."""
    if not rel or rel.endswith("/"):
        return False
    if is_meta_path(rel):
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


def read_meta_version(repo: Path, rel: str) -> str | None:
    path = repo / meta_rel_for(rel)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Invalid metadata JSON for {rel}: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Metadata for {rel} must be a JSON object")
    version = str(data.get("version") or "").strip()
    if not version:
        raise RuntimeError(f"Metadata for {rel} is missing a non-empty version")
    return version


def ensure_meta_version(repo: Path, rel: str, default_version: str) -> str:
    """Return the sidecar version, creating a default sidecar if absent."""
    existing = read_meta_version(repo, rel)
    if existing is not None:
        return existing
    path = repo / meta_rel_for(rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps({"version": default_version}, indent=2, ensure_ascii=False) + "\n"
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    log(f"[meta] created {meta_rel_for(rel)} (version {default_version})")
    return default_version


def remove_meta_sidecar(repo: Path, rel: str) -> bool:
    path = repo / meta_rel_for(rel)
    try:
        path.unlink()
        log(f"[meta] removed {meta_rel_for(rel)}")
        return True
    except FileNotFoundError:
        return False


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


def signing_payload(entry: dict, destination_path: str) -> bytes:
    """Canonical bytes signed for one manifest entry.

    Must match `filesync::signing_payload` in src/wsanext.rs exactly.
    """
    lines = [
        SIGNING_SCHEME,
        str(destination_path),
        str(entry["path"]),
        str(entry["url"]),
        str(entry["version"]),
        str(entry["compression"]),
        str(int(entry["archive_size"])),
        str(entry["archive_sha256"]),
        str(int(entry["size"])),
        str(entry["sha256"]),
    ]
    return "\n".join(lines).encode("utf-8")


def reusable_signature(
    old_entry: dict | None,
    entry: dict,
    old_destination: str,
    destination: str,
) -> str | None:
    if old_destination != destination or not isinstance(old_entry, dict):
        return None
    if old_entry.get("signature_algorithm") != SIGNATURE_ALGORITHM:
        return None
    signature = old_entry.get("signature")
    if not isinstance(signature, str) or not signature:
        return None
    keys = (
        "name",
        "path",
        "url",
        "version",
        "compression",
        "archive_size",
        "archive_sha256",
        "size",
        "sha256",
    )
    if all(old_entry.get(key) == entry.get(key) for key in keys):
        return signature
    return None


class RsaSigner:
    """Sign canonical payload bytes with RSA PKCS#1 v1.5 SHA-256 via openssl."""

    def __init__(self) -> None:
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._key: Path | None = None
        self._openssl = os.environ.get("OPENSSL") or shutil.which("openssl")
        if not self._openssl:
            raise RuntimeError("openssl executable not found")
        pfx_b64 = (os.environ.get("SIGNING_PFX_BASE64") or "").strip()
        pfx_password = (os.environ.get("SIGNING_PFX_PASSWORD") or "").strip()
        key_pem = os.environ.get("SIGNING_KEY_PEM") or ""
        if pfx_b64:
            try:
                raw = base64.b64decode("".join(pfx_b64.split()), validate=True)
            except Exception as exc:
                raise RuntimeError(
                    f"SIGNING_PFX_BASE64 is not valid base64: {exc}"
                ) from exc
            self._tmp = tempfile.TemporaryDirectory(prefix="wsa-sign-")
            tmpdir = Path(self._tmp.name)
            pfx_path = tmpdir / "signing.pfx"
            pfx_path.write_bytes(raw)
            raw_key = tmpdir / "key_raw.pem"
            key_path = tmpdir / "key.pem"
            env = dict(os.environ)
            env["WSA_PFX_PASSWORD"] = pfx_password
            base_cmd = [
                self._openssl,
                "pkcs12",
                "-in",
                str(pfx_path),
                "-nocerts",
                "-nodes",
                "-passin",
                "env:WSA_PFX_PASSWORD",
                "-out",
                str(raw_key),
            ]
            proc = subprocess.run(
                base_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=env,
                text=True,
                errors="replace",
            )
            if proc.returncode != 0:
                legacy_cmd = base_cmd[:2] + ["-legacy"] + base_cmd[2:]
                proc2 = subprocess.run(
                    legacy_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    env=env,
                    text=True,
                    errors="replace",
                )
                if proc2.returncode != 0:
                    raise RuntimeError(
                        "openssl pkcs12 failed:\n"
                        + proc.stdout.strip()
                        + "\n"
                        + proc2.stdout.strip()
                    )
            proc = subprocess.run(
                [
                    self._openssl,
                    "pkey",
                    "-in",
                    str(raw_key),
                    "-out",
                    str(key_path),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            )
            if proc.returncode != 0 or not key_path.is_file():
                raise RuntimeError(
                    "openssl pkey failed:\n" + proc.stdout.strip()
                )
            self._key = key_path
        elif key_pem.strip():
            self._tmp = tempfile.TemporaryDirectory(prefix="wsa-sign-")
            key_path = Path(self._tmp.name) / "key.pem"
            key_path.write_text(key_pem, encoding="utf-8", newline="\n")
            self._key = key_path
        else:
            raise RuntimeError(
                "Signing key unavailable: set SIGNING_PFX_BASE64 and "
                "SIGNING_PFX_PASSWORD (or SIGNING_KEY_PEM)."
            )

    def sign(self, data: bytes) -> str:
        if self._key is None:
            raise RuntimeError("Signing key was not initialized")
        proc = subprocess.run(
            [self._openssl, "dgst", "-sha256", "-sign", str(self._key)],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                "openssl signing failed: "
                + proc.stderr.decode("utf-8", errors="replace").strip()
            )
        return base64.b64encode(proc.stdout).decode("ascii")

    def close(self) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
        self._key = None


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
        help="Compute changes but do not write manifest.json or sidecars",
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
    old_destination = str(manifest.get("destination_path") or "/")
    destination = old_destination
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

    removed: list[str] = []
    changed: list[tuple[str, str, str]] = []
    signer: RsaSigner | None = None
    signed_count = 0
    created_sidecars: list[str] = []

    def get_signer() -> RsaSigner:
        nonlocal signer
        if signer is None:
            signer = RsaSigner()
        return signer

    def ensure_signature(entry: dict, old_entry: dict | None) -> None:
        nonlocal signed_count
        existing = reusable_signature(old_entry, entry, old_destination, destination)
        if existing is not None:
            entry["signature_algorithm"] = SIGNATURE_ALGORITHM
            entry["signature"] = existing
            return
        entry["signature_algorithm"] = SIGNATURE_ALGORITHM
        entry["signature"] = get_signer().sign(signing_payload(entry, destination))
        signed_count += 1

    def delete_payload_entry(rel: str, remove_sidecar_file: bool) -> None:
        if rel in entries:
            entries.pop(rel, None)
            if rel in order:
                order.remove(rel)
            removed.append(rel)
        if remove_sidecar_file:
            remove_meta_sidecar(repo, rel)

    try:
        sevenzip: str | None = None
        if args.all:
            tracked = list_tracked_paths(repo)
            payload_tracked = [rel for rel in tracked if is_payload_path(rel)]
            payload_set = set(payload_tracked)
            for rel in list(order):
                if rel not in payload_set:
                    delete_payload_entry(rel, True)
            process_paths = sorted(payload_tracked)
            mode = "all"
        else:
            if not args.base:
                raise RuntimeError("--base is required unless --all is used")
            base_sha = resolve_commit(repo, args.base)
            head_sha = resolve_commit(repo, args.head)
            changes = list_changed_paths(repo, base_sha, head_sha)
            mode = f"{base_sha[:12]}..{head_sha[:12]}"
            process_paths = []
            for status, rel in changes:
                if is_meta_path(rel):
                    payload = payload_for_meta(rel)
                    if is_payload_path(payload) and (repo / payload).is_file():
                        process_paths.append(payload)
                    continue
                if status == "D":
                    delete_payload_entry(rel, True)
                    continue
                if not is_payload_path(rel):
                    continue
                if status in ("A", "M", "T", "C"):
                    process_paths.append(rel)
            # Preserve diff order but collapse duplicates (e.g. payload and
            # its metadata sidecar changed in the same push).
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
            seen_paths: set[str] = set()
            for rel in process_paths:
                rel = rel.replace("\\", "/")
                if rel in seen_paths:
                    continue
                seen_paths.add(rel)
                archive = ensure_real_file(repo, rel)
                metadata = inspect_archive(sevenzip, archive)
                old_entry = entries.get(rel)
                if not (repo / meta_rel_for(rel)).is_file():
                    created_sidecars.append(meta_rel_for(rel))
                version = ensure_meta_version(repo, rel, base_version)
                old_version = (
                    str(old_entry.get("version") or "")
                    if isinstance(old_entry, dict)
                    else ""
                )
                entry = make_entry(manifest, repo, rel, metadata, version, old_entry)
                ensure_signature(entry, old_entry)
                if old_entry is None:
                    new_paths.append(rel)
                entries[rel] = entry
                changed.append((rel, old_version or "(new)", version))

        if args.dry_run:
            # Sidecar files are only created when not dry-running.
            pass

        # Rebuild ordered list, preserving existing order and appending new
        # entries sorted by path.
        old_order = [
            str(entry["path"])
            for entry in files
            if str(entry["path"]) in entries and str(entry["path"]) not in new_paths
        ]
        order = old_order + sorted(
            [rel for rel in new_paths if rel in entries], key=lambda p: p.lower()
        )

        # Ensure every remaining entry has a valid signature (covers legacy
        # manifests when only support files changed).
        for rel in order:
            entry = entries[rel]
            if (
                entry.get("signature_algorithm") != SIGNATURE_ALGORITHM
                or not entry.get("signature")
            ):
                ensure_signature(entry, None)

        # Add/refresh top-level signing metadata.
        signing_info = {
            "scheme": SIGNING_SCHEME,
            "algorithm": SIGNATURE_ALGORITHM,
            "certificate_sha256": SIGNING_CERT_SHA256,
        }
        if manifest.get("signing") != signing_info:
            rebuilt: dict = {}
            for key, value in manifest.items():
                if key == "signing":
                    continue
                rebuilt[key] = value
                if key == "version":
                    rebuilt["signing"] = signing_info
            if "signing" not in rebuilt:
                rebuilt["signing"] = signing_info
            manifest = rebuilt

        manifest["files"] = [entries[rel] for rel in order if rel in entries]
        manifest["total_files"] = len(manifest["files"])
        manifest["total_bytes"] = sum(
            int(entry.get("size", 0)) for entry in manifest["files"]
        )
        manifest["stored_bytes"] = sum(
            int(entry.get("archive_size", 0)) for entry in manifest["files"]
        )

        new_text = serialize_manifest(manifest)
        manifest_changed = new_text != original_text
        if not args.dry_run:
            # Write newly created sidecars now; they were already recorded in
            # memory and written by ensure_meta_version above.
            if manifest_changed:
                write_manifest(manifest_path, new_text)
        else:
            # Dry-run must not leave newly created sidecars behind.
            for rel in created_sidecars:
                try:
                    (repo / rel).unlink()
                except FileNotFoundError:
                    pass

        for rel in removed:
            log(f"Removed: {rel}")
        for rel, old_version, new_version in changed:
            archive = entries[rel]
            log(
                f"Updated: {rel} | version {old_version} -> {new_version} | "
                f"archive {archive['archive_size']} bytes | file {archive['size']} bytes | "
                f"sha256 {archive['sha256']}"
            )
        if signed_count:
            log(f"Signed {signed_count} manifest entr{'y' if signed_count == 1 else 'ies'}.")
        if created_sidecars:
            log(f"Created {len(created_sidecars)} metadata sidecar file(s).")
        log(
            f"Manifest: {manifest['total_files']} files, "
            f"total_bytes={manifest['total_bytes']}, "
            f"stored_bytes={manifest['stored_bytes']} ({mode})"
        )
        if args.dry_run:
            log("Dry run: manifest.json and metadata sidecars were not modified.")
        elif manifest_changed or created_sidecars:
            log("manifest.json updated.")
        else:
            log("manifest.json is already up to date.")
        return 0
    finally:
        if signer is not None:
            signer.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
