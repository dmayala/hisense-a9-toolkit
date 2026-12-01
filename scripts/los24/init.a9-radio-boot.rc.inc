# LOS24 persistent profile: verified radio data preparation on either slot.
# Keep after the firmware bridge above; no WLAN session/ready gate is needed.
# Data is mounted in late-fs; platform post-fs-data creates /data/vendor first.
on post-fs-data && property:vendor.a9.data.ready=1 && property:ro.vendor.a9ml.cellular=1
    setprop vendor.a9ml.cellular.stock.ready 0
    setprop vendor.a9ml.cellular.stock.state requested
    setprop vendor.a9ml.cellular.stock.phase modules
    setprop vendor.a9ml.cellular.stock.count 0
    setprop vendor.a9ml.cellular 1
    exec_start a9ml-cellular-prepare
    exec_start a9ml-stock-radio-prepare

