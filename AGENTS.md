# ViceSub repository guide

- macOS app sources and build scripts live in `apps/macos`. The static, responsive companion lives in `apps/web`.
- Keep the recognition protocol and resource release metadata in `core/recognition`. Keep the platform-neutral LAN service in `core/server`. Future desktop and mobile hosts can reuse these boundaries.
- Run the macOS build from the repository root with `bash apps/macos/Scripts/build.sh <download-cache>`. Verify an existing app with its bundled Python and `apps/macos/Scripts/verify.py`.
- Run `python3 -m unittest discover -s core/server -p 'test_*.py'` for the LAN protocol. Document protocol changes in `docs/web-protocol.md`.
- Preserve the desktop upgrade path for existing settings and resources. Update both Simplified Chinese and English when changing app copy.
- Commit source and small original assets. Keep downloaded game databases, local recordings, private keys and generated distribution files out of Git.
