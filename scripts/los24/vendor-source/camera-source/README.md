# Camera transport Binder domain

The legacy provider starts its private libbinder ProcessState on /dev/vndbinder.
Rebuilt camera common helpers now import buffers through modern libui, whose
Gralloc5 client obtains the default AIDL graphics allocator from servicemanager
on /dev/binder. A provider using /dev/vndbinder cannot discover that allocator
there. HIDL camera provider/device RPC uses /dev/hwbinder independently.

service.cpp is the pinned platform legacy provider entry point with its
initWithDriver argument changed to /dev/binder. source-pins.json records the
original public commit/blob and patched source hash. All platform service
compile settings, libraries, registration behavior and thread count come from
camera_service_defaults. The own module is uninstalled; the coordinator native
producer builds explicit payload/meta targets and copies only this executable.
The original camera engine, HAL, IPA, sensor tuning, firmware and graphics
implementations are not replaced. This adapter uses existing camera/allocator
Binder SELinux permissions; it does not relax policy or configure a new service.

camera_native.py shares the Wi-Fi producer's pinned offline container, free LOS
lock, local CID and source restoration. Its plan identifies only rc1m-camera
sources and a single transport output. camera_inputs.py accepts the successful
restored producer receipt; AOSP NOTICE is merged with the existing vendor notice.
The native/ABI reports do not substitute for a real preview and JPEG capture.
