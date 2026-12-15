# MAXSAVE Desktop x64

The Desktop packages workflow builds one launcher per OS using Python 3.12
and PyInstaller. Only a manual main run uploads candidates, retained for 7 days.
No signing key is used by CI. The signed native ZIP is embedded unchanged.
The extra outer signature authenticates the launcher and its bundled Python code.

Release operator

1. Dispatch Desktop packages on main. Record the full commit and all three inner ZIP hashes from the job summaries. Unpack the three GitHub artifact wrappers into a new directory. Leave each MAXSAVE-*.zip intact. Check all hashes independently before signing.
2. From a trusted checkout with cryptography installed, run
   `python desktop/release.py sign DIRECTORY COMMIT`. The encrypted private key stays in ~/MAXSAVE-release-keys. Never upload that directory.
3. Check the repository immutable release setting before publishing. Stage only the three inner ZIPs, SHA256SUMS and SHA256SUMS.sig in a draft at the exact commit. Verify the downloaded draft assets with `python desktop/release.py verify DIRECTORY COMMIT`. Publish only after approval and check the published release has immutable=true. Never repoint an existing tag.

Installation and updates

Use a trusted copy of the verifier and public key independent of the candidate.
Obtain the intended full commit separately. Before extracting a new version run
`python desktop/release.py verify DIRECTORY COMMIT --target linux-x64`
(or macos-x64, windows-x64). On failure stop and retain the previous version.
Extract into a new directory. Do not merge extracted files with another version.
These are project signatures, not Apple notarization or Microsoft Authenticode.
Do not disable operating system security protections.

Launch MAXSAVE, MAXSAVE.exe or MAXSAVE.app to open the loopback wallet.
From Terminal use the binary (macOS MAXSAVE.app/Contents/MacOS/MAXSAVE)
with --self-test, --pq-wallet, --mine ADDRESS or relay --help.
Use a separate relay data directory. Public Funnel requires Tailscale and explicit --publish-funnel.
Keep wallet backups offline. On changing builds, journal replay may be needed.
The desktop app does not auto-download desktop updates.
