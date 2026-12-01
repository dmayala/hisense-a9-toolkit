# RC2 publish checklist (user-approved publish only)

Status: prepared 2026-12-01. Nothing here has been run. Do not push, sign or create the release without the user's go.

## 0. Before anything
* Merge `worker/claude-rc2-release` into `main` of the toolkit repo (the export reads `main`).
* Staged assets: `/share/build/los24-rc2-release/assets/` (8 files; see `rc2-packaging.md` for sizes and hashes). Re-run `sha256sum -c SHA256SUMS` there.

## 1. Copybara export of the toolkit repo
```sh
scripts/release/export.sh toolkit                       # dry run + pii gate; read the report
A9_RELEASE_ALLOW_PUBLIC=1 scripts/release/export.sh toolkit --push   # only after the dry run is clean and the user says go
```
Expected: pii-scan "denylist entries: 46", 0 personal hits. The TWRP and device repos are exported the same way (`export.sh twrp`, `export.sh device`); the TWRP device commit for this release is `c780683` (CI run 46682032114).

## 2. Sign SHA256SUMS (SSH, namespace a9-release)
```sh
cd /share/build/los24-rc2-release/assets
ssh-keygen -Y sign -f ~/.ssh/<github-key> -n a9-release SHA256SUMS      # writes SHA256SUMS.sig
curl -fsSL https://github.com/dmayala.keys | sed 's/^/a9-release /' > /tmp/allowed_signers
../kit/a9-owner-kit/verify-release.sh . /tmp/allowed_signers            # must print "signature OK"
ssh-keygen -lf ~/.ssh/<github-key>.pub                                  # fingerprint for the notes
```
`<github-key>` is the private key whose public half is listed on github.com/dmayala.keys.

## 3. Draft GitHub release
GitHub allows 2 GiB per asset; the largest file is `system.img.xz` at 855 MB, so every asset fits.
```sh
gh release create RC2 --repo dmayala/hisense-a9-toolkit --draft --title "LineageOS 24 RC2 for Hisense A9 (HLTE556N)" \
  --notes-file docs/release/README-xda-draft.md \
  /share/build/los24-rc2-release/assets/{a9-owner-kit-RC2.tar.xz,a9-owner-lp,boot.img,dtbo.img,recovery.img,release.json,system.img.xz,SHA256SUMS,SHA256SUMS.sig}
```
Add the key fingerprint and the `SHA256SUMS` text to the notes before publishing the draft. Check the draft page, then publish it (user action).

## 4. XDA post text
> **LineageOS 24 (Android 17) for the Hisense A9 (HLTE556N), release candidate 2**
> Test-key build, fresh install only, no GApps. Hardware-backed file encryption, working Wi-Fi, Bluetooth, audio, sensors and E Ink display. Because Hisense firmware cannot be redistributed, you build the vendor image on your own computer from your own stock firmware package, using the owner kit.
> **Read the README first**: it lists what works, what was not tested (no SIM, GPS or fingerprint), the install steps, and how to go back to stock. Always take a full EDL backup before you start. Downloads, hashes and the signature are on the release page: https://github.com/dmayala/hisense-a9-toolkit/releases/tag/RC2 (README: the release notes on that page).
> Use the TWRP from this release. Verify every file against `SHA256SUMS` and the SSH signature. Do not post your backup folders, IMEI, serial number or MAC addresses when reporting problems.
