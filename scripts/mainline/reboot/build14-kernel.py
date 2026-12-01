#!/usr/bin/env python3
"""Host-only INTEG14 kernel: native incremental link, no shared-cache writes.

Replay the established FP6 core additions over retained FIX11 native objects,
using INTEG13's exact configuration and export table. Recompile the deadline
worker for EINKDIAG. All unchanged objects are immutable symlink inputs.
"""
from pathlib import Path
import argparse,gzip,hashlib,importlib.util,json,os,shutil,subprocess as sp
HERE=Path(__file__).resolve().parent
MAIN=HERE.parent
ROOT=Path('/home/user/A9-build/mainline')
CONSOLE=MAIN/'android/boot-parity/console.py'

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def config_settings(data):
 """Keep all settings, including disabled options; ignore only prose comments/blanks."""
 return [line for line in data.splitlines() if line.strip() and
         (not line.lstrip().startswith(b'#') or line.lstrip().startswith(b'# CONFIG_'))]


def reuse_completed(a, k):
 """Revalidate an already linked image without needing the pruned object cache."""
 source=a.reuse_completed.resolve();out=k.OUT
 assert not out.exists(), 'preserve earlier outputs'
 record=json.loads((source/'integ14-kernel.json').read_text())
 assert record['native_link'] and record['host_only'] and not record['phone_access']
 origin=record['source_commit']
 # All pre-existing native code inputs must still match the original baseline.
 # The new nonpixel patch is checked against the compiled sources below.
 native_inputs=['scripts/mainline/fingerprint/build-fp4-kernel.py',
  'scripts/mainline/android/boot-parity/console.py',
  'scripts/mainline/kernel/a9-android.config',
  'scripts/mainline/kernel/patches/0066-fscrypt-durable-evidence.patch',
  'scripts/mainline/kernel/patches/0067-fscrypt-preserve-dm-default-key-bypass.patch',
  'scripts/mainline/qseecom','scripts/mainline/ufs-rpmb',
  'scripts/mainline/boot-deadline/a9_boot_deadline-wdt.c',
  'scripts/mainline/boot-deadline/a9_boot_deadline-wdt.h',
  *['scripts/mainline/kernel/patches/'+name for name in (
   '0064-cgroup-v1-cap-sys-nice.patch','0057-regulator-fp9929a-read-only-VCOM-readback.patch',
   '0059-regulator-fp9929a-starvation-recovery.patch','0065-regulator-fp9929a-stock-pg-telemetry.patch')]]
 repo=HERE.parents[2]
 config_path='scripts/mainline/kernel/a9-android.config'
 original_config=sp.check_output(['git','-C',repo,'show',origin+':'+config_path])
 current_config=(repo/config_path).read_bytes()
 assert config_settings(original_config)==config_settings(current_config), 'kernel config settings changed; rebuild required'
 sp.run(['git','-C',repo,'diff','--exit-code',origin,'--',*[p for p in native_inputs if p!=config_path]],check=True,stdout=sp.DEVNULL)
 patch=MAIN/'video/sm6115-secure-nonpixel-iommu.patch'
 assert record.get('fbe_evidence_patch_sha256')==k.sha(MAIN/'kernel/patches/0066-fscrypt-durable-evidence.patch'), 'rebuild kernel for durable FBE evidence'
 assert record.get('fbe_dm_default_key_patch_sha256')==k.sha(MAIN/'kernel/patches/0067-fscrypt-preserve-dm-default-key-bypass.patch'), 'rebuild kernel to preserve dm-default-key bypass'
 assert record['nonpixel_iommu_patch_sha256']==k.sha(patch)
 assert record['deadline_source_sha256']==k.sha(MAIN/'boot-deadline/a9_boot_deadline-wdt.c')
 assert record['cgroup_nice_patch_sha256']==k.sha(MAIN/'kernel/patches/0064-cgroup-v1-cap-sys-nice.patch')
 assert record['pg_stock_patch_sha256']==k.sha(MAIN/'kernel/patches/0065-regulator-fp9929a-stock-pg-telemetry.patch')
 assert (source/'kernel.config').read_bytes()==k.TARGET_CONFIG
 actual,expected=k.exports(source/'vmlinux.symvers'),k.exports(k.BASE/'vmlinux.symvers')
 assert all(actual.get(n)==v for n,v in expected.items())
 assert set(actual)-set(expected) <= {'qcom_smmu_nonpixel_domain_ready'}
 assert 'qcom_smmu_nonpixel_domain_ready' in actual
 for name in ('compile-arm-smmu','compile-arm-smmu-qcom','compile-printk','compile-sysrq','native-modpost','native-link','native-image'):
  assert (source/(name+'.rc')).read_text().strip()=='0',name
 raw=gzip.decompress((source/'Image.gz').read_bytes())
 assert raw==(source/'obj/arch/arm64/boot/Image').read_bytes()
 assert gzip.decompress(raw.split(b'IKCFG_ST',1)[1].split(b'IKCFG_ED',1)[0])==k.TARGET_CONFIG
 out.mkdir(parents=True)
 # Copy only the recorded private sources, never symlink the old input cache.
 for rel,digest in record['source_sha256'].items():
  path=source/'kernel-source'/rel
  assert k.sha(path)==digest,rel
  k.write(out/'kernel-source'/rel,path.read_bytes())
 replay=out/'source-check';arm=Path('drivers/iommu/arm/arm-smmu')
 for name in ('arm-smmu.c','arm-smmu-qcom.c','arm-smmu-qcom.h'):
  k.write(replay/arm/name,(k.CLEAN/arm/name).read_bytes())
 with (out/'nonpixel-replay.log').open('w') as log:
  sp.run(['patch','--batch','--fuzz=0','-p1','-d',replay,'-i',patch],check=True,stdout=log,stderr=sp.STDOUT)
 for rel in (*[arm/name for name in ('arm-smmu.c','arm-smmu-qcom.c','arm-smmu-qcom.h')],Path('include/linux/arm-smmu-qcom-nonpixel.h')):
  assert (replay/rel).read_bytes()==(source/'kernel-source'/rel).read_bytes(),rel
 files=('Image.gz','kernel.config','Module.symvers','vmlinux.symvers','System.map','abi.json')
 for name in files:shutil.copyfile(source/name,out/name)
 # Keep source_commit as the actual build origin; validation has its own identity.
 commit=sp.check_output(['git','-C',repo,'rev-parse','HEAD'],text=True).strip()
 inputs=[repo/name for name in native_inputs]
 inputs=[p for path in inputs for p in (path.rglob('*') if path.is_dir() else [path]) if p.is_file()]
 inputs.extend([Path(__file__),patch])
 record.update(validated_source_commit=commit,nonpixel_backend_export=True,
  config_fragment_settings_identical=True,config_fragment_comment_only_change=original_config!=current_config,
  original_config_fragment_sha256=hashlib.sha256(original_config).hexdigest(),current_config_fragment_sha256=hashlib.sha256(current_config).hexdigest(),
  reused_completed_kernel=str(source),original_native_record_sha256=k.sha(source/'integ14-kernel.json'),
  validated_input_sha256={str(p.relative_to(repo)):k.sha(p) for p in inputs},
  artifact_sha256={name:k.sha(out/name) for name in files})
 (out/'integ14-kernel.json').write_text(json.dumps(record,indent=2)+'\n')
 print('INTEG30 kernel reuse PASS: original native link retained; current inputs/config/exports/source replay match',flush=True)


