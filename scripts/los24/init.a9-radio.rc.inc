# LOS24 persistent radio clients on either slot.
# No modem start, block-device access, QMI write or WLAN owner handoff here.
# Explicit disable/re-enable remains available. Failed preparation has no
# implicit retry; ready can only be published by the checked copy helper.
on property:vendor.a9ml.cellular=1 && property:vendor.a9.data.ready=1 && property:vendor.a9ml.cellular.stock.state=stopped
    setprop vendor.a9ml.cellular.stock.state requested
    setprop vendor.a9ml.cellular.stock.phase modules
    exec_start a9ml-cellular-prepare
    start a9ml-stock-radio-prepare

on property:vendor.a9ml.cellular.stock.ready=1 && property:vendor.a9ml.cellular=1 && property:vendor.a9.data.ready=1
    setprop vendor.a9ml.cellular.stock.state starting
    start vendor.qcrild
    start vendor.imsqmidaemon
    start vendor.ims_rtp_daemon
    start vendor.imsrcsservice

# The stock vendor declares both DSDS endpoints even with no SIM inserted.
on property:vendor.a9ml.cellular.stock.ready=1 && property:vendor.a9ml.cellular=1 && property:vendor.a9.data.ready=1 && property:ro.vendor.a6l.ril.slots=2
    start vendor.qcrild2

# Preserve the stock QMI-ready dependency between the IMS clients.
on property:vendor.ims.QMI_DAEMON_STATUS=1 && property:vendor.a9ml.cellular.stock.ready=1 && property:vendor.a9ml.cellular=1 && property:vendor.a9.data.ready=1
    start vendor.imsdatadaemon

on property:vendor.ims.DATA_DAEMON_STATUS=1 && property:vendor.a9ml.cellular.stock.ready=1 && property:vendor.a9ml.cellular=1 && property:vendor.a9.data.ready=1
    restart vendor.ims_rtp_daemon

on property:vendor.a9ml.cellular=0
    setprop vendor.a9ml.cellular.stock.ready 0
    stop vendor.imsdatadaemon
    stop vendor.ims_rtp_daemon
    stop vendor.imsrcsservice
    stop vendor.imsqmidaemon
    stop vendor.qcrild3
    stop vendor.qcrild2
    stop vendor.qcrild
    stop vendor.netmgrd
    setprop vendor.a9ml.cellular.stock.state stopped

on property:vendor.a9.data.ready=0
    setprop vendor.a9ml.cellular.stock.ready 0
    stop vendor.imsdatadaemon
    stop vendor.ims_rtp_daemon
    stop vendor.imsrcsservice
    stop vendor.imsqmidaemon
    stop vendor.qcrild3
    stop vendor.qcrild2
    stop vendor.qcrild
    stop vendor.netmgrd
    setprop vendor.a9ml.cellular.stock.state stopped

# netmgrd remains disabled: the inherited downstream data-plane ABI is absent.
# The existing MPSS owner alone manages modem lifetime and RAM-copy rmtfs.
on shutdown
    stop vendor.imsdatadaemon
    stop vendor.ims_rtp_daemon
    stop vendor.imsrcsservice
    stop vendor.imsqmidaemon
    stop vendor.qcrild3
    stop vendor.qcrild2
    stop vendor.qcrild
    stop vendor.netmgrd
