#!/system/bin/sh
# agent runs this inside an already authorized root shell. Read-only, one shot.
# Never reads pixels, app logs, cmdline, properties, serials or register debugfs.
set -u
show() {
    if [ -r "$1" ]; then
        printf '\n[%s]\n' "$1"
        cat "$1"
    fi
}
printf 'a9-eink bridge freeze snapshot v1\n'
show /proc/uptime
for p in full_input input_rectangles hv_hold_ms hv_hold_interactive_ms hv_max_ms prewarm; do
    show "/sys/module/a9_eink/parameters/$p"
done
for p in min_off_ms max_on_ms allow_power_on; do
    show "/sys/module/fp9929a/parameters/$p"
done
show /sys/module/panel_hisense_hlte556n_eink/parameters/stock_reset
for base in /sys/class/drm/card*-*/eink; do
    for p in status stall_recovery stall_snapshot rail_diag input_stats; do
        show "$base/$p"
    done
done
show /sys/bus/i2c/devices/0-000f/a9_init
show /sys/kernel/debug/a9_eink/input_rectangles
printf '\n[driver-only retained dmesg]\n'
# Filter on the driver prefix, never grep surrounding application/AVC lines.
dmesg | sed -n -E '/^\[[[:space:]]*[0-9.]+\] (fp9929a 0-0048:|tc358767 0-000f:|a9-eink eink-display:|panel-hisense-hlte556n-eink )/p' | tail -n 384