def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--base',type=Path,default=ROOT/'integ-20261024-13');ap.add_argument('--out',type=Path,default=ROOT/'integ14-host/kernel');ap.add_argument('--reuse-completed',type=Path,help='revalidate an existing completed native kernel after its input object cache was pruned');a=ap.parse_args()
 k=load('integ14_native',MAIN/'fingerprint/build-fp4-kernel.py')
 k.OUT=a.out.resolve();k.K=k.OUT/'kernel-source';k.OBJ=k.OUT/'obj';k.BASE=a.base.resolve()
 console=load('integ_console_config',CONSOLE)
 k.TARGET_CONFIG=console.kernel_config((k.BASE/'kernel.config').read_bytes())
 assert b'CONFIG_QCOM_TZMEM_MODE_SHMBRIDGE=y' in k.TARGET_CONFIG
 assert b'CONFIG_SCSI_UFSHCD_A9_QUERY=y' in k.TARGET_CONFIG
 assert b'# CONFIG_RPMB is not set' in k.TARGET_CONFIG
 if a.reuse_completed:
  reuse_completed(a,k)
  return
 k.EXTRA_OBJECTS=['drivers/firmware/qcom/qcom_tzmem.o','init/a9_boot_deadline.o']
 k.OUT.mkdir(parents=True,exist_ok=True)
 assert not k.OBJ.exists(),'preserve partial builds for inspection'
 # Existing native recipe needs host compiler and standard tools for link helpers.
 tool_dirs=[]
 for pattern in ('*gcc-wrapper-14.3.0/bin','*gnumake*/bin','*coreutils*/bin','*gnused*/bin','*gnugrep*/bin','*gawk*/bin','*findutils*/bin','*diffutils*/bin','*bash-5*/bin'):
  tool_dirs.extend(str(p) for p in Path('/nix/store').glob(pattern) if 'aarch64' not in str(p))
 k.ENV['PATH']+=':'+':'.join(tool_dirs)
 k.prepare();k.extra_headers()
 # Native cached commands consume generated headers, not the embedded config.
 autoconf=k.OBJ/'include/generated/autoconf.h'
 k.write(autoconf,console.generated_header(autoconf.read_bytes()))
 auto=k.OBJ/'include/config/auto.conf'
 k.write(auto,console.kernel_config(auto.read_bytes()))
 k.EXTRA_OBJECTS.extend(['kernel/printk/printk.o','drivers/tty/sysrq.o'])
 for rel in ('kernel/printk/printk.c','drivers/tty/sysrq.c'):
  k.write(k.K/rel,(k.CLEAN/rel).read_bytes())
 k.write(k.K/'init/a9_boot_deadline.c',(MAIN/'boot-deadline/a9_boot_deadline-wdt.c').read_bytes())
 k.write(k.K/'include/linux/a9_boot_deadline.h',(MAIN/'boot-deadline/a9_boot_deadline-wdt.h').read_bytes())
 # Recompile the UFS core with the RPMB read-only guard; do not reuse the
 # pre-guard object while copying only new source/headers into the image record.
 for p in (k.CLEAN/'drivers/ufs/core').iterdir():
  if p.is_file() and (p.suffix in ('.c','.h') or p.name in ('Kconfig','Makefile')):
   k.write(k.K/'drivers/ufs/core'/p.name,p.read_bytes())
 for patch in ('0001-ufs-query-hook.patch','0002-rpmb-readonly-guard.patch'):
  k.run(['patch','--batch','--fuzz=0','-p1','-d',k.K,'-i',MAIN/'ufs-rpmb'/patch],patch.removesuffix('.patch'))
 for p in (MAIN/'ufs-rpmb/driver').iterdir():
  if p.is_file():k.write(k.K/'drivers/ufs/core'/p.name,p.read_bytes())
 k.EXTRA_OBJECTS.append('drivers/ufs/core/ufshcd.o')
 # Match GKI's existing CAP_SYS_NICE migration permission. Detach this source
 # from the immutable cache and ensure the linked image consumes its object.
 cgroup_patch=MAIN/'kernel/patches/0064-cgroup-v1-cap-sys-nice.patch'
 k.write(k.K/'kernel/cgroup/cgroup-v1.c',(k.CLEAN/'kernel/cgroup/cgroup-v1.c').read_bytes())
 k.run(['patch','--batch','--fuzz=0','-p1','-d',k.K,'-i',cgroup_patch], 'cgroup-nice-patch')
 k.EXTRA_OBJECTS.append('kernel/cgroup/cgroup-v1.o')
 # Restore the published starvation API, then remove PG-only decisions.
 for rel in ('drivers/regulator/fp9929a.c','include/linux/regulator/fp9929a.h'):
  k.write(k.K/rel,(k.CLEAN/rel).read_bytes())
 for patch in ('0057-regulator-fp9929a-read-only-VCOM-readback.patch','0059-regulator-fp9929a-starvation-recovery.patch','0065-regulator-fp9929a-stock-pg-telemetry.patch'):
  k.run(['patch','--batch','--fuzz=0','-p1','-d',k.K,'-i',MAIN/'kernel/patches'/patch],patch.removesuffix('.patch'))
 k.EXTRA_OBJECTS.append('drivers/regulator/fp9929a.o')
 # Recompile both consumers of the private SMMU implementation contract.
 nonpixel_patch=MAIN/'video/sm6115-secure-nonpixel-iommu.patch'
 k.write(k.K/'drivers/iommu/dma-iommu.h',(k.CLEAN/'drivers/iommu/dma-iommu.h').read_bytes())
 for p in (k.CLEAN/'drivers/iommu/arm/arm-smmu').iterdir():
  if p.is_file() and p.suffix in ('.c','.h'):
   k.write(k.K/'drivers/iommu/arm/arm-smmu'/p.name,p.read_bytes())
 k.run(['patch','--batch','--fuzz=0','-p1','-d',k.K,'-i',nonpixel_patch], 'venus-nonpixel-iommu-patch')
 k.EXTRA_OBJECTS.extend(['drivers/iommu/arm/arm-smmu/arm-smmu.o','drivers/iommu/arm/arm-smmu/arm-smmu-qcom.o'])
 # Keep successful wrapped/native setup evidence independently of log readers.
 # Detach private source copies; retain the unchanged public/private ABI headers.
 for p in (k.CLEAN/'fs/crypto').iterdir():
  if p.is_file() and p.suffix in ('.c','.h'):
   k.write(k.K/'fs/crypto'/p.name,p.read_bytes())
 for patch in ('0062-fscrypt-accept-android-wrappedkey-v0.patch',
               '0067-fscrypt-preserve-dm-default-key-bypass.patch',
               '0066-fscrypt-durable-evidence.patch'):
  k.run(['patch','--batch','--fuzz=0','-p1','-d',k.K,'-i',MAIN/'kernel/patches'/patch],patch.removesuffix('.patch'))
 k.EXTRA_OBJECTS.extend(['fs/crypto/keyring.o','fs/crypto/inline_crypt.o'])
 k.ALLOWED_NEW_EXPORTS={'qcom_smmu_nonpixel_domain_ready'}
 k.link()
 actual,expected=k.exports(k.OUT/'vmlinux.symvers'),k.exports(k.BASE/'vmlinux.symvers')
 assert all(actual.get(n)==v for n,v in expected.items())
 added=set(actual)-set(expected)
 assert added <= {'qcom_smmu_nonpixel_domain_ready'}
 assert 'qcom_smmu_nonpixel_domain_ready' in actual
 # Existing CRCs stay fixed; one deliberately new backend capability export.
 assert (k.OUT/'kernel.config').read_bytes()==k.TARGET_CONFIG
 raw=gzip.decompress((k.OUT/'Image.gz').read_bytes())
 assert b'A9_BOOT_DEADLINE EXPIRED' in raw and b'kmsg_dump' in (k.OBJ/'System.map').read_bytes()
 for marker in (b'A9_RPMB_GUARD mode=2',b'A9_RPMB_REGISTER phase=',b'A9_QSEE_LOG phase=2',b'A9_RPMB_REJECT reason=',b'A9_RPMB_RESULT command=',b'A9_RPMB_MAP phase='):
  assert marker in raw, marker
 sources={str(p.relative_to(k.K)):k.sha(p) for p in k.K.rglob('*') if p.is_file() and not p.is_symlink()}
 commit=sp.check_output(['git','-C',HERE.parents[2],'rev-parse','HEAD'],text=True).strip()
 (k.OUT/'integ14-kernel.json').write_text(json.dumps(dict(parent=str(k.BASE),source_commit=commit,rpmb_read_only=False,rpmb_guard_mode=2,rpmb_write_scope='learned-gatekeeper-and-stock-single-kmtb-entry',qsee_log_capture=True,configuration_unchanged=k.TARGET_CONFIG==(k.BASE/'kernel.config').read_bytes(),console_loglevel_default=1,all_export_crcs_identical=actual==expected,existing_export_crcs_identical=True,added_exports=sorted(added),nonpixel_backend_export=True,nonpixel_iommu_patch_sha256=k.sha(nonpixel_patch),fbe_evidence_patch_sha256=k.sha(MAIN/'kernel/patches/0066-fscrypt-durable-evidence.patch'),fbe_dm_default_key_patch_sha256=k.sha(MAIN/'kernel/patches/0067-fscrypt-preserve-dm-default-key-bypass.patch'),native_link=True,cgroup_nice_patch_sha256=k.sha(cgroup_patch),pg_stock_patch_sha256=k.sha(MAIN/'kernel/patches/0065-regulator-fp9929a-stock-pg-telemetry.patch'),source_sha256=sources,deadline_source_sha256=k.sha(MAIN/'boot-deadline/a9_boot_deadline-wdt.c'),host_only=True,phone_access=False),indent=2)+'\n')
 print('INTEG14 kernel PASS: parent export CRCs preserved; early console level1; one nonpixel capability export; native linker',flush=True)
if __name__=='__main__':main()
