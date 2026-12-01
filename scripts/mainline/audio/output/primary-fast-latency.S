/* Exact donor function replacement; see build-period.py for its byte pin.
 * x1 = AudioPortConfig. Preserve input, non-FAST and MMAP latency choices.
 * FAST playback uses a 10 ms / 480 frame burst at the board's 48 kHz rate.
 */
.text
.global a9_primary_latency
a9_primary_latency:
    ldrb w8, [x1, #0x88]
    tbz w8, #0, bad_optional
    ldr w8, [x1, #0x84]
    ldr w9, [x1, #0x80]
    cmp w8, #1
    b.eq output
    cbnz w8, standard
    tbnz w9, #4, low
    b standard
output:
    tbnz w9, #12, low
    tbz w9, #2, standard
low:
    mov w0, #10
    ret
standard:
    mov w0, #85
    ret
bad_optional:
    b a9_throw_bad_optional
