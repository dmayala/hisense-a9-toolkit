#!/usr/bin/env python3
"""Host replay of complete fscrypt bio helpers against retained dm-default-key.

Use --expect-broken only to reproduce INTEG35's actual source regression.
No key material, device access or simulated hardware qualification.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess as sp

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--kernel-source', type=Path, required=True)
    ap.add_argument('--dm-source', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--expect-broken', action='store_true')
    a = ap.parse_args(); a.out.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('fbe_replay', HERE/'test-fbe-state.py')
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    inline = (a.kernel_source/'fs/crypto/inline_crypt.c').read_text()
    public = (a.kernel_source/'include/linux/fscrypt.h').read_text()
    dm = a.dm_source.read_text()
    prelude = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/stat.h>
typedef uint64_t u64;
typedef uint64_t sector_t;
typedef int64_t loff_t;
typedef unsigned gfp_t;
#define BLK_CRYPTO_DUN_ARRAY_SIZE 4
#define SECTOR_SHIFT 9
#define GFP_NOIO 0
#define DM_MAPIO_REMAPPED 1
#define DM_MAPIO_KILL 2
#define DM_MAPIO_SUBMITTED 3
static int warnings;
#define WARN_ON_ONCE(x) ((x) ? (++warnings, true) : false)
struct blk_crypto_key { int unused; };
struct blk_crypto_bio_key {struct blk_crypto_key *blk_key;};
struct fscrypt_inode_info {struct blk_crypto_bio_key ci_enc_key;};
struct inode {unsigned i_mode;bool encrypted,inline_crypto;struct fscrypt_inode_info ci;};
#define IS_ENCRYPTED(i) ((i)->encrypted)
struct blk_crypto_profile {int unused;};
struct blk_crypto_key key;
struct bio_crypt_ctx {struct blk_crypto_key *bc_key;};
struct bio {struct bio_crypt_ctx *bi_crypt_context;bool skip,has_data;struct {u64 bi_sector;unsigned bi_size;} bi_iter;};
struct dm_dev {void *bdev;};
struct default_key_c {struct dm_dev *dev;u64 start,iv_offset,max_dun;unsigned sector_size,sector_bits;struct blk_crypto_key key;};
struct dm_target {struct default_key_c *private;};
static bool bio_should_skip_dm_default_key(const struct bio *b){return b->skip;}
static void bio_set_skip_dm_default_key(struct bio *b){b->skip=true;}
static bool fscrypt_inode_uses_inline_crypto(const struct inode *i){return i->inline_crypto;}
static const struct fscrypt_inode_info *fscrypt_get_inode_info_raw(const struct inode *i){return &i->ci;}
static void fscrypt_generate_dun(const struct fscrypt_inode_info *ci,loff_t p,u64 *d){(void)ci;d[0]=p;}
static void bio_crypt_set_ctx(struct bio *b,const struct blk_crypto_key *k,const u64 *d,gfp_t g){
 static struct bio_crypt_ctx bc;bc.bc_key=(struct blk_crypto_key *)k;b->bi_crypt_context=&bc;(void)d;(void)g;
}
static bool bio_crypt_dun_is_contiguous(const struct bio_crypt_ctx *b,unsigned s,const u64 *d){(void)b;(void)s;(void)d;return true;}
static void bio_set_dev(struct bio *b,void *d){(void)b;(void)d;}
static unsigned bio_sectors(const struct bio *b){return b->bi_iter.bi_size>>9;}
static u64 dm_target_offset(const struct dm_target *t,u64 s){(void)t;return s;}
static bool bio_has_data(const struct bio *b){return b->has_data;}
static bool bio_has_crypt_ctx(const struct bio *b){return b->bi_crypt_context!=NULL;}
static bool __blk_crypto_submit_bio(struct bio *b){(void)b;return true;}
'''
    functions = helper.function(public, 'static inline bool\nfscrypt_inode_should_skip_dm_default_key(')
    functions += helper.function(inline, 'void fscrypt_set_bio_crypt_ctx(')
    functions += helper.function(inline, 'bool fscrypt_mergeable_bio(')
    functions += helper.function(dm, 'static int default_key_map(')
    cases = r'''
int main(void) {
 struct dm_dev dev={0};struct default_key_c d={.dev=&dev,.sector_size=512,.sector_bits=9,.max_dun=100000};struct dm_target ti={&d};
 struct inode in={.i_mode=S_IFREG,.encrypted=true,.inline_crypto=true,.ci.ci_enc_key.blk_key=&key};
 struct bio bio={.has_data=true,.bi_iter.bi_size=4096};
 fscrypt_set_bio_crypt_ctx(&bio,&in,0,0);
 int mapped=default_key_map(&ti,&bio);
 printf("inline_file_bypass %d\ninline_file_remapped %d\ninline_file_rejected %d\n",bio.skip,mapped==DM_MAPIO_REMAPPED,mapped==DM_MAPIO_KILL);
 in.inline_crypto=false;bio=(struct bio){.has_data=true,.bi_iter.bi_size=4096};
 fscrypt_set_bio_crypt_ctx(&bio,&in,0,0);
 printf("reject_mixed_merge %d\n",!fscrypt_mergeable_bio(&bio,&(struct inode){.i_mode=S_IFREG},0));
 mapped=default_key_map(&ti,&bio);
 printf("software_file_bypass %d\nsoftware_file_no_metadata_key %d\n",bio.skip,bio.bi_crypt_context==NULL);
 in.encrypted=false;
 bio=(struct bio){.has_data=true,.bi_iter.bi_size=4096};
 fscrypt_set_bio_crypt_ctx(&bio,&in,0,0);
 printf("reject_reverse_mixed_merge %d\n",!fscrypt_mergeable_bio(&bio,&(struct inode){.i_mode=S_IFREG,.encrypted=true},0));
 mapped=default_key_map(&ti,&bio);
 printf("metadata_gets_default_key %d\n",!bio.skip && bio.bi_crypt_context && mapped==DM_MAPIO_REMAPPED);
 return 0;
}
'''
    c = a.out/'bio-replay.c'; c.write_text(prelude+functions+cases)
    sp.run([os.environ.get('HOSTCC','gcc'),'-std=gnu11','-O2','-Wall','-Wextra',
            '-Wno-unused-function','-Werror',c,'-o',a.out/'bio-replay'], check=True)
    result = sp.check_output([a.out/'bio-replay'], text=True)
    values = {k:int(v) for k,v in (line.split() for line in result.splitlines())}
    expected = dict(inline_file_bypass=1, inline_file_remapped=1, inline_file_rejected=0,
                    software_file_bypass=1, software_file_no_metadata_key=1,
                    reject_mixed_merge=1, metadata_gets_default_key=1,
                    reject_reverse_mixed_merge=1)
    if a.expect_broken:
        assert values['inline_file_rejected']==1 and values['inline_file_bypass']==0, values
        assert values['software_file_no_metadata_key']==0 and values['reject_mixed_merge']==0, values
    else:
        assert values==expected, values
    hashes = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (
        a.kernel_source/'fs/crypto/inline_crypt.c', a.kernel_source/'include/linux/fscrypt.h', a.dm_source)}
    (a.out/'result.json').write_text(json.dumps(dict(host_only=True,expect_broken=a.expect_broken,
        complete_functions=True,measurements=values,source_sha256=hashes),indent=2)+'\n')
    print(result, end='')
    print('PASS '+('INTEG35 rejection reproduced' if a.expect_broken else 'Android dm-default-key bio compatibility'))


if __name__=='__main__':main()
