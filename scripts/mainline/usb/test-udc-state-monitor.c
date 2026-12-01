// SPDX-License-Identifier: Apache-2.0
#define UDC_STATE_TEST
#include "udc-state-monitor.c"
#include <assert.h>

struct sink { char text[512]; int fail; };
static int collect(const char *message, void *context) {
    struct sink *sink = context;
    if (sink->fail) { --sink->fail; return -1; }
    strcat(sink->text, message);
    strcat(sink->text, " ");
    return 0;
}
static void check(struct observer *o, struct sink *sink, enum state state,
                  bool event, uint64_t generation, const char *expected) {
    sink->text[0] = 0;
    assert(observe(o, state, event, generation, collect, sink) == 0);
    assert(strcmp(sink->text, expected) == 0);
}

int main(void) {
    struct observer observer = {0};
    struct sink sink = {0};
    check(&observer, &sink, CONFIGURED, false, 1, "CONNECTED CONFIGURED_REFRESH ");
    check(&observer, &sink, CONFIGURED, false, 1, ""); // Old 2s polling misses reset.
    check(&observer, &sink, CONFIGURED, true, 1, "CONNECTED CONFIGURED ");
    puts("PASS 1: same-composition reset notification publishes a fresh configuration boundary");
    check(&observer, &sink, CONFIGURED, false, 1, "");
    check(&observer, &sink, CONFIGURED, false, 2, "CONFIGURED_REFRESH ");
    check(&observer, &sink, CONFIGURED, false, 2, "");
    puts("PASS 2: timeouts do not synthesize reset events; generation refresh remains deduplicated");
    check(&observer, &sink, DISCONNECTED, true, 2, "DISCONNECTED ");
    check(&observer, &sink, CONNECTED, true, 2, "CONNECTED ");
    check(&observer, &sink, CONFIGURED, true, 2, "CONFIGURED ");
    check(&observer, &sink, UNKNOWN, true, 2, "");
    puts("PASS 3: real disconnect/configure and failed-read preservation");
    check(&observer, &sink, SUSPENDED, true, 2, "SUSPENDED ");
    check(&observer, &sink, SUSPENDED, false, 2, "");
    check(&observer, &sink, CONFIGURED, true, 2, "CONNECTED CONFIGURED ");
    puts("PASS 4: preserved suspend/wake ABI; coalesced resume/reset gets a configured boundary");
    sink.fail = 1;
    assert(observe(&observer, CONFIGURED, true, 2, collect, &sink) == -1);
    assert(observer.pending_reset);
    check(&observer, &sink, CONFIGURED, false, 2, "CONNECTED CONFIGURED ");
    puts("PASS 5: an unavailable bridge retries the pending event without another hardware notification");
    return 0;
}
