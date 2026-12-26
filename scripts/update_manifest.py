#!/usr/bin/env python3
"""Keep manifest.json in sync with file-signed payload containers.

Run by .github/workflows/update-manifest.yml on pushes to main. The private
signing key is NOT used here: only the public WSA Next code-signing certificate
(RSA modulus) is embedded below.

Every payload file stored in the repository is a 7z archive with a custom
signed outer footer appended:

  [7z archive core bytes]
  [outer metadata JSON (UTF-8)]
  [file signature (RSA-SHA256, 384 bytes)]
  [u32 LE metadata length]
  [u32 LE signature length]
  [ASCII magic "WSANXTF2"]

Outer metadata JSON contains ONLY basic info + version (no certificate, no
public key, no thumbprint, no hashes, no signature fields, no algorithm field).
New uploads also carry an explicit boolean `critical` flag (older 7-field
footers without it remain valid and default to non-critical). The manifest may
also carry an optional top-level string `update_message` shown by WSA Next's
embedded client update dialog (preserved/validated here, not per-file signed):

  {
    "name": "system.vhdx",
    "destination_path": "/",
    "path": "system.vhdx",
    "version": "1.2",
    "product_version": "2407.40000.4.0",
    "compression": "7z",
    "size": 1098907648,
    "critical": false
  }

One file-level signature is stored in the footer (not in JSON):

  * file signature = RSA-SHA256(canonical outer metadata || 7z core bytes)
    implemented as SHA256(7z core bytes || canonical outer metadata)
  * canonical outer metadata is the 7-line field list, plus an 8th line
    (`true` or `false`) when the signed `critical` field is present

The GitHub Action never decompresses archives and never stores file hashes,
signatures or certificate data in manifest.json. It reads the outer footer
directly from the end of the uploaded file, verifies the RSA file signature
against the embedded public key, verifies that the signed path/destination
match the repository location, and updates manifest.json using only the
signed basic metadata plus container size.

On any invalid/missing footer, bad signature, or path mismatch the upload is
rejected: the previous payload is restored from the base commit (including
Git LFS), a newly added invalid file is deleted, and manifest.json is left
unchanged for that file.

Only the Python standard library is required (plus git / git-lfs for LFS
checkout).

Usage:
  python scripts/update_manifest.py --base <sha> --head <sha>
  python scripts/update_manifest.py --all
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import struct
import subprocess
import sys
import urllib.parse
from pathlib import Path

MANIFEST_NAME = "manifest.json"
SEVEN_ZIP_SIGNATURE = b"7z\xbc\xaf\x27\x1c"
LFS_POINTER_PREFIX = b"version https://git-lfs.github.com/spec/v1"

# File-level signed footer magic (new format, verifies with embedded public key).
WSANXTF2_MAGIC = b"WSANXTF2"
OUTER_SCHEME = "wsa-next-outer-v1"
SIGNING_MODULUS_HEX = (
    "be9aa4547be1f80e5ecc055336f0940e101bb433388848d5b9c391a52a1a44d1"
    "19c3584b966a0b06cf152aa66bae18b0e1a840fc7c6a8097d00c312d50d2adbb"
    "70405802e1f2a45ed69f9a1692b7fc282b3e7f374c3984d9c55bf2e81f7d5a3f"
    "ee36a0b49914a158fbca2f6233838d0194ac372598b6f71473d8d11caef92ff5"
    "b19a8963985f9b34dfa3d6d975c04d664ce72af5e00b35ef14184174c6136d51"
    "bb30b07610a81a9bd29271223a1e198786962bc7bbe418dab0ad1440fc28b630"
    "8a28225b99569e8b066b7fb224c7528ecf59fd5bc4aba49ff2d716e5eeef0d0c"
    "2022941890e7e7d7ec950209dc14315501fbcb6b813312becd8726b9699cc987"
    "6904bc0503174194c654f5d5f950a4561a7bc8b5984d23059428da9dfb874219"
    "5d784c9cb17132ed0b873336f723740911d02f4869c1181286b9c76ce6030bf4"
    "b461bde6a18803d04028d09c7c348d6f2b6f4fa090c5c7cee3eba6b472f7e5c2"
    "dc2705d281344946cd631d01939da75ae526c3cd026a404a5fdfa38552a91d59"
)
SIGNING_EXPONENT = 65537
RSA_SIGNATURE_SIZE = 384
SHA256_DIGEST_INFO_PREFIX = bytes.fromhex(
    "3031300d060960864801650304020105000420"
)
FOOTER_TRAILER_SIZE = 16  # u32 meta_len + u32 sig_len + 8-byte magic
MIN_METADATA_SIZE = 2
MAX_METADATA_SIZE = 1024 * 1024
STREAM_CHUNK = 1024 * 1024

# Outer metadata JSON must contain exactly these fields (no hashes, no
# signatures, no certificate/public key/thumbprint, no algorithm/scheme).
OUTER_REQUIRED_FIELDS = {
    "name",
    "destination_path",
    "path",
    "version",
    "product_version",
    "compression",
    "size",
}
# Optional outer metadata fields (legacy footers may omit these).
OUTER_OPTIONAL_FIELDS = {
    "critical",
}
FORBIDDEN_METADATA_FIELDS = {
    "metadata_version",
    "scheme",
    "signature_algorithm",
    "certificate",
    "public_key",
    "thumbprint",
    "certificate_sha256",
    "sha256",
    "archive_sha256",
    "modified_at",
    "signature",
    "metadata_signature",
    "content_signature",
}
# New manifest file entries must contain only basic details + version.
# destination_path belongs only at manifest top level; entry path carries its
# relative folder structure (for example amd64/msvcp140.dll or Tools/kernel).
ENTRY_ALLOWED_FIELDS = [
    "name",
    "path",
    "url",
    "version",
    "product_version",
    "compression",
    "size",
    "archive_size",
    "critical",
]
FORBIDDEN_ENTRY_FIELDS = {
    "destination_path",
    "sha256",
    "archive_sha256",
    "modified_at",
    "signature",
    "signature_algorithm",
    "metadata_signature",
    "content_signature",
    "certificate",
    "certificate_sha256",
    "certificate_thumbprint",
    "public_key",
    "metadata_version",
    "scheme",
}
FORBIDDEN_TOP_FIELDS = {"schema_version", "signing", "version"}

COMPRESSION_INFO = {
    "format": "7z",
    "method": "LZMA2",
    "level": "7",
    "options": "-mx=7 -mmt=4 -md=32m",
    "layout": "per-file",
    "rename": "archive-uses-original-filename-and-extension",
}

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


def log(message: str) -> None:
    print(message, flush=True)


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


def is_payload_path(rel: str) -> bool:
    """True for a payload path; docs and support files are ignored."""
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
    return [part.decode("utf-8", errors="replace") for part in out.split(b"\0") if part]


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
            raise RuntimeError(f"git lfs pull failed for {rel}:\n{proc.stdout.strip()}")
        if is_lfs_pointer(path):
            raise RuntimeError(f"{rel} is still a Git LFS pointer after git lfs pull")
    return path


# ---------------------------------------------------------------------------
# RSA-SHA256 verification using the embedded public certificate modulus.
# ---------------------------------------------------------------------------
_MODULUS = int(SIGNING_MODULUS_HEX, 16)


def rsa_verify_digest(digest: bytes, signature: bytes) -> bool:
    if len(digest) != 32 or len(signature) != RSA_SIGNATURE_SIZE:
        return False
    s = int.from_bytes(signature, "big")
    if s <= 0 or s >= _MODULUS:
        return False
    em = pow(s, SIGNING_EXPONENT, _MODULUS).to_bytes(RSA_SIGNATURE_SIZE, "big")
    digest_info = SHA256_DIGEST_INFO_PREFIX + digest
    pad_len = RSA_SIGNATURE_SIZE - 3 - len(digest_info)
    if pad_len < 8:
        return False
    expected = b"\x00\x01" + (b"\xff" * pad_len) + b"\x00" + digest_info
    return hmac.compare_digest(em, expected)


# ---------------------------------------------------------------------------
# Footer parsing / verification (no extraction or decompression).
# ---------------------------------------------------------------------------
def read_exact_at(handle, offset: int, length: int) -> bytes:
    handle.seek(offset)
    data = handle.read(length)
    if len(data) != length:
        raise RuntimeError("unexpected end of file while reading footer")
    return data


def parse_u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def outer_canonical(
    destination_path: str,
    path: str,
    version: str,
    product_version: str,
    compression: str,
    size: int,
    critical: bool | None = None,
) -> bytes:
    lines = [
        OUTER_SCHEME,
        destination_path,
        path,
        version,
        product_version,
        compression,
        str(size),
    ]
    if critical is not None:
        lines.append("true" if critical else "false")
    return "\n".join(lines).encode("utf-8")


def parse_outer_footer(path: Path) -> dict:
    """Read the file-level signed outer footer (WSANXTF2)."""
    size = path.stat().st_size
    if size < len(SEVEN_ZIP_SIGNATURE) + FOOTER_TRAILER_SIZE:
        raise RuntimeError("file is too small to contain a signed outer footer")
    with path.open("rb") as handle:
        head = handle.read(len(SEVEN_ZIP_SIGNATURE))
        if head != SEVEN_ZIP_SIGNATURE:
            raise RuntimeError("file is not a 7z container (missing 7z signature)")
        trailer = read_exact_at(handle, size - FOOTER_TRAILER_SIZE, FOOTER_TRAILER_SIZE)
        if trailer[8:] != WSANXTF2_MAGIC:
            raise RuntimeError("file-level signed outer footer magic (WSANXTF2) is missing")
        meta_len = parse_u32(trailer, 0)
        sig_len = parse_u32(trailer, 4)
        if not (MIN_METADATA_SIZE <= meta_len <= MAX_METADATA_SIZE):
            raise RuntimeError(f"invalid outer metadata length {meta_len}")
        if sig_len != RSA_SIGNATURE_SIZE:
            raise RuntimeError(f"invalid outer file signature length {sig_len}")
        footer_size = meta_len + sig_len + FOOTER_TRAILER_SIZE
        if footer_size > size:
            raise RuntimeError("outer footer length exceeds file size")
        footer = read_exact_at(handle, size - footer_size, footer_size)
        core_size = size - footer_size
        if core_size < len(SEVEN_ZIP_SIGNATURE):
            raise RuntimeError("7z archive core is empty")
        meta_bytes = footer[:meta_len]
        file_sig = footer[meta_len : meta_len + sig_len]
    try:
        metadata = json.loads(meta_bytes.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"outer metadata is not valid JSON: {exc}") from exc
    if not isinstance(metadata, dict):
        raise RuntimeError("outer metadata must be a JSON object")
    return {
        "file_size": size,
        "core_size": core_size,
        "metadata": metadata,
        "metadata_bytes": meta_bytes,
        "file_signature": file_sig,
    }


def require_meta_str(metadata: dict, key: str) -> str:
    value = metadata.get(key)
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"outer metadata field '{key}' must be a non-empty string")
    return value


def require_meta_int(metadata: dict, key: str) -> int:
    value = metadata.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RuntimeError(f"outer metadata field '{key}' must be a non-negative integer")
    return value


def validate_outer_metadata(metadata: dict, rel: str, destination: str) -> dict:
    keys = set(metadata.keys())
    forbidden = keys & FORBIDDEN_METADATA_FIELDS
    if forbidden:
        raise RuntimeError(
            "outer metadata contains forbidden field(s): "
            + ", ".join(sorted(forbidden))
        )
    missing = OUTER_REQUIRED_FIELDS - keys
    if missing:
        raise RuntimeError(
            "outer metadata is missing field(s): " + ", ".join(sorted(missing))
        )
    allowed = OUTER_REQUIRED_FIELDS | OUTER_OPTIONAL_FIELDS
    extra = keys - allowed
    if extra:
        raise RuntimeError(
            "outer metadata contains unexpected field(s): " + ", ".join(sorted(extra))
        )
    critical: bool | None = None
    if "critical" in metadata:
        critical_value = metadata["critical"]
        if not isinstance(critical_value, bool):
            raise RuntimeError("outer metadata field 'critical' must be a boolean")
        critical = critical_value
    name = require_meta_str(metadata, "name")
    if name != Path(rel).name:
        raise RuntimeError(
            f"outer metadata name '{name}' does not match repository file name '{Path(rel).name}'"
        )
    if require_meta_str(metadata, "compression") != "7z":
        raise RuntimeError("outer metadata compression must be 7z")
    path = require_meta_str(metadata, "path").replace("\\", "/").lstrip("/")
    if path != rel:
        raise RuntimeError(
            f"outer metadata path '{path}' does not match repository path '{rel}'"
        )
    dest = require_meta_str(metadata, "destination_path")
    if dest != destination:
        raise RuntimeError(
            f"outer metadata destination_path '{dest}' does not match manifest '{destination}'"
        )
    version = require_meta_str(metadata, "version")
    product_version = require_meta_str(metadata, "product_version")
    size = require_meta_int(metadata, "size")
    return {
        "name": name,
        "path": path,
        "destination_path": dest,
        "version": version,
        "product_version": product_version,
        "compression": "7z",
        "size": size,
        "critical": critical,
    }


def verify_outer_container(path: Path, rel: str, destination: str) -> dict:
    """Verify the uploaded container's file-level signature and metadata."""
    parsed = parse_outer_footer(path)
    fields = validate_outer_metadata(parsed["metadata"], rel, destination)
    canonical = outer_canonical(
        fields["destination_path"],
        fields["path"],
        fields["version"],
        fields["product_version"],
        fields["compression"],
        fields["size"],
        fields["critical"],
    )
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        remaining = parsed["core_size"]
        while remaining > 0:
            chunk = handle.read(min(STREAM_CHUNK, remaining))
            if not chunk:
                raise RuntimeError("unexpected end of file while reading 7z core")
            digest.update(chunk)
            remaining -= len(chunk)
    digest.update(canonical)
    if not rsa_verify_digest(digest.digest(), parsed["file_signature"]):
        raise RuntimeError("outer file RSA signature verification failed")
    return {
        "file_size": parsed["file_size"],
        "core_size": parsed["core_size"],
        "metadata": parsed["metadata"],
        "fields": fields,
    }


