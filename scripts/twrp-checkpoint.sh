# Shared by the host TWRP helpers after recovery is ready. No unmount: fscrypt
# keys belong to the mounted superblock. Commit pending f2fs writes before any
# reboot or --stay handoff (the owner may reboot outside twrp.sh).
a9_twrp_commit_data() {
  A9_TWRP_COMMIT_PENDING=0
  "$ADB" shell '
    data_mount() { awk '\''$2 == "/data" {print $3 " " $4; exit}'\'' /proc/mounts; }
    disabled() { case ",$1," in *,checkpoint=disable,*|*,checkpoint=disable:*,*) return 0;; *) return 1;; esac; }
    current=$(data_mount) || exit 1
    if [ "${current%% *}" = f2fs ] && disabled "${current#* }"; then
      echo "-- committing TWRP Data checkpoint"
      mount -o remount,checkpoint=enable /data || exit 1
      current=$(data_mount) || exit 1
      if [ "${current%% *}" != f2fs ] || disabled "${current#* }"; then
        echo "ERROR: Data checkpoint is still disabled or Data disappeared; keep recovery running" >&2
        exit 1
      fi
    fi
    sync
  ' </dev/null || { echo 'ERROR: could not commit/sync TWRP Data; do not reboot.' >&2; return 1; }
}

# Preserve writes even on a failed backup/restore. Normal completion commits
# explicitly before handing off; clearing PENDING above prevents a second try
# after a commit error and prevents this trap running after Android has booted.
a9_twrp_checkpoint_guard() {
  A9_TWRP_COMMIT_PENDING=1
  trap 'a9_twrp_checkpoint_exit $?' EXIT
}
a9_twrp_checkpoint_exit() {
  local rc=$1
  trap - EXIT
  if [ "${A9_TWRP_COMMIT_PENDING:-0}" = 1 ]; then
    a9_twrp_commit_data || rc=1
  fi
  exit "$rc"
}
