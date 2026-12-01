#!/usr/bin/env python3
"""Host-only ClearKey APEX overlay/candidate for an already retaining vendor.

Never mounts filesystems, runs target code or accesses a phone. Pins the cached
Android 16 Cuttlefish artifact and caller-selected source image. Does not convert
the vendor again. Does not install Widevine or claim DRM playback acceptance.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess as sp

HERE = Path(__file__).resolve().parent
APEX = "com.android.hardware.drm.clearkey.apex"
MEMBER = "apex/" + APEX
PIN = "da58fa31dc0032c96a57604988350b1bd45554ea140adc75201f64deee8f27e7"
DEFAULT = Path("/home/user/A9-build/mainline/android/dl/cf_arm64_x/tf/VENDOR/apex") / APEX


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(args, **kwargs):
    return sp.run(list(map(str, args)), check=True, **kwargs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--vendor", type=Path, required=True)
    ap.add_argument("--vendor-sha256", required=True)
    ap.add_argument("--apex", type=Path, default=DEFAULT)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--image", action="store_true", help="also create a vendor.img candidate")
    a = ap.parse_args()
    source = a.vendor.resolve(strict=True)
    out = a.out.resolve()
    if str(out).startswith(("/share/", "/home/user/a9-assets/")):
        raise ValueError("output must be local scratch")
    if sha(source) != a.vendor_sha256 or sha(a.apex) != PIN:
        raise ValueError("input checksum mismatch")
    spec = importlib.util.spec_from_file_location("metadata", HERE.parent / "android/refresh-integrated-vendor.py")
    meta = importlib.util.module_from_spec(spec); spec.loader.exec_module(meta)
    files = list(meta.vendor_files(source))
    conflicts = [p for p in files if (p.startswith("apex/") and "hardware.drm" in p)
                 or (p.startswith("bin/hw/") and "hardware.drm" in p)]
    if conflicts:
        raise ValueError("DRM service already packaged; reconcile explicitly")
    if a.image and shutil.disk_usage(out.parent).free < 15 * 1024**3 + source.stat().st_size:
        raise ValueError("candidate would leave less than 15 GiB host space")
    out.mkdir(parents=True, exist_ok=False)
    dst = out / "overlay" / MEMBER; dst.parent.mkdir(parents=True)
    shutil.copyfile(a.apex, dst)
    info = meta.metadata(source, "apex/com.android.hardware.usb.apex")
    if info["label"] != "u:object_r:vendor_apex_file:s0":
        raise ValueError("unexpected vendor APEX label")
    result = dict(host_only=True, phone_tested=False, source=str(source), source_sha256=a.vendor_sha256,
                  apex_source=str(a.apex), added={MEMBER: dict(sha256=PIN, bytes=dst.stat().st_size, metadata=info)})
    if a.image:
        target = out / "vendor.img"
        run(["cp", "--reflink=auto", "--sparse=always", source, target])
        label = out / "apex-label"; label.write_bytes(info["label"].encode() + b"\0")
        commands = [f"write {dst} /{MEMBER}", f"sif /{MEMBER} mode 010{info['mode']}",
                    f"sif /{MEMBER} uid {info['uid']}", f"sif /{MEMBER} gid {info['gid']}",
                    f"ea_set -f {label} /{MEMBER} security.selinux"]
        commands += [f"sif /{MEMBER} {t} @{int(info[t], 16)}" for t in ("atime", "mtime", "ctime", "crtime")]
        script = out / "install.debugfs"; script.write_text("\n".join(commands) + "\n")
        with (out / "install.log").open("wb") as log:
            run(["debugfs", "-w", "-f", script, target], stdout=log, stderr=sp.STDOUT)
        actual = run(["debugfs", "-R", "cat /" + MEMBER, target], capture_output=True).stdout
        if hashlib.sha256(actual).hexdigest() != PIN or meta.metadata(target, MEMBER) != info:
            raise ValueError("APEX byte/metadata readback mismatch")
        if set(meta.vendor_files(target)) != set(files) | {MEMBER}:
            raise ValueError("unexpected vendor path change")
        with (out / "fsck.log").open("wb") as log:
            run(["e2fsck", "-fn", target], stdout=log, stderr=sp.STDOUT)
        if target.stat().st_size != source.stat().st_size:
            raise ValueError("vendor image size changed")
        result.update(image=str(target), image_bytes=target.stat().st_size, image_sha256=sha(target),
                      readback="PASS", filesystem="PASS", added_paths=1)
    (out / "stage.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
