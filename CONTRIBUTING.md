# Contributing to WSA Next File Host

Thank you for helping keep the WSA Next installer's public payload repository accurate and verifiable. This repository hosts compressed payload files, `manifest.json`, and documentation. Application code, installer logic, and UI changes belong in [WSA-Next/wsa-next](https://github.com/WSA-Next/wsa-next).

## Code of Conduct

By participating in this project, you agree to maintain a respectful and inclusive environment for everyone. Please read our [Code of Conduct](CODE_OF_CONDUCT.md) before contributing.

For security-sensitive or integrity-related reports, follow [SECURITY.md](SECURITY.md) rather than opening a public issue.

## How Can I Contribute?

### Reporting Payload or Manifest Issues

Before creating an issue, check [existing issues](https://github.com/WSA-Next/wsa-next-file-host/issues) to avoid duplicates.

When reporting a repository problem, include:

- **Clear title** - Describe the problem concisely
- **Affected entry** - The `path`, `url`, `archive_size`, `archive_sha256`, `size`, and `sha256` from `manifest.json`
- **Manifest version** - Currently `1.2`
- **Expected behavior** - What you expected to download, extract, or verify
- **Actual behavior** - HTTP status, 404/403, hash mismatch, extraction failure, or wrong file
- **Environment** - PowerShell/7-Zip version and network/proxy details if relevant
- **Reproduction** - Exact command or steps, without credentials or personal data

Example:

```text
Entry: WSACrashUploader/x86/msvcp140.dll
URL: https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/WSACrashUploader/x86/msvcp140.dll
Problem: archive_sha256 mismatch after download
```

### Suggesting Improvements

Suggestions for manifest fields, compression metadata, verification, or documentation are welcome. Please describe:

- The problem the change solves
- The proposed manifest or documentation change
- Compatibility with WSA Next manifest consumers
- Impact on compression format, file layout, or download URLs

### Pull Requests

1. Fork the repository
2. Create a focused branch: `git checkout -b docs/my-change`
3. Make the documentation or manifest change
4. Validate JSON, hashes, and links as described below
5. Commit with a descriptive message
6. Push to your fork
7. Open a Pull Request

Do not replace payload binaries, rewrite published history, or change compression settings without maintainer coordination. Installed copies of WSA Next resolve files by path and verify manifest hashes.

## Repository Structure

```text
wsa-next-file-host/
├── README.md              # Overview, compression scheme, and manifest schema
├── manifest.json          # File mapping: path, URL, archive/original size and hashes
├── LICENSE.md             # WSA Next custom source-available license
├── LICENSING.md           # Scope exclusions and third-party notices
├── CONTRIBUTING.md        # This guide
├── CODE_OF_CONDUCT.md     # Community standards
├── SECURITY.md            # Vulnerability and integrity reporting
├── SUPPORT.md             # Help channels and FAQ
├── product.vhdx           # 7z archive bytes with original filename
├── system.vhdx            # 7z archive bytes with original filename
├── AppxManifest.xml       # 7z archive bytes with original filename
├── amd64/                 # Payload directories stored directly at repo root
├── Assets/
├── Tools/
├── WsaClient/
└── ...
```

There is **no wrapper folder** such as `WSA_2407.40000.4.0_x64/`. The WSA payload root is the repository root, and `manifest.json` has no `root` field.

## Payload Compression Rules

Payload files are stored individually compressed:

1. Compress **each file separately** with 7-Zip ultra mode:
   ```text
   7z a -t7z -mx=9 <name>.7z <original-file>
   ```
2. Rename the resulting `.7z` archive back to the original file name and extension.
3. Keep the original relative path from the WSA root.
4. Do not archive multiple payload files into one 7z container.
5. Do not leave the `.7z` suffix on the stored file name.
6. Verify the archive with `7z t` before committing.
7. Use Git LFS for any compressed file that exceeds GitHub's normal per-file blob limit. Large files must still keep their original file name and extension.
8. Record both archive and original-file metadata in `manifest.json`.

Example:

```text
Original:  WSACrashUploader/x86/msvcp140.dll
Stored:    WSACrashUploader/x86/msvcp140.dll  (7z archive content)
Manifest:  path = WSACrashUploader/x86/msvcp140.dll, compression = 7z
```

## Manifest Format

```json
{
  "schema_version": 2,
  "name": "WSA Next File Host",
  "signing": {
    "scheme": "wsa-next-file-v2",
    "algorithm": "RSA-SHA256",
    "certificate_sha256": "ada8ed0e09111719af946a8544352a015a3884fab83a169050007f7b17e0ec01"
  },
  "channel": "stable",
  "release_name": "Stable Release with Google Support",
  "android_version": "17",
  "architecture": "Universal",
  "wsa_build": "2407.40000.4.0",
  "base_url": "https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/",
  "destination_path": "/",
  "total_files": 192,
  "total_bytes": 3938132100,
  "stored_bytes": 1215582274,
  "compression": {
    "format": "7z",
    "method": "LZMA2",
    "level": "ultra",
    "options": "-mx=9",
    "layout": "per-file",
    "rename": "archive-uses-original-filename-and-extension"
  },
  "files": []
}
```

Top-level destination field:

- `destination_path` - folder where extracted payload files are written, relative to the directory containing `wsanext.exe`. Use `/` to write directly beside `wsanext.exe`, `/runtime/wsa/` to create `runtime/wsa/` inside it, or `/engine/` to create `engine/` inside it. The leading `/` always means the `wsanext.exe` folder, never the drive root.

Each `files` item contains:

- `name` - original file name
- `path` - relative path from repository root (also the destination path inside WSA)
- `url` - full HTTPS URL (raw for normal Git blobs, media URL for Git LFS files)
- `modified_at` - Unix timestamp (seconds) from the signed payload archive's modification date
- `compression` - `"7z"`
- `archive_size` - stored/downloaded 7z archive size in bytes
- `archive_sha256` - lowercase SHA-256 of the stored/downloaded 7z archive
- `size` - original file size after extraction in bytes
- `sha256` - lowercase SHA-256 of the original file after extraction
- `signature_algorithm` - `"RSA-SHA256"`
- `signature` - base64 RSA-SHA256 signature over the canonical entry fields

### Signing Updated Payloads Locally

The private code-signing key stays in the maintainer's Windows certificate store. It is never committed, embedded in source, or stored in GitHub Actions secrets. Only the public certificate is embedded in the app and verifier scripts.

1. Recompress the updated file with 7-Zip and keep its original filename/extension.
2. Put it at its repository path.
3. Sign the archive locally (default certificate thumbprint is `4363C88D29B7E2B7015760885EF3AF97AAB455E6`):
   ```powershell
   .\scripts\sign-payload.ps1 -File .\system.vhdx -Path system.vhdx -ModifiedAt 1798056898
   ```
   The helper reads the archive and extracted inner file, computes both hashes, signs the canonical metadata with the `CurrentUser\My` certificate, and writes a temporary `<file>.sig` next to the payload.
4. Commit and push the updated payload together with its `.sig` file (and `.gitattributes`-driven Git LFS pointers as usual).
5. GitHub Actions (`scripts/update_manifest.py`) verifies the RSA-SHA256 signature with the embedded public key, verifies the archive hash and extracted inner hash, updates `manifest.json` with `modified_at` and the signed fields, deletes the temporary `.sig`, and commits the result.
6. If a signature is missing/invalid or either hash mismatches, the Action restores the previous payload from the pre-push commit (or deletes the newly added invalid file), deletes the `.sig`, and leaves the manifest unchanged.

### Updating the Payload or Manifest

Manifest and payload changes are maintainer work because they affect installer downloads. Follow these checks before opening a PR or pushing to `main`:

1. **Keep paths root-relative** - `path` must use forward slashes with no leading folder and no `WSA_2407.../` prefix.
2. **Anchor destination_path to wsanext.exe** - `destination_path` must start with `/`, use forward slashes, and contain no `.` or `..` segments, backslashes, drive letters, or UNC prefixes. `/` writes beside `wsanext.exe`; `/runtime/wsa/` creates `runtime/wsa/`; `/engine/` creates `engine/`; omitting it defaults to `/`.
3. **Preserve every file individually** - one 7z archive per original file, renamed to the original filename and extension.
4. **Do not change duplicates accidentally** - duplicate base names such as `LICENSE`, `msdia140.dll`, and `vcruntime140.dll` exist in different directories.
5. **Record exact sizes** - `archive_size` and `size` must match actual bytes.
6. **Record both hashes** - `archive_sha256` for the stored file; `sha256` for the extracted original.
7. **Encode special characters in URLs** - a literal `%` in a path becomes `%25` in the HTTP URL; the local `path` keeps the original characters.
8. **Use the correct endpoint for LFS files** - Git LFS files use `https://media.githubusercontent.com/media/WSA-Next/wsa-next-file-host/main/<path>`; normal files use `https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/<path>`.
9. **Summarize totals** - `total_files`, `total_bytes`, and `stored_bytes` must match the entries.
10. **Do not onboard third-party files without rights** - confirm redistribution terms before uploading new payloads.

## Validation

Before submitting a PR, run these checks:

```powershell
# Validate JSON syntax
$manifest = Get-Content .\manifest.json -Raw -Encoding UTF8 | ConvertFrom-Json

# Check destination path schema
$manifest.destination_path.StartsWith('/') -eq $true
$manifest.destination_path -notmatch '\\|^//|(^|/)\.{1,2}(/|$)|^/[A-Za-z]:'

# Check counts and totals
$manifest.files.Count -eq $manifest.total_files
($manifest.files | Measure-Object size -Sum).Sum -eq $manifest.total_bytes
($manifest.files | Measure-Object archive_size -Sum).Sum -eq $manifest.stored_bytes

# Check unique paths and required fields
($manifest.files.path | Sort-Object -Unique).Count -eq $manifest.files.Count
$manifest.files | Where-Object {
    -not $_.path -or -not $_.url -or -not $_.sha256 -or -not $_.archive_sha256 -or
    -not $_.modified_at -or -not $_.signature
}

# Check stored files exist and match archive_size
foreach ($f in $manifest.files) {
    $p = Join-Path (Get-Location) ($f.path -replace '/', '\')
    if (-not (Test-Path -LiteralPath $p)) { "MISSING: $($f.path)" }
    elseif ((Get-Item -LiteralPath $p).Length -ne $f.archive_size) { "SIZE MISMATCH: $($f.path)" }
}
```

Verify a sample of archives with `7z t` and compare extracted hashes against `sha256`.

## Commit Messages

Follow the style used by the main WSA Next project:

```text
<type>(scope): short description
```

Examples:

```text
docs(readme): document root-level compressed payload layout
feat(manifest): add archive and original SHA-256 fields
fix(manifest): correct percent-encoded Rust license URL
chore(payload): recompress updated WSA image files
```

Common types: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`. Keep commits focused.

## Branch Naming

- `docs/description` - Documentation updates
- `fix/description` - Manifest or URL fixes
- `release/description` - Payload release updates
- `feat/description` - Manifest or tooling improvements

## Testing Checklist

- [ ] `manifest.json` parses as valid UTF-8 JSON
- [ ] Manifest `schema_version` is `2`, architecture is `Universal`, and no `root` field is present
- [ ] `destination_path` starts with `/` and resolves relative to the folder containing `wsanext.exe`
- [ ] Every entry has `name`, `path`, `url`, `modified_at`, `compression`, `archive_size`, `archive_sha256`, `size`, `sha256`, `signature_algorithm`, and `signature`
- [ ] No `.meta.json` sidecars or private keys/signing secrets are committed
- [ ] Every updated payload was signed locally with `scripts/sign-payload.ps1` and GitHub Actions verified it
- [ ] Stored files are at repository root-relative paths with original extensions
- [ ] Every stored file validates with `7z t`
- [ ] Archive size and hash match the stored file
- [ ] Extracted size and hash match the original file values
- [ ] `total_files`, `total_bytes`, and `stored_bytes` match the entries
- [ ] LFS-tracked files use media URLs; normal files use raw URLs
- [ ] URLs with `%` are correctly percent-encoded (`%2520`)
- [ ] No credentials, tokens, or personal data are included
- [ ] Documentation links resolve correctly

## Documentation

- Update `README.md` when changing manifest fields, `destination_path` rules, compression rules, or repository layout
- Update `LICENSING.md` when adding files with separate upstream terms
- Keep security reporting instructions in `SECURITY.md` current
- Use relative links for files in this repository

## License

By contributing, you agree that original contributions to this repository are provided under the [WSA Next License](LICENSE.md). Third-party files and materials remain subject to their own licenses; see [LICENSING.md](LICENSING.md). Do not contribute third-party binaries unless you have confirmed the right to redistribute them.

## Questions?

If you have questions about contributing:

- Open an [issue](https://github.com/WSA-Next/wsa-next-file-host/issues)
- Start a [discussion](https://github.com/WSA-Next/wsa-next/discussions) in the main WSA Next repository
- Contact the maintainers through the [WSA Next repository](https://github.com/WSA-Next/wsa-next)
- Follow [AT Tech Zone on YouTube](https://www.youtube.com/@AT_Tech_Zone)

Thank you for helping keep WSA Next downloads reliable and verifiable.
