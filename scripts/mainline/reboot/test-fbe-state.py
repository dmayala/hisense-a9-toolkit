#!/usr/bin/env python3
"""Focused host-only FBE evidence replay; cached Android shell, no transport.

--kernel-source is the private source from a completed build14-kernel.py build.
"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def function(text, signature):
    start = text.index(signature); end = text.index('{', start) + 1; depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}'); end += 1
    return text[start:end]+'\n'


def kernel_replay(source, out):
    # Run the complete changed functions with failing/successful kernel services.
    # No crypto implementation is simulated as hardware qualification.
    header = (source/'fs/crypto/a9-evidence.h').read_text()
    header = '\n'.join(l for l in header.splitlines() if not l.startswith('#include'))
    prelude = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <sys/types.h>
#include <sys/sysmacros.h>
typedef unsigned char u8;
#define __user
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define MAJOR major
#define MINOR minor
#define PAGE_SIZE 4096
#define scnprintf snprintf
#define module_param_cb(a,b,c,d)
struct kernel_param {void *arg;};
struct kernel_param_ops {int (*set)(const char *, const struct kernel_param *); int (*get)(char *, const struct kernel_param *);};
struct block_device {dev_t bd_dev;};
struct file_system_type {const char *name;};
struct super_block {struct block_device *s_bdev; struct file_system_type *s_type;};
struct inode {struct super_block *i_sb;};
struct file {struct inode *inode;};
#define file_inode(f) ((f)->inode)
#define FSCRYPT_ADD_KEY_FLAG_HW_WRAPPED 1
#define FSCRYPT_KEY_SPEC_TYPE_DESCRIPTOR 1
#define FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER 2
#define FSCRYPT_KEY_IDENTIFIER_SIZE 16
#define CAP_SYS_ADMIN 1
struct fscrypt_key_specifier {int type; union {unsigned char identifier[16];} u;};
struct fscrypt_add_key_arg {struct fscrypt_key_specifier key_spec; unsigned raw_size,flags,key_id,__reserved[7]; unsigned char raw[128];};
struct fscrypt_master_key_secret {bool is_hw_wrapped; unsigned size; unsigned char bytes[128];};
static int add_rc,copy_rc,init_rc,start_rc,devices=1,native=1;
static int copy_from_user(void *d,const void *s,size_t n){memcpy(d,s,n);return 0;}
static int copy_to_user(void *d,const void *s,size_t n){memcpy(d,s,n);return copy_rc;}
static bool valid_key_spec(const struct fscrypt_key_specifier *k){return k->type==2;}
static void *memchr_inv(void *p,int x,size_t n){unsigned char *b=p;for(size_t i=0;i<n;i++)if(b[i]!=x)return b+i;return NULL;}
static bool capable(int x){(void)x;return true;}
static int get_keyring_key(unsigned a,int b,unsigned c,struct fscrypt_master_key_secret *s){(void)a;(void)b;(void)c;(void)s;return -1;}
static bool fscrypt_valid_key_size(unsigned n,unsigned f){(void)f;return n<=128;}
#define pr_info_once(...) ((void)0)
static int add_master_key(struct super_block *s,struct fscrypt_master_key_secret *k,struct fscrypt_key_specifier *p,bool a){(void)s;(void)k;(void)p;(void)a;return add_rc;}
static void wipe_master_key_secret(struct fscrypt_master_key_secret *s){memset(s,0,sizeof(*s));}
enum blk_crypto_mode_num {BLK_ENCRYPTION_MODE_AES_256_XTS=1,OTHER_MODE=2};
enum blk_crypto_key_type {BLK_CRYPTO_KEY_TYPE_HW_WRAPPED=1,BLK_CRYPTO_KEY_TYPE_RAW=2};
struct blk_crypto_config {int mode;};
struct blk_crypto_key {struct blk_crypto_config crypto_cfg;};
struct fscrypt_prepared_key {struct blk_crypto_key *blk_key;};
struct fscrypt_mode {enum blk_crypto_mode_num blk_crypto_mode;};
struct fscrypt_inode_info {struct inode *ci_inode;struct fscrypt_mode *ci_mode;unsigned ci_data_unit_bits;};
#define FSCRYPT_MAX_DEVICES 8
#define kmalloc_obj(t) malloc(sizeof(t))
#define kfree_sensitive free
static unsigned fscrypt_get_dun_bytes(const struct fscrypt_inode_info *c){(void)c;return 4;}
static int blk_crypto_init_key(struct blk_crypto_key *k,const unsigned char *b,size_t n,int t,int m,unsigned d,unsigned u){(void)k;(void)b;(void)n;(void)t;(void)m;(void)d;(void)u;return init_rc;}
static unsigned fscrypt_get_devices(struct super_block *s,struct block_device **d){for(int i=0;i<devices;i++)d[i]=s->s_bdev;return devices;}
static int blk_crypto_start_using_key(struct block_device *d,struct blk_crypto_key *k){(void)d;(void)k;return start_rc;}
static bool blk_crypto_config_supported_natively(struct block_device *d,const struct blk_crypto_config *c){(void)d;(void)c;return native;}
#define fscrypt_err(...) ((void)0)
'''
    functions = function((source/'fs/crypto/keyring.c').read_text(), 'int fscrypt_ioctl_add_key(')
    functions += function((source/'fs/crypto/inline_crypt.c').read_text(), 'int fscrypt_prepare_inline_crypt_key(')
    main = r'''
int main(void) {
 struct block_device b={makedev(253,9)};struct file_system_type t={"f2fs"};
 struct super_block s={&b,&t};struct inode i={&s};struct file f={&i};
 struct fscrypt_add_key_arg a={.key_spec.type=2,.raw_size=68,.__reserved[6]=1};
 add_rc=-EIO;assert(fscrypt_ioctl_add_key(&f,&a)==-EIO);assert(!a9_fbe_wrapped_68);
 add_rc=0;copy_rc=1;assert(fscrypt_ioctl_add_key(&f,&a)==-EFAULT);assert(!a9_fbe_wrapped_68);
 copy_rc=0;assert(!fscrypt_ioctl_add_key(&f,&a));assert(a9_fbe_wrapped_68==b.bd_dev);
 a9_fbe_wrapped_68=0;a.__reserved[6]=0;assert(!fscrypt_ioctl_add_key(&f,&a));assert(!a9_fbe_wrapped_68);
 struct fscrypt_mode m={BLK_ENCRYPTION_MODE_AES_256_XTS};struct fscrypt_inode_info ci={&i,&m,12};
 struct fscrypt_prepared_key p={0};unsigned char key[68]={0};
 start_rc=-EIO;assert(fscrypt_prepare_inline_crypt_key(&p,key,68,true,&ci)==-EIO);assert(!a9_fbe_native_xts);
 start_rc=0;native=0;assert(!fscrypt_prepare_inline_crypt_key(&p,key,68,true,&ci));free(p.blk_key);assert(!a9_fbe_native_xts);
 native=1;assert(!fscrypt_prepare_inline_crypt_key(&p,key,68,false,&ci));free(p.blk_key);assert(!a9_fbe_native_xts);
 assert(!fscrypt_prepare_inline_crypt_key(&p,key,68,true,&ci));free(p.blk_key);assert(a9_fbe_native_xts==b.bd_dev);
 char text[64];struct kernel_param kp={&a9_fbe_native_xts};
 assert(a9_fbe_device_ops.set("0:0",&kp)==-EPERM);a9_fbe_device_ops.get(text,&kp);assert(!strcmp(text,"253:9\n"));
 puts("PASS complete kernel functions: add/copy/start failures, raw/fallback rejection, success and immutable getter");
}
'''
    c = out/'kernel-replay.c'; c.write_text(prelude+header+'\nA9_FBE_DEVICE(a9_fbe_wrapped_68);\nA9_FBE_DEVICE(a9_fbe_native_xts);\n'+functions+main)
    sp.run([os.environ.get('HOSTCC','gcc'),'-std=gnu11','-O2','-Wall','-Wextra','-Wno-unused-parameter','-Werror',str(c),'-o',str(out/'kernel-replay')],check=True)
    sp.run([out/'kernel-replay'],check=True)


def shell_and_row(out):
    onb = load('fbe_state_onb', HERE.parent/'acceptance/onb.py')
    sh = Path('/home/user/A9-build/mainline/sol-wifi/target-audit/bin/sh')
    outcomes=[]
    for mode in ('success-no-logs','missing','wrong-device','no-native','no-mount'):
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            root=Path(tmp); params=root/'parameters';params.mkdir()
            mountinfo=root/'mountinfo';mountinfo.write_text('1 0 253:9 / /data rw - f2fs /dev/block/dm-9 rw\n' if mode!='no-mount' else '')
            if mode!='missing':
                (params/'a9_fbe_wrapped_68').write_text('253:8\n' if mode=='wrong-device' else '253:9\n')
                (params/'a9_fbe_native_xts').write_text('0:0\n' if mode=='no-native' else '253:9\n')
            source=onb.FBE_STATE.replace('/sys/module/fscrypto/parameters',str(params)).replace('/proc/self/mountinfo',str(mountinfo))
            result=sp.run([sh,'-c','set -e\n'+source],text=True,capture_output=True,timeout=10,check=True)
            values=onb.numbers(result.stdout)
            assert set(values)=={'crypto_state_read','wrapped_key_68','native_wrapped_xts'}
            assert '253:' not in result.stdout and '253:' not in result.stderr
            sweep=onb.Sweep();sweep.out=root;sweep.results={'01_boot':{'status':'PASS','evidence':{}}}
            evidence=dict(values,data_f2fs=1,data_mounts=1,data_tmpfs=0,real_data_required=1,data_ready=1,data_rc=0,thermal_0_mc=32000,thermal_zones=1)
            sweep.native=lambda *_: (0,''.join(f'{k} {v}\n' for k,v in evidence.items()))
            sweep.shell=lambda *_: (0,'encrypted\nfile\n')
            with contextlib.redirect_stdout(io.StringIO()):sweep._basic_storage()
            status=sweep.results['29_wrapped_fbe']['status']
            assert (status=='PASS')==(mode=='success-no-logs'),(mode,status)
            outcomes.append({'case':mode,'status':status})
    return outcomes


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--kernel-source',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    kernel_replay(a.kernel_source,a.out)
    cases=shell_and_row(a.out)
    hook=load('fbe_state_hook',HERE/'fbe-onb.py')
    line='A9_FBE_RUNTIME read=1 wrapped_key_68=1 native_wrapped_xts=1'
    assert hook.records(line+'\n'+line+' secret=PRIVATE\nPRIVATE\n')==[line]
    (a.out/'result.json').write_text(json.dumps({'phone_access':False,'actual_android_shell':True,'complete_kernel_functions_replayed':True,'cases':cases,'runtime_whitelist':True},indent=2)+'\n')
    print('PASS FBE state: five Android-shell/row cases, complete native functions and private-output filtering')


if __name__=='__main__':main()
