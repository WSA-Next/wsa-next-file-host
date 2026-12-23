# Licensing and Third-Party Notices

## Primary license

Original WSA Next file-host materials owned or controlled by WSA-Next / AT Tech Zone in this repository - including the repository documentation and the compilation and structure of `manifest.json` - are licensed under the [WSA Next Source-Available / Community-Extension License](LICENSE.md). This is a custom source-available license, not an OSI-approved open-source license.

## Scope exclusions

The top-level license does **not** relicense the WSA payload files, images, packages, or other third-party materials stored in this repository. This includes, without limitation:

- Windows Subsystem for Android files, scripts, metadata, and `.vhdx` images
- Microsoft packages, libraries, binaries, and other Microsoft materials
- Google, Android, LineageOS, and other third-party applications, libraries, fonts, images, and tools
- The separate `LICENSE` files and notices contained in the payload, including `Licenses/` entries and license files in individual components

Those materials remain subject to their respective upstream licenses, notices, and redistribution conditions. Preserve all upstream copyright, attribution, and license notices when handling or redistributing them.

Where a file-level notice, component license, or payload license identifies different terms, that notice or license controls its scope. Nothing in [LICENSE.md](LICENSE.md) overrides a third-party license or grants ownership of third-party materials.

## Compression and manifest metadata

Each payload file is stored as an individually compressed 7z archive and renamed to its original file name and extension. `manifest.json` records the destination path relative to `wsanext.exe`, payload paths, URLs, compressed archive sizes and SHA-256 hashes, and original file sizes and SHA-256 hashes so WSA Next can verify downloads and extraction. The manifest metadata is WSA Next project material; neither compression nor manifest recording changes the license of the files described.

## No additional grant

This document is a repository licensing guide. It does not grant rights to WSA, Microsoft, Google, Android, or any other third-party materials beyond the terms supplied by their respective rights holders. The applicable license text and notices control.
