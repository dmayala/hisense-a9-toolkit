# Boot-lifetime successful fscrypt setup, never reconstructed from logs.
crypto_state_read=0; wrapped_key_68=0; native_wrapped_xts=0
fbe_dev=$(awk '$5=="/data" {print $3}' /proc/self/mountinfo) || fbe_dev=
case "$fbe_dev" in ''|*[!0-9:]*|0:0) fbe_dev=;; esac
fbe_params=/sys/module/fscrypto/parameters
fbe_wrapped=$(cat "$fbe_params/a9_fbe_wrapped_68" 2>/dev/null) &&
fbe_native=$(cat "$fbe_params/a9_fbe_native_xts" 2>/dev/null) && crypto_state_read=1
if [ "$crypto_state_read" = 1 ] && [ -n "$fbe_dev" ]; then
    [ "$fbe_wrapped" != "$fbe_dev" ] || wrapped_key_68=1
    [ "$fbe_native" != "$fbe_dev" ] || native_wrapped_xts=1
fi
printf 'crypto_state_read %s\nwrapped_key_68 %s\nnative_wrapped_xts %s\n' \
    "$crypto_state_read" "$wrapped_key_68" "$native_wrapped_xts"