# ---------------------------------------------------------------------------
# Manifest helpers.
# ---------------------------------------------------------------------------
def uses_lfs_url(repo: Path, rel: str, old_entry: dict | None = None) -> bool:
    """True when the committed repository blob is a Git LFS pointer.

    Checking the actual blob avoids guessing from .gitattributes: a path can
    match an LFS rule while still being stored as a regular Git blob (for
    example a small pre-existing file that has not been converted yet).
    """
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "blob", f"HEAD:{rel}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if proc.returncode == 0:
        return proc.stdout.startswith(LFS_POINTER_PREFIX)
    old_url = old_entry.get("url", "") if isinstance(old_entry, dict) else ""
    return "media.githubusercontent.com" in old_url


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
        return media_base + encoded_path + "?download=1"
    return base + encoded_path


def make_entry(
    manifest: dict,
    repo: Path,
    rel: str,
    verified: dict,
    old_entry: dict | None,
) -> dict:
    fields = verified["fields"]
    entry = {
        "name": Path(rel).name,
        "path": rel,
        "url": build_url(repo, manifest, rel, old_entry),
        "version": fields["version"],
        "product_version": fields["product_version"],
        "compression": fields["compression"],
        "size": int(fields["size"]),
        "archive_size": int(verified["file_size"]),
        "critical": bool(fields.get("critical")),
    }
    for key in entry:
        if key not in ENTRY_ALLOWED_FIELDS or key in FORBIDDEN_ENTRY_FIELDS:
            raise RuntimeError(f"internal error: forbidden entry field generated: {key}")
    return entry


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


