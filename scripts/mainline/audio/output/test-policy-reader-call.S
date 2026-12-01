.text
.global call_sret
call_sret:
    mov x9, x0
    mov x8, x1
    mov x0, x2
    br x9
.global call_buffer
call_buffer:
    mov x9, x0
    mov x8, x1
    mov x0, xzr
    mov x1, x2
    mov w2, w3
    mov w3, w4
    mov x4, x5
    br x9
