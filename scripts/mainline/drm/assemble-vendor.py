#!/usr/bin/env python3
"""Restack the staged DRM overlays on an explicitly pinned retaining vendor.

Host only. Keeps one candidate image and a separate, reusable DRM overlay.
Compares existing regular files in memory; never exports their contents.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
RECIPE = HERE.parent / "android/refresh-integrated-vendor.py"


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-vendor", type=Path, required=True)
    ap.add_argument("--base-sha256", required=True)
    ap.add_argument("--clearkey-stage", type=Path, required=True)
    ap.add_argument("--widevine-stage", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    os.umask(0o077)
    base = a.base_vendor.resolve(strict=True)
    out = a.out.resolve()
    if out.exists() or str(out).startswith(("/share/", "/home/user/a9-assets/")):
        raise ValueError("output must be a new local directory")
    if sha(base) != a.base_sha256:
        raise ValueError("base checksum mismatch")
    # Allow a worst-case image growth of three ext4 block groups plus overlay.
    reserve = base.stat().st_size + 512 * 1024**2
    if shutil.disk_usage(out.parent).free < 15 * 1024**3 + reserve:
        raise ValueError("candidate would leave less than 15 GiB free")
    spec = importlib.util.spec_from_file_location("refresh", RECIPE)
    refresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(refresh)
    ck = json.loads((a.clearkey_stage / "stage.json").read_text())["added"]
    wv = json.loads((a.widevine_stage / "stage.json").read_text())["files"]
    ledger = {}
    for stage, entries in ((a.clearkey_stage, ck), (a.widevine_stage, wv)):
        actual = {str(p.relative_to(stage / "overlay")) for p in (stage / "overlay").rglob("*") if p.is_file()}
        if actual != set(entries):
            raise ValueError("staged overlay membership differs from ledger")
        for member, row in entries.items():
            if member in ledger or member.startswith("/") or ".." in Path(member).parts:
                raise ValueError("invalid or duplicate overlay member")
            source = stage / "overlay" / member
            if source.is_symlink() or sha(source) != row["sha256"]:
                raise ValueError("staged overlay checksum mismatch: " + member)
            metadata = row.get("metadata", row)
            ledger[member] = dict(source=str(source), sha256=row["sha256"],
                                  mode=metadata["mode"], label=metadata["label"])
    before = set(refresh.vendor_files(base))
    # This delivery only adds DRM: refuse accidental replacement or conflicts.
    if before & ledger.keys() or any("hardware.drm" in p for p in before if p.startswith(("bin/hw/", "apex/"))):
        raise ValueError("base already packages DRM; reconcile explicitly")
    out.mkdir()
    overlay = out / "overlay"
    for member, row in ledger.items():
        dest = overlay / member
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(row["source"], dest)
    (out / "overlay.json").write_text(json.dumps(ledger, indent=2) + "\n")
    (out / "overlay.sha256").write_text("".join(row["sha256"] + "  " + member + "\n" for member, row in sorted(ledger.items())))
    command = [sys.executable, "-B", str(RECIPE), "--overlay-only", "--base-vendor", str(base),
               "--overlay", str(overlay), "--out", str(out / "image")]
    (out / "build-command.json").write_text(json.dumps(command, indent=2) + "\n")
    with (out / "build.log").open("w") as log:
        sp.run(command, check=True, stdout=log, stderr=sp.STDOUT)
    image = out / "image/vendor.img"
    build = json.loads((out / "image/build-result.json").read_text())
    if build["base_sha256"] != a.base_sha256 or set(build["changed"]) != set(ledger) or build["removed"]:
        raise ValueError("unexpected image changes")
    after = set(refresh.vendor_files(image))
    if after != before | ledger.keys():
        raise ValueError("image regular-file membership differs")
    # Capture bytes only in memory, including inherited private payloads.
    def content(img, member):
        return sp.run(["debugfs", "-R", "cat /" + member, str(img)],
                      check=True, capture_output=True).stdout
    for member in sorted(before):
        if content(base, member) != content(image, member):
            raise ValueError("inherited content changed: " + member)
        if refresh.metadata(base, member) != refresh.metadata(image, member):
            raise ValueError("inherited metadata changed: " + member)
    readback = {}
    for member, row in sorted(ledger.items()):
        info = refresh.metadata(image, member)
        digest = hashlib.sha256(content(image, member)).hexdigest()
        if digest != row["sha256"] or int(info["mode"], 8) != int(row["mode"], 8) or info["label"] != row["label"] or info["uid"] != "0" or info["gid"] != "0":
            raise ValueError("DRM readback/metadata mismatch: " + member)
        readback[member] = dict(sha256=digest, metadata=info)
    directory = "lib64/a9-widevine-r"
    stat = refresh.debug(image, "stat /" + directory)
    label = refresh.debug(image, "ea_get /" + directory + " security.selinux")
    if "Type: directory" not in stat or "Mode:  0755" not in stat or "u:object_r:vendor_file:s0" not in label:
        raise ValueError("private library directory metadata mismatch")
    with (out / "fsck.log").open("w") as log:
        sp.run(["e2fsck", "-fn", str(image)], check=True, stdout=log, stderr=sp.STDOUT)
    if sha(base) != a.base_sha256:
        raise ValueError("base changed during assembly")
    result = dict(host_only=True, phone_tested=False, base=str(base), base_sha256=a.base_sha256,
                  vendor=str(image), sha256=sha(image), bytes=image.stat().st_size,
                  overlay=str(overlay), overlay_files=len(ledger),
                  unchanged_regular_files=len(before), all_existing_regular_file_metadata_unchanged=True,
                  readback=readback, private_directory_mode="0755", private_directory_label="u:object_r:vendor_file:s0",
                  fsck="PASS", disk_free_bytes=shutil.disk_usage(out).free,
                  recipe_sha256=sha(RECIPE), assembler_sha256=sha(__file__))
    if result["disk_free_bytes"] < 15 * 1024**3:
        raise ValueError("host free-space floor violated")
    (out / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    (out / "SHA256SUMS").write_text(result["sha256"] + "  " + str(image) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "readback"}, indent=2))


if __name__ == "__main__":
    main()