def parse_manifest_entries(manifest: dict) -> tuple[dict[str, dict], list[str]]:
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("manifest.json must contain a 'files' array")
    entries: dict[str, dict] = {}
    order: list[str] = []
    for entry in files:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise RuntimeError("manifest.json contains an invalid file entry")
        rel = entry["path"]
        if rel in entries:
            raise RuntimeError(f"Duplicate manifest path: {rel}")
        entries[rel] = entry
        order.append(rel)
    return entries, order


def clean_manifest_entries(entries: dict[str, dict], order: list[str]) -> int:
    """Strip legacy signature/hash/certificate fields from every entry.

    Only the minimal allowed schema is kept so manifest.json never carries a
    signature schema; file signatures live only in the payload footers and are
    verified locally with the certificate embedded in WSA Next.
    """
    cleaned_count = 0
    for rel in order:
        entry = entries.get(rel)
        if not isinstance(entry, dict):
            continue
        removed_keys = sorted(
            key
            for key in entry
            if key not in ENTRY_ALLOWED_FIELDS or key in FORBIDDEN_ENTRY_FIELDS
        )
        if not removed_keys:
            continue
        entries[rel] = {
            key: entry[key]
            for key in ENTRY_ALLOWED_FIELDS
            if key in entry and key not in FORBIDDEN_ENTRY_FIELDS
        }
        cleaned_count += len(removed_keys)
        log(
            f"[clean] {rel}: removed legacy manifest field(s): "
            + ", ".join(removed_keys)
        )
    return cleaned_count


