"""Five focused host-Bash cases using the actual changed remote-master script."""
from pathlib import Path
import argparse,hashlib,json,os,subprocess as sp
T=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--dependencies',type=Path,required=True);a=p.parse_args();R=a.out
O=R/'shell-smoke';O.mkdir()
deps=json.loads((a.dependencies).read_text())
order=(T/'integration/lib/modules/modules.sensors').read_text().splitlines();loaded=set()
for name in order:
    native=name[:-3].replace('-','_');required={x.replace('-','_') for x in deps[native][1]}
    assert required<=loaded,(name,required-loaded)
    loaded.add(native)
for dep in ['qrtr.ko','qrtr-smd.ko','qmi_helpers.ko','qcom_pdr_msg.ko','qcom_pd_mapper.ko']:
    assert order.index(dep)<order.index('qcom_q6v5_pas.ko')
assert order.index('qcom_q6v5_pas.ko')<order.index('snd.ko')
source=T/'integration/bin/a9-remote-masters.sh'
sp.run(['bash','-n',str(source)],check=True)
rows=[]
for name in ['immediate','delayed','timeout','duplicate','optional-audio-failure']:
    root=O/name;root.mkdir();sys=root/'sys';proc=root/'proc';vnd=root/'vendor'
    for d in [sys/'class/remoteproc',sys/'module/firmware_class/parameters',sys/'module/qcom_q6v5_pas/parameters',sys/'module/fastrpc/parameters',proc/'sys/kernel',vnd/'firmware',vnd/'lib/modules',vnd/'bin']:
        d.mkdir(parents=True,exist_ok=True)
    (sys/'module/firmware_class/parameters/path').write_text(str(vnd/'firmware')+'\n')
    (sys/'module/qcom_q6v5_pas/parameters/a9_adsp_manual_start').write_text('Y\n')
    (sys/'module/fastrpc/parameters/a9_sensor_fastrpc').write_text('Y\n')
    (proc/'sys/kernel/modprobe').write_text('');(proc/'uptime').write_text('35.0 0\n')
    (vnd/'firmware/dsp.bin').write_bytes(b'synthetic DSP fixture')
    digest=hashlib.sha256((vnd/'firmware/dsp.bin').read_bytes()).hexdigest()
    (vnd/'firmware/a9adsp.SHA256SUMS').write_text(digest+'  dsp.bin\n')
    node=root/'dt/remoteproc@a400000';node.mkdir(parents=True);(node/'compatible').write_bytes(b'qcom,sm6115-adsp-pas\0')
    ready=root/'ready';ready.mkdir()
    for i in range(2):
        rp=ready/('remoteproc'+str(i));(rp/'device').mkdir(parents=True)
        (rp/'device/of_node').symlink_to(node)
        for f,value in [('state','running'),('recovery','enabled'),('coredump','enabled')]: (rp/f).write_text(value+'\n')
    if name in ['immediate','duplicate']:
        (sys/'class/remoteproc/remoteproc0').symlink_to(ready/'remoteproc0')
    if name=='duplicate':(sys/'class/remoteproc/remoteproc1').symlink_to(ready/'remoteproc1')
    (vnd/'lib/modules/modules.sensors').write_text('\n'.join(order)+'\n')
    (vnd/'bin/a9ml-module-load.sh').write_text('''a9ml_module_load() {
        printf '%s\\n' "$1" >> "$CALLS"
        [ "$1" != snd.ko ]
    }
''')
    wrapper=root/'exercise.sh';wrapper.write_text('''setprop() { printf '%s=%s\\n' "$1" "$2" >> "$PROPS"; }
getprop() { printf '0\\n'; }
A9R_SOURCE_ONLY=1
. "$SOURCE"
tick=35
sleep() {
    tick=$((tick+1)); printf '%s.0 0\\n' "$tick" > "$A9R_PROC/uptime"
    if [ "$CASE" = delayed ] && [ "$tick" = 45 ]; then
        ln -s "$READY/remoteproc0" "$A9R_SYS/class/remoteproc/remoteproc0"
    fi
}
FWD="$A9R_VENDOR/firmware"
if [ "$CASE" = optional-audio-failure ]; then main
else boot_one adsp qcom,sm6115-adsp-pas remoteproc@a400000
fi
''')
    env=dict(os.environ,A9R_SYS=str(sys),A9R_PROC=str(proc),A9R_VENDOR=str(vnd),A9R_KMSG=str(root/'kmsg'),SOURCE=str(source),PROPS=str(root/'props'),CALLS=str(root/'calls'),READY=str(ready),CASE=name)
    r=sp.run(['bash',str(wrapper)],env=env,capture_output=True,text=True,timeout=10)
    (root/'stderr').write_text(r.stderr);props=(root/'props').read_text()
    expected=0 if name in ['immediate','delayed'] else 1
    assert r.returncode==expected,(name,r.returncode,r.stderr)
    if expected==0:
        assert 'vendor.a9.adsp.ready=1' in props and 'vendor.a9.adsp.state=running' in props
        assert (ready/'remoteproc0/recovery').read_text()=='disabled\n'
    elif name=='timeout':
        assert 'fail:remoteproc-register-timeout' in props
        assert (proc/'uptime').read_text()=='95.0 0\n' # default 60-second bound
    elif name=='duplicate':assert 'fail:remoteproc-count' in props
    else:
        assert 'fail:module-snd.ko' in props
        calls=(root/'calls').read_text().splitlines()
        assert calls.index('qrtr.ko')<calls.index('qcom_q6v5_pas.ko')<calls.index('snd.ko')
    if expected:
        assert (ready/'remoteproc0/recovery').read_text()=='enabled\n'
    rows.append(dict(case=name,rc=r.returncode,uptime=(proc/'uptime').read_text().split()[0],properties=props.splitlines()))
result=dict(status='PASS',shell='host Bash; no Android/QEMU execution',actual_boot_one=True,module_insertion='stub; never loads a host module',clock='fake /proc/uptime advanced by sleep stub',default_registration_timeout_seconds=60,module_dependencies_ordered=True,QRTR_runtime_dependency_before_PAS=True,cases=rows)
(R/'shell-smoke.json').write_text(json.dumps(result,indent=2)+'\n');print('Five remote-master cases PASS')
