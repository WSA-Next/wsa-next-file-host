# Security Policy

## Reporting a Vulnerability

Do not disclose vulnerabilities in public issues, pull requests, or discussions. Use GitHub's **Report a vulnerability** option in the repository Security tab, if enabled. If unavailable, contact the maintainers privately through GitHub and request a secure reporting channel. Remove credentials, personal data, tokens, and sensitive logs from reports.

### What to Include

When reporting a security or integrity issue, please include:

- Description of the issue
- Affected manifest entry (`path`, `url`, `archive_size`, `archive_sha256`, `size`, `sha256`) and top-level `destination_path` when relevant
- Manifest version and repository commit or branch
- Steps to reproduce
- Potential impact
- Suggested fix, if any

Useful examples include a manifest URL that points to the wrong file, a compressed archive that fails hash validation, an archive containing unexpected entries, a replaced payload file, or documentation that could mislead users into downloading untrusted content.

### Response Timeline

- **Acknowledgment**: Within 48 hours
- **Initial assessment**: Within 1 week
- **Fix and release**: Depends on severity, typically within 2 weeks

## Security and Integrity Model

The file host is a static public repository with no server-side application code. Its integrity model relies on:

### Layer 1: Root-Level Repository Paths

Payload files live directly at the repository root with their original relative paths and extensions. `manifest.json` has no root prefix, so each `path` unambiguously identifies the downloadable file and the installer destination path.

The top-level `destination_path` anchors payload writes to the folder containing `wsanext.exe`. The installer must treat the leading `/` as that folder (not the drive root), reject `.`/`..` segments, backslashes, drive letters, and UNC prefixes, canonicalize the result, and refuse any path that escapes the `wsanext.exe` folder. `/runtime/wsa/` may create nested folders only inside that anchor.

### Layer 2: Per-File 7z Compression Metadata

Every payload file is an individual ultra-compressed 7z archive renamed to the original filename and extension. The manifest records `compression: "7z"` plus both:

- **Stored archive metadata**: `archive_size`, `archive_sha256`
- **Extracted original metadata**: `size`, `sha256`

This separates download integrity from extraction integrity and prevents a truncated or modified archive from being installed silently.

### Layer 3: Download Verification

WSA Next should resolve `destination_root` from `destination_path`, download each file to a temporary `.part` path, verify `archive_size` and `archive_sha256`, extract the single-file 7z archive to `destination_root + path`, and verify the extracted file against `size` and `sha256`. A failed verification must be treated as a failed download and must not be installed.

### Layer 4: Transport and Repository Controls

Normal files are served over HTTPS by `raw.githubusercontent.com`. Files tracked with Git LFS are served over HTTPS by `media.githubusercontent.com`. Access to this repository is controlled through GitHub accounts, permissions, and review. Maintainers should use strong account security and review payload changes before pushing to `main`.

### Layer 5: Explicit Trust Boundary

The payload contains Microsoft, Android, Google, and other third-party binaries. Hashing these files detects accidental corruption and manifest tampering, but it does **not** make third-party software trusted or grant redistribution rights. Users should install only payloads whose provenance they accept.

## Best Practices for Users

1. **Use the official manifest** - Download from `https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/manifest.json` or through the official WSA Next app.
2. **Use the listed URL** - Use each entry's `url` field; do not guess raw/media URLs, especially for Git LFS files or paths containing `%`.
3. **Verify both hashes** - Check the downloaded archive hash before extraction and the extracted file hash afterward.
4. **Keep WSA Next updated** - Use the official [WSA Next releases](https://github.com/WSA-Next/wsa-next/releases).
5. **Do not disable verification** - Report a mismatch instead of bypassing it.
6. **Protect your account** - Do not share tokens or run scripts from unverified mirrors.

## Scope

This security policy applies to:

- The `WSA-Next/wsa-next-file-host` repository contents and documentation
- `manifest.json` and its destination path, path, URL, compression, archive hash, and original hash mapping
- Payload files stored in the repository or through Git LFS
- Download guidance consumed by WSA Next

It does **not** cover vulnerabilities in third-party software, including:

- Windows Subsystem for Android itself
- Microsoft packages, runtime binaries, `.vhdx` images, or Windows components
- Google apps, Android, or other bundled third-party components
- The WSA Next desktop application itself (report those through [WSA-Next/wsa-next security](https://github.com/WSA-Next/wsa-next/security/policy) or its private advisory channel)

If a third-party component appears to be modified in this repository, or if `manifest.json` points to an unexpected file or hash, that **is** in scope for this repository.

## Security Updates

Security and integrity fixes will be published through commits to this repository and updates to `manifest.json`. Users are encouraged to verify downloads and pull the current `main` branch of the file host when updating.

## Acknowledgments

We appreciate the security research community and responsible disclosure of vulnerabilities and integrity issues.
