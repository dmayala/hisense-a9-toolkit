#!/bin/sh
# Verify the downloaded release files: SHA256SUMS first, then (optional) its signature.
#   ./verify-release.sh RELEASE_DIR [ALLOWED_SIGNERS_FILE]
# The signature check runs only when SHA256SUMS.sig exists in RELEASE_DIR and an allowed-signers file is
# given: `ssh-keygen -Y verify` with namespace "a9-release" (signer identity "a9-release").
set -eu
dir=${1:?usage: verify-release.sh RELEASE_DIR [ALLOWED_SIGNERS_FILE]}
allowed=${2:+$(cd "$(dirname "$2")" && pwd)/$(basename "$2")}
cd "$dir"
sha256sum --ignore-missing -c SHA256SUMS
if [ -f SHA256SUMS.sig ] && [ -n "$allowed" ]; then
    ssh-keygen -Y verify -f "$allowed" -I a9-release -n a9-release -s SHA256SUMS.sig < SHA256SUMS
    echo "signature OK"
elif [ -f SHA256SUMS.sig ]; then
    echo "SHA256SUMS.sig present but no allowed-signers file given: signature NOT checked" >&2
else
    echo "no signature published for this release: compare SHA256SUMS with the copy in the release notes" >&2
fi
