#!/usr/bin/env python3
"""Focused offline logger durability and post-format boot refusal checks."""
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO/'scripts/los24'))
import persistent_install as installer


class Evidence(unittest.TestCase):
    def test_post_format_missing_deadline_never_leaves_recovery(self):
        owner = object.__new__(installer.Owner)
        owner.images = {}
        owner.bootloader = mock.Mock()
        owner.run = mock.Mock()
        with mock.patch.object(installer, 'require_a_deadline', side_effect=ValueError('deadline absent')):
            with self.assertRaisesRegex(ValueError, 'deadline absent'):
                owner.boot('a')
        owner.bootloader.assert_not_called()
        owner.run.assert_not_called()

    def test_arm_logger_persists_early_ring_and_each_phase(self):
        cc = os.environ.get('A9_TEST_MUSL_CC')
        qemu = os.environ.get('A9_TEST_QEMU')
        self.assertTrue(cc and qemu, 'set A9_TEST_MUSL_CC and A9_TEST_QEMU to existing host tools')
        with tempfile.TemporaryDirectory(prefix='a9-r42-logger-') as temp:
            root = Path(temp)
            source = root/'logger-check.c'
            source.write_text('''#define _GNU_SOURCE
#define LOGDIR "los24"
#define A9_LOS24_LOG
#define fsync evidence_fsync
#define main logger_main
#include "'''+str(REPO/'scripts/mainline/boot-deadline/logger.c')+'''"
#undef main
#undef fsync
#include <assert.h>
#include <sys/syscall.h>
static unsigned synced;
int evidence_fsync(int fd) { ++synced; return syscall(SYS_fsync,fd); }
int main(int argc, char **argv) {
    assert(argc==2 && !strcmp(LOGDIR,"los24"));
    int fd=open(argv[1],O_RDWR|O_CREAT|O_TRUNC,0600);
    assert(fd>=0);
    early_append("before-init\\n",12);
    assert(!early_save(fd) && synced==1);
    const char *phases[]={"A9_RAMDISK_INIT start", "A9_LOS24 early-init R42",
        "a9ml: fs", "a9ml-wrapped: real metadata mounted", "A9_BOOT_DEADLINE EXPIRED"};
    for(unsigned i=0;i<sizeof(phases)/sizeof(phases[0]);i++) {
        unsigned before=synced;
        assert(!save_record(fd,phases[i],strlen(phases[i]),true));
        assert(synced==before+1);
    }
    unsigned before=synced;
    assert(!save_record(fd,"ordinary",8,true) && synced==before);
    assert(!save_record(fd,"Received sys.powerctl='reboot,bootloader'",39,false));
    assert(synced==before+1);
    assert(!lseek(fd,0,SEEK_SET));
    char buf[1024]={0};assert(read(fd,buf,sizeof(buf)-1)>12);
    assert(!memcmp(buf,"before-init\\n",12));
    assert(strstr(buf,"A9_BOOT_DEADLINE EXPIRED"));
    close(fd);puts("PASS ARM64 early-ring/phase/reboot fsync");return 0;
}
''')
            binary = root/'logger-check'
            sp.run([cc, '-static', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    str(source), '-o', str(binary)], check=True, capture_output=True)
            result = sp.run([qemu, str(binary), str(root/'log')], check=True, capture_output=True, text=True)
            self.assertIn('PASS ARM64', result.stdout)


if __name__ == '__main__':
    unittest.main()
