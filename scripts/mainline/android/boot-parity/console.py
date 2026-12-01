"""Android console default for full and incremental kernel builds."""


def kernel_config(data):
    # This scalar changes printk/sysrq initializers, not module ABI or records
    # retained in the kernel ring buffer. Reject an unrecognized baseline.
    old = b'CONFIG_CONSOLE_LOGLEVEL_DEFAULT=7\n'
    new = b'CONFIG_CONSOLE_LOGLEVEL_DEFAULT=1\n'
    if data.count(old) + data.count(new) != 1:
        raise ValueError('expected one console default (7 or 1)')
    return data.replace(old, new)


def generated_header(data):
    old = b'#define CONFIG_CONSOLE_LOGLEVEL_DEFAULT 7\n'
    new = b'#define CONFIG_CONSOLE_LOGLEVEL_DEFAULT 1\n'
    if data.count(old) + data.count(new) != 1:
        raise ValueError('expected one generated console default (7 or 1)')
    return data.replace(old, new)
