# WSA Next File Host

**Public repository-hosted download payload for WSA Next.**

The WSA Next File Host repository stores the WSA payload files used by the [WSA Next](https://github.com/WSA-Next/wsa-next) installer. All payload files live directly in this public repository, not in GitHub Releases. Every file is individually compressed as an ultra-compressed 7z archive and then renamed back to its original file name and extension.

WSA Next is the Windows Subsystem for Android installer and management app maintained by **WSA-Next / AT Tech Zone**. This repository only hosts payload files, `manifest.json`, and repository documentation. It does not contain the WSA Next application source.

## Current Manifest Metadata

| Field | Value |
|:------|:------|
| Manifest version | `1.2` |
| Channel | `stable` - Stable Release with Google Support |
| Android version | `17` |
| Architecture | `Universal` |
| Hosted WSA build | `2407.40000.4.0` |
| File count | 192 files |
| Original payload size | 3,938,132,100 bytes (~3.67 GiB) |
| Stored size | Sum of compressed archive sizes in `manifest.json` |
| Manifest | [`manifest.json`](manifest.json) |

Manifest download URL:

```text
https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/manifest.json
```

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
├── manifest.json
├── product.vhdx              # 7z archive bytes, original filename
├── system.vhdx               # 7z archive bytes, original filename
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

There is no `root` field in `manifest.json` because the payload is rooted at the repository itself.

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

The downloaded file has the original name and extension, but its bytes are a 7z archive. The WSA Next installer is responsible for detecting and extracting the archive according to the manifest's `compression` field. Files larger than GitHub's normal blob limit after compression are tracked with Git LFS; the manifest `url` already points to the correct download endpoint for each file.

## Manifest Format

Illustrative field layout (exact values are in [`manifest.json`](manifest.json) once the payload commit is published):

```json
{
  "schema_version": 1,
  "name": "WSA Next File Host",
  "version": "1.2",
  "channel": "stable",
  "release_name": "Stable Release with Google Support",
  "android_version": "17",
  "architecture": "Universal",
  "wsa_build": "2407.40000.4.0",
  "base_url": "https://raw.githubusercontent.com/WSA-Next/wsa-next-file-host/main/",
  "total_files": 192,
  "total_bytes": 3938132100,
  "stored_bytes": 1234567890,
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
      "compression": "7z",
      "archive_size": 123456789,
      "archive_sha256": "<64 lowercase hex>",
      "size": 2071986176,
      "sha256": "<64 lowercase hex>"
    }
  ]
}
```

### Field Reference

| Field | Meaning |
|:------|:--------|
| `name` | Original file name. |
| `path` | Path relative to the repository root and WSA root. No version folder prefix is included. |
| `url` | Full HTTPS download URL used by WSA Next. |
| `compression` | Compression format of the stored bytes. Currently `"7z"` for every file. |
| `archive_size` | Size in bytes of the stored/downloaded 7z archive. |
| `archive_sha256` | SHA-256 digest of the stored/downloaded 7z archive. Verify before extracting. |
| `size` | Size in bytes of the original file after extraction. |
| `sha256` | SHA-256 digest of the original file after extraction. Verify after extracting. |

Top-level `total_bytes` is the total size of all original files after extraction. Top-level `stored_bytes` is the total size of the compressed archives stored in the repository.

## How WSA Next Uses This Repository

1. Fetch `manifest.json` from the `main` branch.
2. For each entry, check whether the original file at local `path` is already present and valid.
3. For missing files, download `url` to a temporary `.part` path.
4. Verify `archive_size` and `archive_sha256` against the downloaded bytes.
5. Extract the 7z archive and write the extracted file to `path`.
6. Verify the extracted file against `size` and `sha256`.
7. Continue sequential installation with the verified payload.

No executable script from this repository is run by the installer. The payload is data only.

## Payload Contents

The repository root mirrors the WSA `WSA_2407.40000.4.0_x64` contents, including:

- `amd64/`, `Tools/`, `WsaClient/`, `WsaProxy/`, and `WsaService/`
- `Assets/`, `Fonts/`, `Images/`, `CustomInstall/`, and `Licenses/`
- `WSACrashUploader/` and `WsaSettingsBroker/`
- `microsoft.system.package.metadata/`
- Top-level manifest, metadata, and `.vhdx` files including `product.vhdx`, `system.vhdx`, `system_ext.vhdx`, `vendor.vhdx`, `userdata.vhdx`, and `metadata.vhdx`

The WSA files are third-party runtime materials. This repository does not relicense them. See [LICENSING.md](LICENSING.md) and the license files shipped inside the payload.

## Repository Files

| File | Purpose |
|:-----|:--------|
| [`manifest.json`](manifest.json) | Machine-readable mapping of every payload path to its repository URL, compressed size/hash, and original size/hash |
| [`LICENSE.md`](LICENSE.md) | WSA Next Source-Available / Community-Extension License for original WSA Next file-host materials |
| [`LICENSING.md`](LICENSING.md) | Scope and third-party licensing notice |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Contribution, compression, and manifest update workflow |
| [`SECURITY.md`](SECURITY.md) | Vulnerability reporting and integrity guidance |
| [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | Community standards |
| [`SUPPORT.md`](SUPPORT.md) | Help channels and frequently asked questions |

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

## Related Links

- [WSA Next main repository](https://github.com/WSA-Next/wsa-next)
- [WSA Next releases](https://github.com/WSA-Next/wsa-next/releases)
- [WSA Next File Host issues](https://github.com/WSA-Next/wsa-next-file-host/issues)
- [AT Tech Zone on YouTube](https://www.youtube.com/@AT_Tech_Zone)

## License

Original WSA Next file-host documentation and manifest compilation materials owned or controlled by WSA-Next / AT Tech Zone are provided under the [WSA Next License](LICENSE.md). The WSA binaries, images, packages, and other third-party files remain subject to their own licenses and terms; see [LICENSING.md](LICENSING.md).
