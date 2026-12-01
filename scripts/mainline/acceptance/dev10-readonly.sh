#!/system/bin/sh
# agent runs this once as root. Inventory only; never opens a camera/codec,
# subscribes to sensors, starts GNSS, plays audio, or changes settings/services.
# No raw diagnostics, file output, device/account IDs, coordinates or addresses.
set +x
set +v
exec 2>/dev/null
set -eu
PATH=/system/bin:/system/xbin
export PATH LC_ALL=C
[ "$#" = 0 ] || { echo 'collector FAIL reason=arguments'; exit 2; }
[ "$(id -u)" = 0 ] || { echo 'collector FAIL reason=root_required'; exit 2; }
command -v timeout >/dev/null && command -v awk >/dev/null && command -v printf >/dev/null || {
    echo 'collector FAIL reason=tools_unavailable'; exit 2;
}
# Every command is fixed below; no fixture path or command override on the phone.
# Exit errors/timeouts discard partial output, including apparent positive data.
query() {
    RC=0
    case "$1" in
        dumpsys) RAW=$(timeout 35 dumpsys -t 30 "$2" 2>/dev/null) || RC=$?;;
        *) RAW=$(timeout 15 "$@" 2>/dev/null) || RC=$?;;
    esac
    if [ "$RC" != 0 ]; then RAW=; fi
}
FILTER='
function row(k,ok,details) { print k, (ok ? "PASS" : "FAIL"), details }
function sensor(s) {
 if(s ~ /android.sensor.accelerometer[ \t(]/) return "accel"
 if(s ~ /android.sensor.gyroscope[ \t(]/) return "gyro"
 if(s ~ /android.sensor.magnetic_field[ \t(]/) return "mag"
 if(s ~ /android.sensor.light[ \t(]/) return "light"
 if(s ~ /android.sensor.proximity[ \t(]/) return "proximity"
 if(s ~ /android.sensor.step_counter[ \t(]/) return "step_counter"
 if(s ~ /android.sensor.step_detector[ \t(]/) return "step_detector"
 return ""
}
function hex(s, n,i,c) {
 n=0; sub(/^0x/,"",s); s=tolower(s)
 if(s !~ /^[0-9a-f]+$/ || length(s)>8) return 0
 for(i=1;i<=length(s);i++) { c=index("0123456789abcdef",substr(s,i,1))-1; n=n*16+c }
 return n
}
mode=="hal" {
 # lshal is restricted to registered binderized services; never VINTF/lazy.
 # service list contributes registered AIDL endpoints. No names are exported.
 if(match($0,/android[.]hardware[.][a-zA-Z0-9_.@]+::I[A-Za-z0-9_]+\/[A-Za-z0-9_\/-]+/)) {
  s=substr($0,RSTART,RLENGTH); registered[s]=1
 }
 if($0 ~ /^[ \t]*[0-9]+[ \t]+android[.]hardware[.]/ &&
    match($0,/android[.]hardware[.][A-Za-z0-9_.]+\/[A-Za-z0-9_\/-]+:/)) {
  s=substr($0,RSTART,RLENGTH-1); registered[s]=1
 }
}
mode=="camera" {
 if($0 ~ /^[ \t]*Number of camera devices: [0-9]+[ \t]*$/) { total=$NF+0; seen=1 }
 if($0 ~ /^[ \t]*Camera ID: [01][ \t]*$/) ids[$NF]=1
 if(match($0,/^== Camera device [01] /)) { split($0,a," "); ids[a[4]]=1 }
 if($0 ~ /^[ \t]*Device [01] maps to "[01]"[ \t]*$/) { s=$0; sub(/^.*"/,"",s); ids[$2]=1 }
}
mode=="bt" {
 if($0 ~ /^[ \t]*enabled: (true|false)[ \t]*$/) enabled=$NF
 if($0 ~ /^[ \t]*state: (ON|OFF|TURNING_ON|TURNING_OFF|BLE_ON|BLE_TURNING_ON|BLE_TURNING_OFF)[ \t]*$/) state=$NF
}
mode=="sensors" {
 if($0=="__SNAPSHOT_2__") { snap=2; recent=0; list=0; current=""; next }
 if($0 ~ /^[ \t]*Sensor List:/) { list=1; lists[snap]=1; recent=0; next }
 if($0 ~ /^Recent Sensor events:/) { list=0; recent=1; rings[snap]=1; current=""; next }
 if(list && $0 !~ /^[ \t]/ && $0 !~ /^0x[0-9a-fA-F]+[)]?[ \t]/ && NF) list=0
 if(recent && $0 ~ /: last [0-9]+ events$/) {
  # Ring header uses the sensor name. Match exact list name (kept in RAM only).
  s=$0; sub(/: last [0-9]+ events$/,"",s); sub(/^[ \t]+/,"",s)
  current=label[s]; if(current!="") observed[snap,current]=1
  next
 }
 # List format: handle) name | vendor | ver: ... | type: android.sensor... .
 if(list && $0 ~ /^[ \t]*0x[0-9a-fA-F]+[)]?[ \t]+.*[|]/) {
  k=sensor($0)
  if(k!="") {
   if(snap==1) inventory[k]=1; s=$0; sub(/^[ \t]*0x[0-9a-fA-F]+[)]?[ \t]+/,"",s)
   split(s,a,"[|]"); s=a[1]; sub(/[ \t]+$/,"",s); label[s]=k
  }
 }
 if(recent && current!="" && match($0,/\(ts=[0-9]+[.][0-9]+,/)) {
  ts=substr($0,RSTART,RLENGTH); token=current SUBSEP ts
  retained[snap,current]++
  if(snap==1) old[token]=1
  else if(!(token in old) && !(token in fresh)) { fresh[token]=1; events[current]++ }
 }
 if(recent && $0 !~ /^[ \t]/ && $0 !~ /: last [0-9]+ events$/ && NF) { recent=0; current="" }
}
mode=="input" {
 if($0 ~ /^N: Name=/) { s=tolower($0); touch=(s ~ /touchscreen|touchpanel|goodix.*touch|goodix.ts|maxtouch|atmel.*touch|himax|ilitek|focaltech|fts_ts|synaptics/); keydevice=(s ~ /gpio.keys|pmic.*(key|pon)|qpnp.*(key|pon)|power.key|volume|a9.*key/) }
 if($0 ~ /^H: Handlers=/ && $0 ~ /event[0-9]+/) { touches+=touch; buttons+=keydevice; devices++ }
}
mode=="battery" {
 if(/UPDATES STOPPED/) overridden=1
 s=$0; sub(/^[ \t]+/,"",s)
 if(s ~ /^(AC|USB|Wireless|Dock) powered: (true|false)$/) { split(s,a,": "); key=a[1]; sub(/ powered$/,"",key); powered[tolower(key)]=a[2] }
 if(s ~ /^(status|health|present|level|scale|voltage|temperature): /) {
  split(s,a,": "); if(a[1]=="present") { if(a[2] ~ /^(true|false)$/) values[a[1]]=a[2] }
  else if(a[2] ~ /^-?[0-9]+$/ && length(a[2])<=6) {
   v=a[2]+0; key=a[1]
   if((key=="level" && v>=0 && v<=100) || (key=="scale" && v==100) ||
      (key=="status" && v>=1 && v<=5) || (key=="health" && v>=1 && v<=7) ||
      (key=="voltage" && v>=0 && v<=20000) || (key=="temperature" && v>=-400 && v<=1500)) values[key]=v
  }
 }
}
mode=="audio" {
 # Restrict numeric device types to the available-device sections: other lists
 # repeat devices in profiles/routes and must not inflate the inventory.
 if($0 ~ /^[ \t]*Available output devices:/) { direction="out"; next }
 if($0 ~ /^[ \t]*Available input devices:/) { direction="in"; next }
 if($0 ~ /^[ \t]*(Hw Modules|HW Modules|Hardware modules|Outputs|Inputs|Audio patches|Audio Policy Mix|Policy Mix|Sound Trigger|Surround sound|Engine state|Output descriptors|Input descriptors):/) direction=""
 if($0 ~ /^[ \t]*-?[ \t]*(Device type:|type:)/) {
  if($0 ~ /AUDIO_DEVICE_OUT_/) outs++
  else if($0 ~ /AUDIO_DEVICE_IN_/) ins++
  else if($0 ~ /0x[0-9a-fA-F]+[ \t]+\(/) {
   if(direction=="out") outs++
   if(direction=="in") ins++
  }
 }
 if($0 ~ /^[ \t]*([0-9]+[.] )?HAL device dump/ || $0 ~ /^[ \t]*Audio hardware module:/ || $0 ~ /^[ \t]*- module [0-9]+:/) modules++
}
mode=="drm" {
 # Only explicit labeled metadata is evidence; UUIDs, session/client data ignored.
 s=$0; sub(/^[ \t]+/,"",s)
 if(tolower(s) ~ /^(vendor|vendorname|vendor name)[ :=]+(google|widevine)$/) widevine=1
 if(tolower(s) ~ /^widevine([ \t]|$)/) widevine=1
 if(s ~ /^(Widevine|widevine) (securityLevel|security level): L[123]$/) { widevine=1; sub(/^.* /,"",s); levels[s]=1 }
}
END {
 if(mode=="hal") {
  split("camera codec bluetooth gnss sensors fingerprint thermal health vibrator audio drm", keys," ")
  for(s in registered) {
   k=""
   if(s ~ /^android.hardware.camera.provider[.@]/) k="camera"
   if(s ~ /^android.hardware.media.(c2|omx)[.@]/) k="codec"
   if(s ~ /^android.hardware.bluetooth[.@]/) k="bluetooth"
   if(s ~ /^android.hardware.gnss[.@]/) k="gnss"
   if(s ~ /^android.hardware.sensors[.@]/) k="sensors"
   if(s ~ /^android.hardware.biometrics.fingerprint[.@]/) k="fingerprint"
   if(s ~ /^android.hardware.thermal[.@]/) k="thermal"
   if(s ~ /^android.hardware.health[.@]/) k="health"
   if(s ~ /^android.hardware.vibrator[.@]/) k="vibrator"
   if(s ~ /^android.hardware.audio[.@]/) k="audio"
   if(s ~ /^android.hardware.drm[.@]/ && s ~ /[.:]IDrmFactory\//) { k="drm"; if(s ~ /\/widevine$/) wv++; if(s ~ /\/clearkey$/) ck++ }
   if(k!="") count[k]++
  }
  for(i=1;i<=11;i++) { k=keys[i]; row(k "_hal",count[k]>0,"registered=" (count[k]+0) " hidl_query=" hidl " aidl_query=" aidl " scope=registration") }
  row("widevine_hal",wv>0,"registered=" (wv+0) " scope=registration")
  row("clearkey_hal",ck>0,"registered=" (ck+0) " scope=registration")
 }
 if(mode=="camera") row("camera_ids",rc==0 && seen && total>=2 && ids[0] && ids[1],"query=" rc " count=" (seen?total:"unknown") " id_0=" (ids[0]?"present":"unobserved") " id_1=" (ids[1]?"present":"unobserved") " scope=metadata")
 if(mode=="bt") row("bluetooth_adapter",rc==0 && (state!="" || enabled!=""),"query=" rc " enabled=" (enabled==""?"unknown":enabled) " state=" (state==""?"unknown":state) " scope=state_only")
 if(mode=="sensors") {
  split("accel gyro mag light proximity step_counter step_detector",keys," ")
  for(i=1;i<=7;i++) {
   k=keys[i]
   if(first==0 && lists[1] && !inventory[k] && (k=="gyro" || k=="step_counter" || k=="step_detector")) {
    # Stock has no gyro, but does contain an ADSP pedometer algorithm.
    # Missing current step interfaces do not prove stock step support absent.
    reason=(k=="gyro"?"not_fitted":"not_exposed_by_current_hal")
    print "sensor_" k, "NA reason=" reason (k=="gyro"?"":" stock_pedometer=present") " scope=inventory"
    print "sensor_events_" k, "NA reason=" reason " scope=passive_ring_difference"
    continue
   }
   row("sensor_" k,first==0 && lists[1] && inventory[k],"query=" first " listed=" (inventory[k]+0) " scope=inventory")
   # Ring difference counts only retained new timestamps, never an active stream.
   ok=(first==0 && second==0 && rings[1] && rings[2] && observed[1,k] && observed[2,k])
   row("sensor_events_" k,ok && events[k]>0,"available=" (ok?1:0) " new_retained=" (ok?events[k]+0:"unknown") " scope=passive_ring_difference")
  }
 }
 if(mode=="input") {
  row("input_touch",rc==0 && touches>0,"devices=" touches+0 " scope=name_and_event_handler")
  row("input_keys",rc==0 && buttons>0,"devices=" buttons+0 " scope=name_and_event_handler")
 }
 if(mode=="battery") {
  split("status health present level scale voltage temperature",required," ")
  ok=rc==0; for(i=1;i<=7;i++) if(!(required[i] in values)) ok=0
  if(ok) ok=values["present"]=="true" && ("level" in values) && values["scale"]==100 && values["level"]>=0 && values["level"]<=100 && values["voltage"]>0 && ("temperature" in values) && values["health"]>=1 && values["health"]<=7 && values["status"]>=1 && values["status"]<=5
  row("health_fields",ok && !overridden,"override=" (overridden+0) " scope=batteryservice_hal_derived")
  split("status health present level scale voltage temperature",keys," ")
  for(i=1;i<=7;i++) { k=keys[i]; print "battery_" k "=" ((k in values)?values[k]:"unknown") }
  split("ac usb wireless dock",keys," ")
  for(i=1;i<=4;i++) { k=keys[i]; print "charging_" k "=" ((k in powered)?powered[k]:"unknown") }
 }
 if(mode=="audio") row("audio_devices",rc==0 && outs>0 && ins>0,"query=" rc " outputs=" outs+0 " inputs=" ins+0 " modules=" modules+0 " scope=policy_inventory")
 if(mode=="drm") {
  n=0; for(s in levels) { n++; level=s }
  row("widevine_level",rc==0 && widevine && n==1,"vendor=" (widevine?"widevine":"unobserved") " level=" (widevine && n==1?level:"unknown") " scope=dump_metadata_only")
 }
}'
filter() { printf '%s\n' "$RAW" | awk -v mode="$1" -v rc="$RC" "$FILTER"; }
echo 'a9_dev10_readonly_v2'
echo 'build_context=operator_supplied_dev10_wifi_2ed38e12_slot_b'
echo 'build_verified=0'
query getprop ro.boot.slot_suffix
case "$RAW" in
    _b) echo 'slot_b PASS value=b';;
    _a) echo 'slot_b FAIL value=a';;
    *) echo 'slot_b FAIL value=unknown';;
esac
query lshal list --types=b --neat -i
HIDL=$RAW; HRC=$RC
query service list
printf '%s\n%s\n' "$HIDL" "$RAW" | awk -v mode=hal -v hidl="$HRC" -v aidl="$RC" "$FILTER"
unset HIDL
query dumpsys media.camera
filter camera
query dumpsys bluetooth_manager
filter bt
query dumpsys sensorservice
SENSORS=$RAW; SRC=$RC
sleep 2
query dumpsys sensorservice
printf '%s\n__SNAPSHOT_2__\n%s\n' "$SENSORS" "$RAW" | awk -v mode=sensors -v snap=1 -v first="$SRC" -v second="$RC" "$FILTER"
unset SENSORS
query cat /proc/bus/input/devices
filter input
query dumpsys battery
filter battery
query dumpsys media.audio_policy
filter audio
query dumpsys media.drm
filter drm
# Config inventory is deliberately labeled declared, never runtime discovery.
# No stagefright/media codec creation and no video device open.
RAW=
for file in /vendor/etc/media_codecs*.xml /odm/etc/media_codecs*.xml /system/etc/media_codecs*.xml /apex/com.android.media.swcodec/etc/media_codecs*.xml; do
    [ -f "$file" ] && [ -r "$file" ] || continue
    query cat "$file"
    [ "$RC" = 0 ] || continue
    # Flatten tags, discard comments including commented-out component entries.
    printf '%s\n' "$RAW"
done | awk '
{ text=text $0 "\n" }
END {
 comment=0; clean=""
 while(length(text)) {
  if(comment) { n=index(text,"-->"); if(!n) break; text=substr(text,n+3); comment=0 }
  else { n=index(text,"<!--"); if(!n) { clean=clean text; break }; clean=clean substr(text,1,n-1); text=substr(text,n+4); comment=1 }
 }
 n=split(clean,tags,">")
 for(i=1;i<=n;i++) {
  s=tags[i]; if(s !~ /<MediaCodec[ \t\n]/) continue
  if(match(s,/name="[A-Za-z0-9_.-]+"/)) {
   name=substr(s,RSTART+6,RLENGTH-7); all[name]=1
   if(name ~ /^c2.v4l2.(avc|hevc).encoder$/) enc[name]=1
   if(name ~ /^c2.v4l2.(avc|hevc).decoder$/) dec[name]=1
  }
 }
 for(k in all) a++; for(k in enc) e++; for(k in dec) d++
 print "media_codecs", (a>0?"PASS":"FAIL"), "declared=" a+0, "scope=config_only runtime=unobserved"
 print "hvenc", (e==2?"PASS":"FAIL"), "declared=" e+0, "scope=config_only runtime=unobserved"
 print "hw_decoders", (d==2?"PASS":"FAIL"), "declared=" d+0, "scope=config_only runtime=unobserved"
}'
for package in com.google.android.gms com.android.vending; do
    query cmd package path --user 0 "$package"
    case "$package" in com.google.android.gms) label=play_services;; *) label=play_store;; esac
    printf '%s\n' "$RAW" | awk -v key="$label" -v rc="$RC" '
      /^package:\// { n++ } END { print key, (rc==0 && n>0?"PASS":"FAIL"), "apk_paths=" n+0, "scope=installed_user_0" }'
done
echo 'nfc NA reason=not_fitted'
echo 'codec_runtime FAIL reason=not_exposed_by_safe_shell_inventory'
echo 'functional_acceptance PENDING scope=attended_steps_in_plan'
echo 'collector_complete=1'
# Row FAIL does not terminate collection. Exit 0 means a complete report only.
exit 0
