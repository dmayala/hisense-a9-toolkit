# The fallback TA files are immutable payloads on the read-only vendor image.
firmware_ready() {
    [ "$(getprop ro.boot.slot_suffix)" = _a ] || return 1
    awk '
        function has(options, key) {return index("," options ",", "," key ",") != 0}
        $5=="/vendor" {
            n++; good=has($6,"ro")
            for(i=7;i<=NF;i++) if($i=="-") {
                good=good && $(i+1)=="ext4" && has($(i+3),"ro")
                break
            }
        }
        END {exit !(n==1 && good)}' /proc/self/mountinfo || return 1
    [ -r /vendor/firmware_mnt/image/keymaster64.mdt ] || return 1
}