def serialize_manifest(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def write_manifest(path: Path, content: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def refresh_entry_urls(
    repo: Path,
    manifest: dict,
    entries: dict[str, dict],
    skip: set[str],
) -> None:
    """Keep every manifest URL aligned with how the blob is stored (Git vs LFS)."""
    for rel, entry in entries.items():
        if rel in skip or not isinstance(entry, dict):
            continue
        new_url = build_url(repo, manifest, rel, entry)
        old_url = entry.get("url")
        if old_url != new_url:
            entry["url"] = new_url
            log(f"[url] {rel}: {old_url} -> {new_url}")


def build_manifest(
    manifest: dict,
    entries: dict[str, dict],
    order: list[str],
    new_paths: list[str],
) -> dict:
    old_order = [
        rel
        for rel in order
        if rel in entries and rel not in set(new_paths)
    ]
    final_order = old_order + sorted(
        [rel for rel in new_paths if rel in entries], key=lambda p: p.lower()
    )
    manifest_files = [entries[rel] for rel in final_order if rel in entries]
    total_files = len(manifest_files)
    total_bytes = sum(int(entry.get("size") or 0) for entry in manifest_files)
    stored_bytes = sum(int(entry.get("archive_size") or 0) for entry in manifest_files)
    top_keys = [
        "name",
        "channel",
        "release_name",
        "update_message",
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
        if key == "total_files":
            ordered_top[key] = total_files
        elif key == "total_bytes":
            ordered_top[key] = total_bytes
        elif key == "stored_bytes":
            ordered_top[key] = stored_bytes
        elif key == "compression":
            ordered_top[key] = dict(COMPRESSION_INFO)
        elif key in manifest:
            ordered_top[key] = manifest[key]
    for key, value in manifest.items():
        if key in ("files",) or key in ordered_top or key in FORBIDDEN_TOP_FIELDS:
            continue
        ordered_top[key] = value
    ordered_top["files"] = manifest_files
    return ordered_top


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify file-signed payload containers and update manifest.json."
    )
    parser.add_argument("--base", help="Base commit/ref to compare against")
    parser.add_argument("--head", default="HEAD", help="Head commit/ref (default: HEAD)")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Verify every tracked payload container and rebuild manifest.json",
    )
    parser.add_argument(
        "--repo",
        default=str(Path(__file__).resolve().parents[1]),
        help="Repository root (default: repository containing this script)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Verify but do not write manifest.json or restore/delete files",
    )
    return parser.parse_args(argv)


def log_verified(rel: str, entry: dict, verified: dict) -> None:
    log(
        f"[verify] {rel}: outer file signature OK | "
        f"version={entry['version']} product={entry['product_version']} "
        f"critical={'true' if entry.get('critical') else 'false'} "
        f"size={entry['size']} container={entry['archive_size']} "
        f"core={verified['core_size']}"
    )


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

    original_text = manifest_path.read_text(encoding="utf-8-sig")
    manifest = json.loads(original_text)
    if not isinstance(manifest, dict):
        raise RuntimeError("manifest.json must contain a JSON object")
    if "update_message" in manifest and not isinstance(manifest["update_message"], str):
        raise RuntimeError("manifest.json top-level 'update_message' must be a string")

    destination = str(manifest.get("destination_path") or "/")
    entries, order = parse_manifest_entries(manifest)
    cleaned_fields = clean_manifest_entries(entries, order)

    removed: list[str] = []
    changed: list[tuple[str, str]] = []
    new_paths: list[str] = []
    rejected: list[tuple[str, str]] = []

    # Reconcile manifest entries against the files actually tracked at HEAD.
    # Deleting any payload file through GitHub (even outside the current diff)
    # removes its manifest entry on the next workflow run.
    tracked = list_tracked_paths(repo)
    payload_tracked = sorted(rel for rel in tracked if is_payload_path(rel))
    payload_set = set(payload_tracked)
    for rel in list(order):
        if rel not in payload_set:
            entries.pop(rel, None)
            if rel in order:
                order.remove(rel)
            removed.append(rel)
            log(f"[removed] {rel}: file is no longer present in repository HEAD")

    if args.all:
        mode = "all"
        for rel in payload_tracked:
            old_entry = entries.get(rel)
            try:
                real = ensure_real_file(repo, rel)
                verified = verify_outer_container(real, rel, destination)
            except Exception as exc:
                raise RuntimeError(f"payload verification failed for {rel}: {exc}") from exc
            entry = make_entry(manifest, repo, rel, verified, old_entry)
            log_verified(rel, entry, verified)
            if old_entry is None:
                new_paths.append(rel)
            entries[rel] = entry
            changed.append(
                (
                    rel,
                    f"version={entry['version']} product={entry['product_version']} "
                    f"critical={'true' if entry.get('critical') else 'false'} "
                    f"size={entry['size']} container={entry['archive_size']}",
                )
            )
    else:
        if not args.base:
            raise RuntimeError("--base is required unless --all is used")
        base_sha = resolve_commit(repo, args.base)
        head_sha = resolve_commit(repo, args.head)
        mode = f"{base_sha[:12]}..{head_sha[:12]}"
        changes = list_changed_paths(repo, base_sha, head_sha)
        process_paths: list[str] = []
        for status, rel in changes:
            if status == "D":
                if rel in entries:
                    entries.pop(rel, None)
                    if rel in order:
                        order.remove(rel)
                    removed.append(rel)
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

        for rel in deduped:
            old_entry = entries.get(rel)
            try:
                real = ensure_real_file(repo, rel)
                verified = verify_outer_container(real, rel, destination)
                entry = make_entry(manifest, repo, rel, verified, old_entry)
                log_verified(rel, entry, verified)
                if old_entry is None:
                    new_paths.append(rel)
                entries[rel] = entry
                changed.append(
                    (
                        rel,
                        f"version={entry['version']} product={entry['product_version']} "
                        f"critical={'true' if entry.get('critical') else 'false'} "
                        f"size={entry['size']} container={entry['archive_size']}",
                    )
                )
            except Exception as exc:
                reason = str(exc)
                rejected.append((rel, reason))
                log(f"[reject] {rel}: {reason}")
                if not args.dry_run:
                    if old_entry is None:
                        entries.pop(rel, None)
                    restore_from_base(repo, rel, base_sha)

    refresh_entry_urls(
        repo,
        manifest,
        entries,
        {rel for rel, _ in rejected},
    )
    new_manifest = build_manifest(manifest, entries, order, new_paths)
    new_text = serialize_manifest(new_manifest)
    manifest_changed = new_text != original_text

    if args.dry_run:
        log("Dry run: manifest.json and files were not modified.")
    else:
        if manifest_changed:
            write_manifest(manifest_path, new_text)
        for rel, detail in changed:
            log(f"Updated: {rel} | {detail}")
        for rel in removed:
            log(f"Removed: {rel}")
        if cleaned_fields:
            log(f"Cleaned {cleaned_fields} legacy schema field(s) from manifest.json entries.")
        if rejected:
            log(f"Rejected {len(rejected)} invalid upload(s); previous state restored.")
        if manifest_changed or cleaned_fields or changed or rejected or removed:
            log("manifest.json/repository state updated.")
        else:
            log("manifest.json is already up to date.")

    log(
        f"Manifest: {new_manifest['total_files']} files, "
        f"total_bytes={new_manifest['total_bytes']}, "
        f"stored_bytes={new_manifest['stored_bytes']} ({mode})"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
