<div align="center">

<img alt="WSA Next by AT Tech Zone - WSA payload file host" src="https://raw.githubusercontent.com/WSA-Next/wsa-next/main/assets/icon.png" width="120">

# WSA Next File Host by AT Tech Zone (MR CYBER) — Public WSA Payload Repository

### Ultra-Compressed Per-File 7z Payload Host with Root-Level Paths, SHA-256 Verification & Git LFS Support

![Manifest](https://img.shields.io/badge/manifest-1.2-blue?style=for-the-badge)
![WSA Build](https://img.shields.io/badge/WSA-2407.40000.4.0-green?style=for-the-badge)
![Android](https://img.shields.io/badge/Android-17-3DDC84?style=for-the-badge&logo=android&logoColor=white)
![Architecture](https://img.shields.io/badge/Architecture-Universal-purple?style=for-the-badge)
![Compression](https://img.shields.io/badge/Compression-7z%20Ultra-orange?style=for-the-badge)
![Files](https://img.shields.io/badge/Files-192-0078D4?style=for-the-badge)
![Stars](https://img.shields.io/github/stars/WSA-Next/wsa-next?style=for-the-badge&logo=github)
![License](https://img.shields.io/badge/License-Source--Available-blue?style=for-the-badge)

**WSA Next File Host** is the public, repository-hosted payload for **[WSA Next](https://github.com/WSA-Next/wsa-next)** created by **AT Tech Zone (MR CYBER)**. It stores every WSA payload file directly in this public repository — each file is individually compressed with ultra 7z compression and renamed back to its original file name and extension. A single **`manifest.json`** maps every original path to its root-level download URL, compressed archive size and SHA-256, and extracted file size and SHA-256, with a top-level `destination_path` that controls where the payload is written relative to `wsanext.exe`. WSA Next uses this manifest to detect missing files, download and verify them sequentially, extract the original files, and continue installation.

**📥 [Download WSA Next](https://github.com/WSA-Next/wsa-next/releases/latest)** · **📦 [Manifest](https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/manifest.json)** · **🌐 [Official Website](https://wsa-installer-website.vercel.app/)** · **📺 [YouTube: AT Tech Zone](https://www.youtube.com/@AT_Tech_Zone)** · **⭐ [Star this repo](https://github.com/WSA-Next/wsa-next/stargazers)**

</div>

---

## Table of Contents

- [Introduction](#introduction)
- [Current Manifest Metadata](#current-manifest-metadata)
- [Repository Layout](#repository-layout)
- [Destination Path Schema](#destination-path-schema)
- [Compression Format](#compression-format)
- [Manifest Format](#manifest-format)
- [Field Reference](#field-reference)
- [How WSA Next Uses This Repository](#how-wsa-next-uses-this-repository)
- [Payload Contents](#payload-contents)
- [Verification](#verification)
- [Repository Files](#repository-files)
- [Contributing](#contributing)
- [Related Links](#related-links)
- [License](#license)
- [Support](#support)

---

## Introduction

**WSA Next File Host** is the public download host for the **WSA Next** Windows Subsystem for Android installer and management app. Unlike a release-only archive, the payload files live **directly in this repository** with their original relative paths. Top-level files such as `product.vhdx`, `system.vhdx`, and `AppxManifest.xml` are at the repository root, and folders such as `amd64/`, `Tools/`, `WsaClient/`, and `Licenses/` are directly under the root as well.

To keep the repository compact while preserving the original file names and extensions, every payload file is compressed **individually** as a 7z archive and then renamed back to the original filename. The installer downloads the file, verifies the archive hash, extracts it, and verifies the original file hash.

### What This Repository Does

| Capability | Description |
|:-----------|:------------|
| **Root-Level Payload Hosting** | Stores WSA payload files directly under the repository root — no wrapper folder such as `WSA_2407.40000.4.0_x64/` |
| **Per-File Ultra Compression** | Compresses every file separately with 7-Zip LZMA2 ultra mode (`-mx=9`) and renames the archive back to the original extension |
| **Manifest v1.2** | Publishes `manifest.json` with path, URL, archive size/hash, and original file size/hash for all 192 files |
| **Destination Path Schema** | Resolves top-level `destination_path` relative to the folder containing `wsanext.exe` — `/` installs beside the exe, `/runtime/wsa/` creates `runtime/wsa/`, and `/engine/` creates `engine/` |
| **Universal Metadata** | Declares version `1.2`, `Universal` architecture, and stable release channel with Google Support / Android 17 metadata |
| **Dual SHA-256 Verification** | Verifies the downloaded compressed archive and the extracted original file separately |
| **Git LFS Support** | Tracks compressed files above GitHub's normal blob limit and exposes the correct media URL in the manifest |
| **Public Read-Only Access** | Lets WSA Next resolve and download every payload file over HTTPS without a release tag |
| **Third-Party Scope Clarity** | Keeps original file-host materials under the WSA Next license while preserving upstream terms for WSA payload binaries |

### Who Is This For?

- **WSA Next Installer Users** who need reliable, resumable WSA payload downloads
- **WSA Next Contributors** who maintain manifests, compression rules, and payload updates
- **Maintainers** who verify downloaded archives and extracted files before installation
- **Security Reviewers** who audit public payload paths, URLs, hashes, and licensing scope

---

## Current Manifest Metadata

| Field | Value |
|:------|:------|
| Manifest version | `1.2` |
| Channel | `stable` — Stable Release with Google Support |
| Android version | `17` |
| Architecture | `Universal` |
| Hosted WSA build | `2407.40000.4.0` |
| Destination path | `/` — payload root is the folder containing `wsanext.exe` |
| File count | 192 files |
| Original payload size | 3,938,132,100 bytes (~3.67 GiB) |
| Stored size | 1,215,582,274 bytes (~1.13 GiB) — 30.9% of original payload |
| Manifest | [`manifest.json`](manifest.json) |

Manifest download URL:

```text
https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/manifest.json
```

---

## Repository Layout

The contents of the WSA root are placed **directly at the repository root**. There is no wrapper folder such as `WSA_2407.40000.4.0_x64/`.

```text
wsa-next-file-host/
├── README.md
├── LICENSE.md
├── LICENSING.md
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── SUPPORT.md
├── .gitattributes
├── manifest.json
├── product.vhdx              # 7z archive bytes, original filename (Git LFS)
├── system.vhdx               # 7z archive bytes, original filename (Git LFS)
├── AppxManifest.xml          # 7z archive bytes, original filename
├── amd64/
├── Assets/
├── Fonts/
├── Images/
├── Licenses/
├── Tools/
├── WsaClient/
├── WsaProxy/
├── WsaService/
└── ...
```

The file paths in the repository match the original relative paths expected by WSA Next:

- `manifest.json` → `path: "product.vhdx"` → repository root `product.vhdx`
- `manifest.json` → `path: "WSACrashUploader/x86/msvcp140.dll"` → `WSACrashUploader/x86/msvcp140.dll`
- `manifest.json` → `path: "Licenses/Rust%20crates/LICENSE"` → `Licenses/Rust%20crates/LICENSE`

There is no `root` field in `manifest.json` because the payload is rooted at the repository itself. The top-level `destination_path` field controls where those root-relative paths are written on the local machine.

---

## Destination Path Schema

The top-level `destination_path` field tells WSA Next where to write the extracted payload. The leading `/` anchors the path to the **folder that contains `wsanext.exe`** — it is not the drive root and not the current working directory. Missing folders are created recursively.

| `destination_path` | Local destination root | Example file (`path: "WsaClient/WsaClient.exe"`) |
|:-------------------|:-----------------------|:------------------------------------------------|
| `"/"` | Folder containing `wsanext.exe` (no new folder) | `<exe_dir>\WsaClient\WsaClient.exe` |
| `"/runtime/wsa/"` | `<exe_dir>\runtime\wsa\` (create `runtime`, then `wsa`) | `<exe_dir>\runtime\wsa\WsaClient\WsaClient.exe` |
| `"/engine/"` | `<exe_dir>\engine\` (create `engine`) | `<exe_dir>\engine\WsaClient\WsaClient.exe` |

Resolution rules:

- `destination_path` must start with `/`; the leading slash means "relative to the folder containing `wsanext.exe`".
- Ignore a trailing slash and empty segments; reject `.` and `..` segments, backslashes, drive letters, and UNC prefixes so the destination cannot escape the `wsanext.exe` folder.
- Resolve each entry as `destination_root + "/" + file.path`; repository `path` values and download `url` values do not change when `destination_path` changes.
- If `destination_path` is omitted, the installer defaults to `"/"`.

---

## Compression Format

Every payload file is compressed **individually** with 7-Zip using ultra compression, then the resulting `.7z` file is renamed to the original file name and extension. For example:

| Original payload file | Stored repository file | Stored content |
|:-----------------------|:-----------------------|:---------------|
| `product.vhdx` | `product.vhdx` | 7z archive containing `product.vhdx` |
| `WsaClient/WsaClient.exe` | `WsaClient/WsaClient.exe` | 7z archive containing `WsaClient.exe` |
| `Licenses/Rust%20crates/LICENSE` | `Licenses/Rust%20crates/LICENSE` | 7z archive containing `LICENSE` |

Compression settings:

| Setting | Value |
|:--------|:------|
| Format | 7z |
| Method | LZMA2 |
| Level | Ultra (`-mx=9`) |
| Layout | One archive per file, renamed back to the original extension |

The downloaded file has the original name and extension, but its bytes are a 7z archive. The WSA Next installer is responsible for detecting and extracting the archive according to the manifest's `compression` field. Files larger than GitHub's normal blob limit after compression are tracked with Git LFS (currently `product.vhdx` and `system.vhdx`, declared in `.gitattributes`); the manifest `url` already points to the correct download endpoint for each file.

---

## Manifest Format

Illustrative field layout (exact values are in [`manifest.json`](manifest.json)):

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
  "files": [
    {
      "name": "product.vhdx",
      "path": "product.vhdx",
      "url": "https://media.githubusercontent.com/media/WSA-Next/wsa-next-file-host/main/product.vhdx",
      "modified_at": 1798056898,
      "compression": "7z",
      "archive_size": 621530717,
      "archive_sha256": "<64 lowercase hex>",
      "size": 2071986176,
      "sha256": "<64 lowercase hex>",
      "signature_algorithm": "RSA-SHA256",
      "signature": "<base64 RSA-SHA256 signature>"
    }
  ]
}
```

### Field Reference

| Field | Meaning |
|:------|:--------|
| `name` | Original file name. |
| `path` | Path relative to the repository root, destination root, and WSA root. No version folder prefix is included. |
| `url` | Full HTTPS download URL used by WSA Next. |
| `modified_at` | Unix timestamp (seconds) of the signed payload archive modification date. WSA Next compares this with the installed metadata timestamp to decide whether a file update is available. |
| `compression` | Compression format of the stored bytes. Currently `"7z"` for every file. |
| `archive_size` | Size in bytes of the stored/downloaded 7z archive. |
| `archive_sha256` | SHA-256 digest of the stored/downloaded 7z archive. Verify before extracting. |
| `size` | Size in bytes of the original file after extraction. |
| `sha256` | SHA-256 digest of the original file after extraction. Verify after extracting. |
| `signature_algorithm` | Signature algorithm for the entry. Currently `"RSA-SHA256"`. |
| `signature` | Base64 RSA-SHA256 signature over the canonical entry fields using the WSA Next code-signing certificate. |
| `destination_path` | Top-level field. Destination folder for all extracted payload files, relative to the folder containing `wsanext.exe`. `/` writes beside the exe, `/runtime/wsa/` creates `runtime/wsa/`, and `/engine/` creates `engine/`. |

Top-level `signing` identifies the signing scheme, algorithm, and SHA-256 fingerprint of the embedded public certificate (`WSA-Next-CodeSign.cer`). No private key or per-file `.meta.json` sidecar is stored in this repository. The canonical signature payload is the newline-separated sequence `scheme`, `destination_path`, `path`, `modified_at`, `compression`, `archive_size`, `archive_sha256`, `size`, and `sha256`; modifying any signed field (including the modification date) without re-signing invalidates the entry.

Top-level `total_bytes` is the total size of all original files after extraction. Top-level `stored_bytes` is the total size of the compressed archives stored in the repository. Top-level `destination_path` controls the local output folder without changing any repository `path` or download `url`.

---

## How WSA Next Uses This Repository

1. Fetch `manifest.json` from the `main` branch.
2. Read top-level `destination_path` and resolve it against the folder containing `wsanext.exe`; create the destination folders recursively (`/` = beside `wsanext.exe`, `/runtime/wsa/` = `<exe_dir>\runtime\wsa\`, `/engine/` = `<exe_dir>\engine\`).
3. For each entry, check whether the original file at `destination_root + path` is already present and valid.
4. For missing files, download `url` to a temporary `.part` path.
5. Verify `archive_size` and `archive_sha256` against the downloaded bytes.
6. Extract the 7z archive and write the extracted file to `destination_root + path`.
7. Verify the extracted file against `size` and `sha256`.
8. Continue sequential installation with the verified payload.

No executable script from this repository is run by the installer. The payload is data only.

---

## Payload Contents

The repository root mirrors the WSA `WSA_2407.40000.4.0_x64` contents, including:

- `amd64/`, `Tools/`, `WsaClient/`, `WsaProxy/`, and `WsaService/`
- `Assets/`, `Fonts/`, `Images/`, `CustomInstall/`, and `Licenses/`
- `WSACrashUploader/` and `WsaSettingsBroker/`
- `microsoft.system.package.metadata/`
- Top-level manifest, metadata, and `.vhdx` files including `product.vhdx`, `system.vhdx`, `system_ext.vhdx`, `vendor.vhdx`, `userdata.vhdx`, and `metadata.vhdx`

The WSA files are third-party runtime materials. This repository does not relicense them. See [LICENSING.md](LICENSING.md) and the license files shipped inside the payload.

---

## Verification

Every manifest entry has two hashes:

- `archive_sha256` for the compressed file downloaded from the repository (the file with the original extension)
- `sha256` for the original file after 7z extraction

A quick PowerShell check for the stored archive:

```powershell
$file = ".\product.vhdx"
$entry = (Get-Content .\manifest.json -Raw -Encoding UTF8 | ConvertFrom-Json).files |
    Where-Object { $_.path -eq "product.vhdx" }

(Get-Item $file).Length -eq $entry.archive_size
(Get-FileHash $file -Algorithm SHA256).Hash.ToLower() -eq $entry.archive_sha256
```

Extract and verify the original file with 7-Zip:

```powershell
& "C:\Program Files\7-Zip\7z.exe" t $file
# After extracting the single file:
(Get-Item $file).Length -eq $entry.size
(Get-FileHash $file -Algorithm SHA256).Hash.ToLower() -eq $entry.sha256
```

If verification fails, delete the partial file, retry from the manifest `url`, and report persistent mismatches privately as described in [SECURITY.md](SECURITY.md).

---

## Repository Files

| File | Purpose |
|:-----|:--------|
| [`manifest.json`](manifest.json) | Machine-readable mapping of every payload path to its repository URL, compressed size/hash, original size/hash, plus the top-level `destination_path` |
| [`LICENSE.md`](LICENSE.md) | WSA Next Source-Available / Community-Extension License for original WSA Next file-host materials |
| [`LICENSING.md`](LICENSING.md) | Scope and third-party licensing notice |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Contribution, compression, and manifest update workflow |
| [`SECURITY.md`](SECURITY.md) | Vulnerability reporting and integrity guidance |
| [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | Community standards |
| [`SUPPORT.md`](SUPPORT.md) | Help channels and frequently asked questions |

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before changing documentation, payload compression, or `manifest.json`.

- Follow the [Code of Conduct](CODE_OF_CONDUCT.md).
- Keep payload paths root-relative and preserve original filenames/extensions.
- Compress each payload file individually with 7z ultra and verify `7z t`.
- Update both archive and original size/hash values in `manifest.json`.
- Report security or integrity issues privately through [SECURITY.md](SECURITY.md).

---

## Related Links

- [WSA Next main repository](https://github.com/WSA-Next/wsa-next)
- [WSA Next releases](https://github.com/WSA-Next/wsa-next/releases)
- [WSA Next File Host issues](https://github.com/WSA-Next/wsa-next-file-host/issues)
- [WSA Next File Host discussions](https://github.com/WSA-Next/wsa-next/discussions)
- [AT Tech Zone on YouTube](https://www.youtube.com/@AT_Tech_Zone)

---

## License

Original WSA Next file-host documentation and manifest compilation materials owned or controlled by WSA-Next / AT Tech Zone are provided under the [WSA Next License](LICENSE.md). The WSA binaries, images, packages, and other third-party files remain subject to their own licenses and terms; see [LICENSING.md](LICENSING.md).

---

## Support

Need help or want to report a broken manifest entry? See [SUPPORT.md](SUPPORT.md) or open an [issue](https://github.com/WSA-Next/wsa-next-file-host/issues). For security or integrity reports, follow [SECURITY.md](SECURITY.md).
