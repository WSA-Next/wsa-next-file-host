# Support

## Getting Help

If you need help with the WSA Next File Host, here are the available support channels:

### Documentation

- [README](README.md) - Repository overview, compression format, and manifest schema
- [Manifest](manifest.json) - Paths, URLs, archive hashes, and original file hashes
- [Contributing Guide](CONTRIBUTING.md) - Compression, manifest update, and validation workflow
- [Security Policy](SECURITY.md) - Private reporting for security or integrity issues
- [Licensing Guide](LICENSING.md) - License scope and third-party notices

### Community Support

| Channel | Link | Best For |
|:--------|:-----|:---------|
| GitHub Issues | [Open an Issue](https://github.com/WSA-Next/wsa-next-file-host/issues) | Broken URLs, manifest errors, mismatched hashes |
| GitHub Discussions | [WSA Next Discussions](https://github.com/WSA-Next/wsa-next/discussions) | Questions and general help |
| YouTube | [@AT_Tech_Zone](https://www.youtube.com/@AT_Tech_Zone) | Video tutorials and guides |

### Contact

- **YouTube**: [@AT_Tech_Zone](https://www.youtube.com/@AT_Tech_Zone)
- **Buy Me a Coffee**: [mrcyberdev](https://buymeacoffee.com/mrcyberdev)

For application bugs, installer features, or UI issues, use the [main WSA Next repository](https://github.com/WSA-Next/wsa-next/issues). For security vulnerabilities or tampered assets, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Frequently Asked Questions

### General

**Q: What is this repository?**
A: It is the public payload host for files used by the WSA Next installer. The payload files are stored directly in the repository, compressed individually as 7z archives and renamed back to their original file names and extensions. `manifest.json` maps each path to its download URL, archive hash, and original file hash.

**Q: Is this the WSA Next installer?**
A: No. This repository does not contain the desktop app, installer source, or build pipeline. Download WSA Next from the [official releases page](https://github.com/WSA-Next/wsa-next/releases/latest).

**Q: Which payload does this repository describe?**
A: Manifest version `1.2`, architecture `Universal`, stable release channel with Google Support and Android 17 metadata, hosting the 192-file WSA build set. See [`manifest.json`](manifest.json) for exact metadata and hashes.

**Q: Why are files compressed with 7z but keep their original extension?**
A: Compressing each file separately reduces repository storage and download size. Renaming the `.7z` archive back to the original file name preserves the destination path and file layout expected by WSA Next. The manifest marks every entry with `"compression": "7z"`, so the installer knows to extract the bytes after download.

**Q: Is there a wrapper folder in the repository?**
A: No. Top-level payload files such as `product.vhdx`, `system.vhdx`, and `AppxManifest.xml` are directly in the repository root. Subfolders such as `amd64/`, `Tools/`, `WsaClient/`, and `Licenses/` are also directly at the repository root. There is no `WSA_2407.40000.4.0_x64/` folder and no `root` field in the manifest. The local install folder is controlled separately by `destination_path`.

### Downloading

**Q: What does `destination_path` in `manifest.json` control?**
A: It is the folder where WSA Next writes extracted payload files, relative to the folder containing `wsanext.exe`. `"/"` writes directly beside `wsanext.exe`, `"/runtime/wsa/"` creates `runtime/wsa/` inside that folder, and `"/engine/"` creates `engine/` inside that folder. Every entry's `path` is placed under that destination root.

**Q: How do I download one file?**
A: Open [`manifest.json`](manifest.json), find the entry by `path`, and use its `url` field. Normal files use `raw.githubusercontent.com`; large converted files tracked with Git LFS use `media.githubusercontent.com`.

**Q: What is the difference between `archive_size` and `size`?**
A: `archive_size` is the size of the compressed 7z file stored in the repository. `size` is the size of the original file after extraction. The same distinction applies to `archive_sha256` and `sha256`.

**Q: How do I extract a stored file?**
A: Download the file using its manifest `url`, verify `archive_size` and `archive_sha256`, then extract the 7z archive with 7-Zip. Inside the archive is the single original file with the original name. Verify the extracted file against `size` and `sha256`.

**Q: Why does a URL contain `%2520`?**
A: The payload path `Licenses/Rust%20crates/LICENSE` literally contains `%20`. In an HTTP URL the percent sign itself must be encoded as `%25`. Use the full `url` from `manifest.json` to avoid mistakes.

**Q: A download failed with 404, 403, or a network error. What should I do?**
A: Confirm you are using the URL from the current `manifest.json`. If it still fails, open an issue with the `path`, `url`, manifest version, and HTTP status. Do not guess alternate URLs.

### Integrity and Security

**Q: How do I verify a file?**
A: First check the downloaded archive against `archive_size` and `archive_sha256`. After extraction, check the original file against `size` and `sha256`.

**Q: The hash does not match. What now?**
A: Delete the partial or corrupted download, clear any proxy cache, and retry once from the manifest URL. If the mismatch persists, stop and report it privately using [SECURITY.md](SECURITY.md).

**Q: I found a vulnerability in WSA or a bundled package.**
A: Third-party vulnerabilities should be reported to their respective upstream maintainers. If the issue is in this repository's manifest, compression layout, hashes, or stored files, report it privately under [SECURITY.md](SECURITY.md).

### Licensing and Redistribution

**Q: Is WSA Next file-host content open source?**
A: Original WSA Next materials in this repository use the custom [WSA Next Source-Available / Community-Extension License](LICENSE.md), which is not OSI-approved. The WSA and third-party binaries are not relicensed by that license. See [LICENSING.md](LICENSING.md).

**Q: Can I redistribute the hosted WSA files?**
A: The file host does not grant redistribution rights for third-party binaries. Check the upstream licenses and notices shipped with the payload, and consult maintainers before redistributing.

### Updates

**Q: Can I install multiple WSA versions from this host?**
A: The manifest currently describes one payload set. Additional versions would use separate manifest metadata or entries in the future.

**Q: Who maintains this repository?**
A: The WSA-Next / AT Tech Zone maintainers, together with contributors to the main WSA Next project.

## Feature Requests

Have an idea for improving the manifest or documentation? Open an issue on the [file-host repository](https://github.com/WSA-Next/wsa-next-file-host/issues). For WSA Next app features, use the [main repository](https://github.com/WSA-Next/wsa-next/issues).

## Contributing

Want to help improve the manifest or documentation? See our [Contributing Guide](CONTRIBUTING.md) for details.
