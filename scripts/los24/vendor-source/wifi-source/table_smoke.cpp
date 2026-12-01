// SPDX-License-Identifier: Apache-2.0
#include <stdio.h>
#include <hardware_legacy/wifi_hal.h>
int main() {
    wifi_hal_fn functions = {};
    wifi_error status = init_wifi_vendor_hal_func_table(&functions);
    bool ready = status == WIFI_SUCCESS && functions.wifi_initialize &&
        functions.wifi_cleanup && functions.wifi_event_loop &&
        functions.wifi_get_ifaces && functions.wifi_get_iface_name &&
        functions.wifi_get_valid_channels;
    printf("WIFI_TABLE status=%d callbacks_ready=%d bytes=%zu\n",
           status, ready, sizeof(functions));
    return ready ? 0 : 1;
}
