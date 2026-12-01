#!/usr/bin/env python3
"""Build a host-only stock-A9 Widevine L3 prototype overlay; never runs it.

All Android R C++/HIDL/crypto dependencies are private. Stable Bionic and log
come from SYSTEM. The prototype forces the stock binary's supported L3 branch,
omits the stock migration helper, and never reads provisioning or device data.
agent must assemble, check namespaces/policy and qualify it on the phone.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess as sp
import zipfile

BUILD = Path("/home/user/A9-build/mainline")
STOCK = Path("/home/user/a9-assets/HLTE556N/super_5.img")
STOCK_SYSTEM = STOCK.with_name("super_2.img")
STOCK_SHA = "ff97725746919ab95aaadc1c59777486dcc3fb7f2cbb39ff22e845a235f52204"
VNDK = BUILD / "adsp/d2-v8-20261017/system-image/system/system_ext/apex/com.android.vndk.v30.apex"
VNDK_SHA = "da35d5bff904b582b7745ff400200e75178a2baca5b18b94c263ea890a658bef"
R_SYSTEM_PINS = {"system/lib64/libcgrouprc.so": "21fe8584ee9c1fcea79023efdd858f8f5cfdbfa1d8234275adbee7f613312a04"}
PRIVATE = "lib64/a9-widevine-r"
SERVICE = "bin/hw/android.hardware.drm@1.3-service.widevine"
# These are the R libraries' stable Android runtime dependencies. All other
# names must resolve inside the stock vendor or pinned R VNDK APEX.
STABLE = {"libc.so", "libm.so", "libdl.so", "liblog.so", "libvndksupport.so"}
READELF = Path("/nix/store/f2n16g0sj97brhnfvj6wavpgv0qix94b-android-sdk-ndk-27.0.12077973/libexec/android-sdk/ndk/27.0.12077973/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(image, member):
    return sp.check_output(["debugfs", "-R", "cat /" + member, str(image)], stderr=sp.DEVNULL)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--patchelf", type=Path, default=Path("/nix/store/gx2l0rnp3qcnysdddkg9dqnh2mz6w08k-patchelf-0.15.2/bin/patchelf"))
    a = ap.parse_args(); out = a.out.resolve()
    if str(out).startswith(("/share/", "/home/user/a9-assets/")):
        raise ValueError("output must be local scratch")
    if sha(STOCK) != STOCK_SHA or sha(VNDK) != VNDK_SHA:
        raise ValueError("stock/VNDK input checksum mismatch")
    if shutil.disk_usage(out.parent).free < 15 * 1024**3 + 160 * 1024**2:
        raise ValueError("insufficient VNDK extraction scratch budget")
    out.mkdir(parents=True, exist_ok=False)
    payload = out / "vndk30.img"
    with zipfile.ZipFile(VNDK) as z, z.open("apex_payload.img") as src, payload.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    overlay = out / "overlay"; records = {}; queued = [(SERVICE, "vendor", SERVICE)]
    queued.append(("lib64/libwvhidl.so", "vendor", PRIVATE + "/libwvhidl.so"))
    copied = set()
    try:
        while queued:
            member, origin, dest = queued.pop(0)
            if dest in copied:
                continue
            copied.add(dest)
            image = {"vendor": STOCK, "vndk30": payload, "system-r": STOCK_SYSTEM}[origin]
            data = read(image, member)
            if origin == "system-r" and hashlib.sha256(data).hexdigest() != R_SYSTEM_PINS.get(member):
                raise ValueError("unrecognized stock platform library: " + member)
            if not data.startswith(b"\x7fELF"):
                raise ValueError("missing ELF dependency: " + member)
            target = overlay / dest; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
            before = hashlib.sha256(data).hexdigest()
            text = sp.check_output([str(READELF), "-d", str(target)], text=True)
            needed = re.findall(r"Shared library: \[(.*?)\]", text)
            rpath = "/vendor/" + PRIVATE
            sp.run([str(a.patchelf), "--set-rpath", rpath, str(target)], check=True)
            records[dest] = dict(source=str({"vendor": STOCK, "vndk30": VNDK, "system-r": STOCK_SYSTEM}[origin]),
                                 member=member, source_sha256=before, sha256=sha(target), needed=needed,
                                 runpath=rpath, mode="0755" if dest == SERVICE else "0644",
                                 label="u:object_r:hal_drm_widevine_exec:s0" if dest == SERVICE else "u:object_r:vendor_file:s0")
            for name in needed:
                if name in STABLE:
                    continue
                candidate = "lib64/" + name
                vendor = read(STOCK, candidate)
                origin = "vendor" if vendor.startswith(b"\x7fELF") else "vndk30"
                if origin == "vndk30" and not read(payload, candidate).startswith(b"\x7fELF"):
                    candidate = "system/lib64/" + name
                    origin = "system-r"
                queued.append((candidate, origin, PRIVATE + "/" + name))
        # Keep registration/interface declarations. Replace only migration and
        # obsolete cpuset writes, and force the verified built-in L3 code path.
        rc = read(STOCK, "etc/init/android.hardware.drm@1.3-service.widevine.rc").decode()
        rc = rc[rc.index("service vendor.drm-widevine-hal-1-3 "):]
        rc = rc.replace("    writepid /dev/cpuset/foreground/tasks", "    task_profiles ProcessCapacityHigh")
        rc += "\n    setenv FORCE_LEVEL3_OEMCRYPTO yes\n"
        rc = "on post-fs-data\n    mkdir /data/vendor/mediadrm 0770 media mediadrm\n    restorecon_recursive /data/vendor/mediadrm\n\n" + rc
        texts = {"etc/init/android.hardware.drm@1.3-service.widevine.rc": rc.encode(),
                 "etc/vintf/manifest/manifest_android.hardware.drm@1.3-service.widevine.xml":
                 read(STOCK, "etc/vintf/manifest/manifest_android.hardware.drm@1.3-service.widevine.xml")}
        for name, data in texts.items():
            target = overlay / name; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(data)
            records[name] = dict(sha256=sha(target), mode="0644", label="u:object_r:vendor_configs_file:s0")
        result = dict(host_only=True, phone_tested=False, status="PROTOTYPE", forced_security_level="L3",
                      stock_sha256=STOCK_SHA, vndk30_sha256=VNDK_SHA, stock_system_member_pins=R_SYSTEM_PINS, files=records,
                      limitations="Requires generated linker namespace, enforcing SELinux and on-phone session/license/decryption qualification; no full vendor image produced")
        (out / "stage.json").write_text(json.dumps(result, indent=2) + "\n")
        print("WIDEVINE_L3_OVERLAY", len(records), "files; phone untested")
    finally:
        payload.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
