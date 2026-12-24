#!/usr/bin/env python3
"""Automatically keep manifest.json in sync with signed payload archives.

Run by .github/workflows/update-manifest.yml on pushes to main. The private
signing key is NOT used here: only the public WSA Next code-signing certificate
is embedded below. For each added/modified payload file (a per-file 7z archive
stored under its original extension), the script expects a detached signature
file `<path>.sig` containing JSON metadata signed with the WSA Next certificate:

  {
    "scheme": "wsa-next-file-v2",
    "algorithm": "RSA-SHA256",
    "path": "system.vhdx",
    "modified_at": 1790000000,
    "compression": "7z",
    "archive_size": 405087184,
    "archive_sha256": "...",
    "size": 1098907648,
    "sha256": "...",
    "signature": "<base64 RSA-SHA256 signature>"
  }

The signature covers the canonical metadata including the file modification
date, both hashes and sizes. The script:

  * verifies the RSA signature with the embedded public key,
  * verifies the signed archive hash/size against the uploaded 7z file,
  * extracts the 7z archive and verifies the signed inner file hash/size,
  * updates manifest.json using those signed fields (no per-file `version`),
  * deletes the temporary `.sig` file after accepting it,
  * on any missing/invalid signature or hash mismatch, restores the previous
    payload from the pre-push commit and deletes the invalid upload/signature,
  * removes manifest entries for deleted payload files.

Only stdlib Python, `7z` and `openssl` are required.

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
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

MANIFEST_NAME = "manifest.json"
SIG_SUFFIX = ".sig"
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"

SIGNING_SCHEME = "wsa-next-file-v2"
SIGNATURE_ALGORITHM = "RSA-SHA256"
SIGNING_CERT_SHA256 = (
    "ada8ed0e09111719af946a8544352a015a3884fab83a169050007f7b17e0ec01"
)
SIGNING_PUBLIC_KEY_PEM = """-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAvpqkVHvh+A5ezAVTNvCU
DhAbtDM4iEjVucORpSoaRNEZw1hLlmoLBs8VKqZrrhiw4ahA/HxqgJfQDDEtUNKt
u3BAWALh8qRe1p+aFpK3/CgrPn83TDmE2cVb8ugffVo/7jagtJkUoVj7yi9iM4ON
AZSsNyWYtvcUc9jRHK75L/WxmoljmF+bNN+j1tl1wE1mTOcq9eALNe8UGEF0xhNt
UbswsHYQqBqb0pJxIjoeGYeGlivHu+QY2rCtFED8KLYwiigiW5lWnosGa3+yJMdS
js9Z/VvEq6Sf8tcW5e7vDQwgIpQYkOfn1+yVAgncFDFVAfvLa4EzEr7Nhya5aZzJ
h2kEvAUDF0GUxlT11flQpFYae8i1mE0jBZQo2p37h0IZXXhMnLFxMu0LhzM29yN0
CRHQL0hpwRgShrnHbOYDC/S0Yb3moYgD0EAo0Jx8NI1vK29PoJDFx87j66a0cvfl
wtwnBdKBNElGzWMdAZOdp1rlJsPNAmpASl/fo4VSqR1ZAgMBAAE=
-----END PUBLIC KEY-----
"""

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


def git_has_path(repo: Path, commit: str, rel: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{commit}:{rel}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0


def is_sig_path(rel: str) -> bool:
    return rel.endswith(SIG_SUFFIX)


def sig_rel_for(rel: str) -> str:
    return rel + SIG_SUFFIX


def payload_for_sig(rel: str) -> str:
    return rel[: -len(SIG_SUFFIX)]


def is_payload_path(rel: str) -> bool:
    """True for a payload path; signatures, docs and support files ignored."""
    if not rel or rel.endswith("/"):
        return False
    if is_sig_path(rel):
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


def signing_payload(destination_path: str, metadata: dict) -> bytes:
    """Canonical bytes signed by the local signing helper.

    Must match `filesync::signing_payload` in src/wsanext.rs exactly.
    """
    lines = [
        SIGNING_SCHEME,
        str(destination_path),
        str(metadata["path"]),
        str(int(metadata["modified_at"])),
        str(metadata["compression"]),
        str(int(metadata["archive_size"])),
        str(metadata["archive_sha256"]).lower(),
        str(int(metadata["size"])),
        str(metadata["sha256"]).lower(),
    ]
    return "\n".join(lines).encode("utf-8")


def require_int(data: dict, key: str, positive: bool) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f"Signature metadata field '{key}' must be an integer")
    if positive and value <= 0:
        raise RuntimeError(f"Signature metadata field '{key}' must be positive")
    if not positive and value < 0:
        raise RuntimeError(f"Signature metadata field '{key}' must be non-negative")
    return value


def require_sha256(data: dict, key: str) -> str:
    value = str(data.get(key) or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise RuntimeError(f"Signature metadata field '{key}' is not a valid SHA-256")
    return value


def load_signature_metadata(repo: Path, rel: str) -> dict:
    path = repo / sig_rel_for(rel)
    if not path.is_file():
        raise RuntimeError(
            "missing .sig file (sign the compressed archive locally before uploading)"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"invalid signature JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("signature file must contain a JSON object")
    if data.get("scheme") != SIGNING_SCHEME:
        raise RuntimeError(f"signature scheme must be {SIGNING_SCHEME}")
    if data.get("algorithm") != SIGNATURE_ALGORITHM:
        raise RuntimeError(f"signature algorithm must be {SIGNATURE_ALGORITHM}")
    sig_path = str(data.get("path") or "").replace("\\", "/")
    if sig_path != rel:
        raise RuntimeError(
            f"signature path '{sig_path}' does not match payload path '{rel}'"
        )
    compression = str(data.get("compression") or "")
    if compression != "7z":
        raise RuntimeError("signature compression must be 7z")
    signature = str(data.get("signature") or "")
    if not signature:
        raise RuntimeError("signature value is missing")
    try:
        raw_sig = base64.b64decode("".join(signature.split()), validate=True)
    except Exception as exc:
        raise RuntimeError(f"signature is not valid base64: {exc}") from exc
    if not raw_sig:
        raise RuntimeError("signature value is empty")
    return {
        "scheme": SIGNING_SCHEME,
        "algorithm": SIGNATURE_ALGORITHM,
        "path": rel,
        "modified_at": require_int(data, "modified_at", positive=True),
        "compression": compression,
        "archive_size": require_int(data, "archive_size", positive=True),
        "archive_sha256": require_sha256(data, "archive_sha256"),
        "size": require_int(data, "size", positive=False),
        "sha256": require_sha256(data, "sha256"),
        "signature": signature,
    }


class SignatureVerifier:
    """Verify RSA-SHA256 signatures using openssl and the embedded public key."""

    def __init__(self) -> None:
        self._openssl = os.environ.get("OPENSSL") or shutil.which("openssl")
        if not self._openssl:
            raise RuntimeError("openssl executable not found")
        self._tmp = tempfile.TemporaryDirectory(prefix="wsa-verify-")
        self._dir = Path(self._tmp.name)
        self._pub = self._dir / "public.pem"
        self._msg = self._dir / "payload.bin"
        self._sig = self._dir / "signature.bin"
        self._pub.write_text(SIGNING_PUBLIC_KEY_PEM, encoding="utf-8", newline="\n")

    def verify(self, data: bytes, signature_b64: str) -> bool:
        try:
            raw = base64.b64decode("".join(signature_b64.split()), validate=True)
        except Exception:
            return False
        if not raw:
            return False
        self._msg.write_bytes(data)
        self._sig.write_bytes(raw)
        proc = subprocess.run(
            [
                self._openssl,
                "dgst",
                "-sha256",
                "-verify",
                str(self._pub),
                "-signature",
                str(self._sig),
                str(self._msg),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        return proc.returncode == 0

    def close(self) -> None:
        self._tmp.cleanup()


def make_entry(
    manifest: dict,
    repo: Path,
    rel: str,
    signed: dict,
    old_entry: dict | None,
) -> dict:
    return {
        "name": Path(rel.replace("\\", "/")).name,
        "path": rel,
        "url": build_url(repo, manifest, rel, old_entry),
        "modified_at": int(signed["modified_at"]),
        "compression": "7z",
        "archive_size": int(signed["archive_size"]),
        "archive_sha256": str(signed["archive_sha256"]).lower(),
        "size": int(signed["size"]),
        "sha256": str(signed["sha256"]).lower(),
        "signature_algorithm": SIGNATURE_ALGORITHM,
        "signature": str(signed["signature"]),
    }


def entry_metadata(entry: dict) -> dict:
    return {
        "path": str(entry["path"]),
        "modified_at": int(entry["modified_at"]),
        "compression": str(entry.get("compression") or "7z"),
        "archive_size": int(entry["archive_size"]),
        "archive_sha256": str(entry["archive_sha256"]).lower(),
        "size": int(entry["size"]),
        "sha256": str(entry["sha256"]).lower(),
        "signature": str(entry["signature"]),
    }


def remove_sig_file(repo: Path, rel: str) -> bool:
    path = repo / sig_rel_for(rel)
    try:
        path.unlink()
        log(f"[sig] removed temporary {sig_rel_for(rel)}")
        return True
    except FileNotFoundError:
        return False


def lfs_smudge(repo: Path, rel: str, pointer: bytes, base_sha: str) -> bytes:
    """Convert an LFS pointer blob into its real file content."""
    fetch = subprocess.run(
        ["git", "-C", str(repo), "lfs", "fetch", "origin", base_sha, f"--include={rel}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    if fetch.returncode != 0:
        log(f"[reject] git lfs fetch for {rel}: {fetch.stdout.strip()}")
    proc = subprocess.run(
        ["git", "-C", str(repo), "lfs", "smudge", rel],
        input=pointer,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git lfs smudge failed for {rel}: {stderr}")
    if proc.stdout.startswith(LFS_POINTER_PREFIX):
        raise RuntimeError(f"git lfs smudge did not resolve LFS pointer for {rel}")
    return proc.stdout


def restore_from_base(repo: Path, rel: str, base_sha: str) -> None:
    """Restore the pre-push payload, or delete a newly added invalid file."""
    if git_has_path(repo, base_sha, rel):
        proc = subprocess.run(
            ["git", "-C", str(repo), "show", f"{base_sha}:{rel}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"git show {base_sha[:12]}:{rel} failed: {stderr}")
        content = proc.stdout
        if content.startswith(LFS_POINTER_PREFIX):
            content = lfs_smudge(repo, rel, content, base_sha)
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        log(f"[reject] restored previous payload for {rel}")
    else:
        path = repo / rel
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        log(f"[reject] deleted invalid new upload {rel}")


def verify_sig_and_archive(
    repo: Path,
    rel: str,
    destination: str,
    verifier: SignatureVerifier,
    sevenzip: str,
) -> tuple[dict, dict]:
    signed = load_signature_metadata(repo, rel)
    canonical = signing_payload(destination, signed)
    if not verifier.verify(canonical, signed["signature"]):
        raise RuntimeError("RSA-SHA256 signature verification failed")
    archive = ensure_real_file(repo, rel)
    actual = inspect_archive(sevenzip, archive)
    if int(signed["archive_size"]) != int(actual["archive_size"]):
        raise RuntimeError(
            f"Signed archive_size {signed['archive_size']} != actual {actual['archive_size']}"
        )
    if signed["archive_sha256"] != str(actual["archive_sha256"]).lower():
        raise RuntimeError("Signed archive_sha256 does not match uploaded 7z file")
    if int(signed["size"]) != int(actual["size"]):
        raise RuntimeError(
            f"Signed extracted size {signed['size']} != actual {actual['size']}"
        )
    if signed["sha256"] != str(actual["sha256"]).lower():
        raise RuntimeError("Signed extracted sha256 does not match archive contents")
    return signed, actual


def verify_existing_entry(
    repo: Path,
    rel: str,
    entry: dict,
    destination: str,
    verifier: SignatureVerifier,
    sevenzip: str,
) -> None:
    signed = entry_metadata(entry)
    canonical = signing_payload(destination, signed)
    if not verifier.verify(canonical, signed["signature"]):
        raise RuntimeError("existing manifest signature verification failed")
    archive = ensure_real_file(repo, rel)
    actual = inspect_archive(sevenzip, archive)
    if int(signed["archive_size"]) != int(actual["archive_size"]):
        raise RuntimeError("existing manifest archive_size mismatch")
    if signed["archive_sha256"] != str(actual["archive_sha256"]).lower():
        raise RuntimeError("existing manifest archive_sha256 mismatch")
    if int(signed["size"]) != int(actual["size"]):
        raise RuntimeError("existing manifest size mismatch")
    if signed["sha256"] != str(actual["sha256"]).lower():
        raise RuntimeError("existing manifest sha256 mismatch")


def verify_manifest_signatures(
    entries: dict[str, dict],
    destination: str,
    verifier: SignatureVerifier,
) -> list[tuple[str, str]]:
    """Verify the RSA signature of every existing manifest entry."""
    bad: list[tuple[str, str]] = []
    for rel, entry in entries.items():
        try:
            if str(entry.get("signature_algorithm") or "") != SIGNATURE_ALGORITHM:
                raise RuntimeError("unexpected signature_algorithm")
            signed = entry_metadata(entry)
            canonical = signing_payload(destination, signed)
            if not verifier.verify(canonical, signed["signature"]):
                raise RuntimeError("RSA-SHA256 signature verification failed")
        except Exception as exc:
            bad.append((rel, str(exc)))
    return bad


def load_manifest_from_commit(repo: Path, commit: str) -> dict:
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:{MANIFEST_NAME}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git show {commit[:12]}:{MANIFEST_NAME} failed: {stderr}")
    try:
        data = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"invalid base manifest JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise RuntimeError("base manifest.json must be an object with a 'files' array")
    return data


def serialize_manifest(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def write_manifest(path: Path, content: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify signed payload uploads and update manifest.json."
    )
    parser.add_argument("--base", help="Base commit/ref to compare against")
    parser.add_argument("--head", default="HEAD", help="Head commit/ref (default: HEAD)")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Rebuild/verify metadata for every tracked payload archive",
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
        help="Verify but do not write manifest.json or restore/delete files",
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

    destination = str(manifest.get("destination_path") or "/")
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
    changed: list[tuple[str, str]] = []
    new_paths: list[str] = []
    rejected: list[tuple[str, str]] = []
    verifier: SignatureVerifier | None = None
    sevenzip: str | None = None

    def get_verifier() -> SignatureVerifier:
        nonlocal verifier
        if verifier is None:
            verifier = SignatureVerifier()
        return verifier

    def get_7zip() -> str:
        nonlocal sevenzip
        if sevenzip is None:
            sevenzip = find_7zip(args.sevenzip)
        return sevenzip

    try:
        if args.all:
            tracked = list_tracked_paths(repo)
            payload_tracked = [rel for rel in tracked if is_payload_path(rel)]
            payload_set = set(payload_tracked)
            for rel in list(order):
                if rel not in payload_set:
                    entries.pop(rel, None)
                    if rel in order:
                        order.remove(rel)
                    removed.append(rel)
                    if not args.dry_run:
                        remove_sig_file(repo, rel)
            process_paths = sorted(payload_tracked)
            mode = "all"
            base_sha = None
        else:
            if not args.base:
                raise RuntimeError("--base is required unless --all is used")
            base_sha = resolve_commit(repo, args.base)
            head_sha = resolve_commit(repo, args.head)
            bad_entries = verify_manifest_signatures(entries, destination, get_verifier())
            if bad_entries:
                for rel, reason in bad_entries:
                    log(f"[reject] manifest entry {rel}: {reason}")
                base_manifest = load_manifest_from_commit(repo, base_sha)
                base_dest = str(base_manifest.get("destination_path") or "/")
                base_files = list(base_manifest["files"])
                base_entries: dict[str, dict] = {}
                base_order: list[str] = []
                for entry in base_files:
                    if not isinstance(entry, dict) or "path" not in entry:
                        raise RuntimeError("base manifest.json contains an invalid entry")
                    rel = str(entry["path"])
                    if rel in base_entries:
                        raise RuntimeError(f"Duplicate base manifest path: {rel}")
                    base_entries[rel] = entry
                    base_order.append(rel)
                base_bad = verify_manifest_signatures(
                    base_entries, base_dest, get_verifier()
                )
                if base_bad:
                    details = "; ".join(f"{rel}: {reason}" for rel, reason in base_bad[:5])
                    raise RuntimeError(f"base manifest signatures are invalid: {details}")
                manifest = base_manifest
                destination = base_dest
                files = base_files
                entries = base_entries
                order = base_order
                log("[reject] restored manifest.json entries from base commit")
            mode = f"{base_sha[:12]}..{head_sha[:12]}"
            changes = list_changed_paths(repo, base_sha, head_sha)
            process_paths = []
            for status, rel in changes:
                if is_sig_path(rel):
                    payload = payload_for_sig(rel)
                    if is_payload_path(payload):
                        if (repo / payload).is_file():
                            process_paths.append(payload)
                        else:
                            if not args.dry_run:
                                try:
                                    (repo / rel).unlink()
                                except FileNotFoundError:
                                    pass
                    continue
                if status == "D":
                    if rel in entries:
                        entries.pop(rel, None)
                        if rel in order:
                            order.remove(rel)
                        removed.append(rel)
                    if not args.dry_run:
                        remove_sig_file(repo, rel)
                    continue
                if not is_payload_path(rel):
                    continue
                if status in ("A", "M", "T", "C"):
                    process_paths.append(rel)
            seen: set[str] = set()
            deduped: list[str] = []
            for rel in process_paths:
                if rel not in seen:
                    seen.add(rel)
                    deduped.append(rel)
            process_paths = deduped

        for rel in process_paths:
            rel = rel.replace("\\", "/")
            old_entry = entries.get(rel)
            try:
                if args.all and not (repo / sig_rel_for(rel)).is_file():
                    if old_entry is None:
                        raise RuntimeError(
                            "no .sig file and no existing signed manifest entry"
                        )
                    verify_existing_entry(
                        repo,
                        rel,
                        old_entry,
                        destination,
                        get_verifier(),
                        get_7zip(),
                    )
                    continue
                signed, _actual = verify_sig_and_archive(
                    repo,
                    rel,
                    destination,
                    get_verifier(),
                    get_7zip(),
                )
                entry = make_entry(manifest, repo, rel, signed, old_entry)
                if old_entry is None:
                    new_paths.append(rel)
                entries[rel] = entry
                changed.append((rel, f"modified_at={entry['modified_at']}"))
                if not args.dry_run:
                    remove_sig_file(repo, rel)
            except Exception as exc:
                reason = str(exc)
                rejected.append((rel, reason))
                log(f"[reject] {rel}: {reason}")
                if not args.dry_run:
                    remove_sig_file(repo, rel)
                    if base_sha is not None:
                        restore_from_base(repo, rel, base_sha)
                    elif old_entry is None:
                        try:
                            (repo / rel).unlink()
                        except FileNotFoundError:
                            pass

        old_order = [
            str(entry["path"])
            for entry in files
            if str(entry["path"]) in entries and str(entry["path"]) not in new_paths
        ]
        order = old_order + sorted(
            [rel for rel in new_paths if rel in entries], key=lambda p: p.lower()
        )

        signing_info = {
            "scheme": SIGNING_SCHEME,
            "algorithm": SIGNATURE_ALGORITHM,
            "certificate_sha256": SIGNING_CERT_SHA256,
        }
        manifest_files = [entries[rel] for rel in order if rel in entries]
        top_keys = [
            "schema_version",
            "name",
            "channel",
            "release_name",
            "android_version",
            "architecture",
            "wsa_build",
            "base_url",
            "destination_path",
            "total_files",
            "total_bytes",
            "stored_bytes",
            "compression",
        ]
        ordered_top: dict = {}
        for key in top_keys:
            if key == "schema_version":
                ordered_top[key] = 2
            elif key == "name":
                if key in manifest:
                    ordered_top[key] = manifest[key]
                ordered_top["signing"] = signing_info
            elif key in manifest:
                ordered_top[key] = manifest[key]
        if "signing" not in ordered_top:
            ordered_top["signing"] = signing_info
        for key, value in manifest.items():
            if key in ("version", "files", "signing") or key in ordered_top:
                continue
            ordered_top[key] = value
        ordered_top["files"] = manifest_files
        ordered_top["total_files"] = len(manifest_files)
        ordered_top["total_bytes"] = sum(
            int(entry.get("size", 0)) for entry in manifest_files
        )
        ordered_top["stored_bytes"] = sum(
            int(entry.get("archive_size", 0)) for entry in manifest_files
        )
        manifest = ordered_top

        new_text = serialize_manifest(manifest)
        manifest_changed = new_text != original_text
        if manifest_changed and not args.dry_run:
            write_manifest(manifest_path, new_text)

        for rel in removed:
            log(f"Removed: {rel}")
        for rel, detail in changed:
            entry = entries[rel]
            log(
                f"Updated: {rel} | {detail} | archive {entry['archive_size']} bytes | "
                f"file {entry['size']} bytes | sha256 {entry['sha256']}"
            )
        if rejected:
            log(f"Rejected {len(rejected)} invalid upload(s); previous state restored.")
        log(
            f"Manifest: {manifest['total_files']} files, "
            f"total_bytes={manifest['total_bytes']}, "
            f"stored_bytes={manifest['stored_bytes']} ({mode})"
        )
        if args.dry_run:
            log("Dry run: manifest.json and files were not modified.")
        elif manifest_changed or changed or rejected or removed:
            log("manifest.json/repository state updated.")
        else:
            log("manifest.json is already up to date.")
        return 0
    finally:
        if verifier is not None:
            verifier.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
