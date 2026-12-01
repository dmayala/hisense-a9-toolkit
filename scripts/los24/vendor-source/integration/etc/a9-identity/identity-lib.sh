# SPDX-License-Identifier: Apache-2.0
# SPDX-License-Identifier: MIT
# Pure parsers / copy functions, also sourced by the host fixture checks.
# Callers keep stdout private. No partition opens or writes in this library.
a9_mac_text() {
    tr 'A-F' 'a-f' | awk '
      {if(split($0,a,":")!=6) {bad=1; next}
       for(i=1;i<=6;i++) if(length(a[i])!=2 || a[i] !~ /^[0-9a-f]+$/) bad=1
       gsub(/:/, ""); v=$0; n++}
      END {if(bad || n!=1 || v=="000000000000" || v=="ffffffffffff" ||
          index("02468ace", substr(v,2,1))==0) exit 1; print v}'
}
a9_mac_le() {
    a9_hex=$1
    while [ -n "$a9_hex" ]; do
        a9_tail=${a9_hex#??}; a9_oct=${a9_hex%"$a9_tail"}
        a9_rev="$a9_oct ${a9_rev:-}"; a9_hex=$a9_tail
    done
    for a9_oct in $a9_rev; do printf "\\$(printf '%03o' "0x$a9_oct")"; done
    unset a9_rev
}
a9_bt_nv() {
    # libbtnv records: u8 id, writeflag, length, payload; address item 1 is LE.
    # Bound before parsing; reject partial, duplicate and unexpected records.
    [ -f "$1" ] && [ ! -L "$1" ] && [ "$(stat -c %s "$1")" -le 64 ] || return 1
    od -An -v -tu1 "$1" | awk '
      {for(i=1;i<=NF;i++) b[++n]=$i}
      END {p=1; while(p<=n) {
        if(p+2>n) exit 1; id=b[p++]; flag=b[p++]; len=b[p++];
        if(id<1 || id>3 || seen[id]++ || flag>1 || len!=(id==1?6:1) || p+len-1>n) exit 1;
        if(id==1) {for(i=0;i<6;i++) a[i]=b[p+i]; found++} p+=len
      }
      if(found!=1 || a[5]%2 || (a[0]+a[1]+a[2]+a[3]+a[4]+a[5])==0) exit 1;
      for(i=5;i>=0;i--) printf "%02x",a[i]; printf "\n"}'
}
a9_factory_mac() {
    [ -f "$1/wlan_mac.bin" ] && [ ! -L "$1/wlan_mac.bin" ] || return 1
    sed -n 's/^Intf0MacAddress=\([0-9A-Fa-f]\{12\}\)\r\{0,1\}$/\1/p' "$1/wlan_mac.bin" |
        sed 's/../&:/g;s/:$//' | a9_mac_text
}
a9_soc0_live() {
    # Downstream's six names are not all exported by mainline socinfo. Mainline
    # publishes the SAME SMEM fields in soc_device + qcom_socinfo debugfs.
    a9_sys=$1 a9_out=$2
    A9_INPUT_REASON=soc0-directory
    mkdir -p "$a9_out" || return 1
    for a9_n in hw_platform platform_subtype platform_subtype_id platform_version revision soc_id; do
        A9_INPUT_REASON=soc0-$a9_n
        if [ -r "$a9_sys/devices/soc0/$a9_n" ]; then
            head -c 128 "$a9_sys/devices/soc0/$a9_n" > "$a9_out/$a9_n" || return 1
        else
            case "$a9_n" in
                soc_id|revision) return 1;;
                hw_platform)
                    read -r a9_hw < "$a9_sys/kernel/debug/qcom_socinfo/hardware_platform" || return 1
                    # Qualcomm platform enum, not a copied board value.
                    case "$a9_hw" in
                        1) echo Surf;; 2) echo FFA;; 3) echo Fluid;; 6) echo MTP;;
                        8) echo Liquid;; 10) echo CDP;; 11) echo QRD;; *) return 1;;
                    esac > "$a9_out/$a9_n";;
                platform_subtype_id|platform_subtype)
                    read -r a9_sub < "$a9_sys/kernel/debug/qcom_socinfo/hardware_platform_subtype" || return 1
                    case "$a9_sub" in ''|*[!0-9]*) return 1;; esac
                    if [ "$a9_n" = platform_subtype_id ]; then echo "$a9_sub";
                    else [ "$a9_sub" = 0 ] || return 1; echo Unknown; fi > "$a9_out/$a9_n";;
                platform_version)
                    head -c 128 "$a9_sys/kernel/debug/qcom_socinfo/platform_version" > "$a9_out/$a9_n" || return 1;;
            esac
        fi
        [ -s "$a9_out/$a9_n" ] && [ "$(wc -c < "$a9_out/$a9_n")" -lt 128 ] || return 1
    done
}
# A board/SoC compatibility profile, never a unit ID or calibration fallback.
# R131 sensor JSON selects QRD + 444; all six values describe this supported
# platform. DT includes 417 as another compatible alias, but 444 additionally
# selects the A9 Bengal defaults. Require the exact live A9/SM6115 board tuple.
a9_soc0_profile() {
    a9_sys=$1 a9_out=$2
    a9_dt=$a9_sys/firmware/devicetree/base
    A9_INPUT_REASON=soc0-platform-compatible
    [ -r "$a9_dt/compatible" ] || return 1
    tr '\000' '\n' < "$a9_dt/compatible" | grep -Fx hisense,hlte556n >/dev/null || return 1
    tr '\000' '\n' < "$a9_dt/compatible" | grep -Fx qcom,sm6115 >/dev/null || return 1
    A9_INPUT_REASON=soc0-platform-board
    a9_board=$(od -An -v -tx1 "$a9_dt/qcom,board-id" | tr -d ' \n') || return 1
    [ "$a9_board" = 0001000b00000000 ] || return 1
    A9_INPUT_REASON=soc0-platform-soc
    a9_msm=$(od -An -v -tx1 "$a9_dt/qcom,msm-id" | tr -d ' \n') || return 1
    case "$a9_msm" in 000001bc00010000|000001a100010000000001bc00010000) ;; *) return 1;; esac
    mkdir -p "$a9_out" || return 1
    printf 'QRD\n' > "$a9_out/hw_platform" &&
    printf '444\n' > "$a9_out/soc_id" &&
    printf '1.0\n' > "$a9_out/revision" &&
    printf '65536\n' > "$a9_out/platform_version" &&
    printf '0\n' > "$a9_out/platform_subtype_id" &&
    printf 'Unknown\n' > "$a9_out/platform_subtype"
}
a9_soc0() {
    A9_SOC0_SOURCE=live
    if a9_soc0_live "$1" "$2"; then return 0; fi
    A9_SOC0_SOURCE=platform-profile
    a9_soc0_profile "$1" "$2"
}
a9_registry() {
    A9_INPUT_REASON=registry-path
    [ -d "$1/sensors" ] && [ ! -L "$1/sensors" ] || return 1
    # Read-only filesystem; no mutable donor archive and no links/special files.
    A9_INPUT_REASON=registry-file-types
    find "$1/sensors" ! -type d ! -type f > "$2/specials" || return 1
    [ ! -s "$2/specials" ] || return 1
    A9_INPUT_REASON=registry-size
    a9_size=$(du -sk "$1/sensors") || return 1; a9_size=${a9_size%%[[:space:]]*}
    [ "$a9_size" -le 4096 ] || return 1
    A9_INPUT_REASON=registry-files
    cp -R "$1/sensors" "$2/sensors" || return 1
    rm "$2/specials"
}

a9_modem_copy() {
    # Runtime passes only a checked by-name BLOCK input. Tests use synthetic
    # regular inputs. The partition is never an output, and no RW open occurs.
    timeout 10 dd if="$1" of="$2" bs=4096 count=$(( $3 / 4096 )) 2>/dev/null || return 1
    [ "$(stat -c %s "$2")" = "$3" ]
}
