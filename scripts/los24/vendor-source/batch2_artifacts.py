# SPDX-License-Identifier: Apache-2.0
"""Offline type and public signer checks. Never execute target artifacts."""
import hashlib
import struct
import zipfile


def take(data,pos):
    if pos+4>len(data):raise ValueError('truncated APK signed field')
    length=struct.unpack_from('<I',data,pos)[0];start=pos+4;end=start+length
    if end>len(data):raise ValueError('APK signed field exceeds container')
    return data[start:end],end


def apk_signers(data):
    # Locate the unique terminal ZIP EOCD; reject unsupported ZIP64 APK layouts.
    end=data.rfind(b'PK\x05\x06',max(0,len(data)-65557))
    if end<0 or end+22>len(data):raise ValueError('APK ZIP end missing')
    comment=struct.unpack_from('<H',data,end+20)[0]
    if end+22+comment!=len(data):raise ValueError('APK ZIP end/comment differs')
    central=struct.unpack_from('<I',data,end+16)[0]
    if central<24 or data[central-16:central]!=b'APK Sig Block 42':raise ValueError('APK v2/v3 signing block required')
    size=struct.unpack_from('<Q',data,central-24)[0];start=central-size-8
    if start<0 or start+8>central-24 or struct.unpack_from('<Q',data,start)[0]!=size:raise ValueError('APK signing block sizes differ')
    pos=start+8;stop=central-24;digests=[];ids=set()
    while pos<stop:
        if pos+8>stop:raise ValueError('truncated APK signing pair')
        length=struct.unpack_from('<Q',data,pos)[0];pos+=8
        if length<4 or pos+length>stop:raise ValueError('invalid APK signing pair')
        kind=struct.unpack_from('<I',data,pos)[0];value=data[pos+4:pos+length];pos+=length
        if kind not in (0x7109871a,0xf05368c0,0x1b93ad61):continue
        if kind in ids:raise ValueError('duplicate APK signing scheme')
        ids.add(kind);signers,consumed=take(value,0)
        if consumed!=len(value):raise ValueError('extra APK signer bytes')
        signer,consumed=take(signers,0)
        if consumed!=len(signers):raise ValueError('exactly one public signer required')
        signed,_=take(signer,0);_,offset=take(signed,0);certificates,_=take(signed,offset)
        certificate,consumed=take(certificates,0)
        if consumed!=len(certificates) or not certificate:raise ValueError('one nonempty signing certificate required')
        digests.append(hashlib.sha256(certificate).hexdigest())
    if not digests:raise ValueError('APK signing scheme missing')
    return digests


def verify(path,target,expected_certificate):
    if target.endswith('.apk'):
        digests=apk_signers(path.read_bytes())
        if any(d!=expected_certificate for d in digests):raise ValueError('APK signer is not the pinned public test certificate')
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            if len(names)!=len(set(names)) or 'AndroidManifest.xml' not in names or 'resources.arsc' not in names or any(n.endswith('.dex') for n in names):raise ValueError('resource-only APK shape differs')
        return {'kind':'resource-only-apk','signer_certificate_sha256':expected_certificate,'cryptographic_signature_verified':False}
    if target.endswith('.jar'):
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            if len(names)!=len(set(names)) or 'classes.dex' not in names:raise ValueError('DEX JAR required')
            data=z.read('classes.dex')
            if len(data)<112 or not data.startswith(b'dex\n') or b'La9/aod/Preferences;' not in data:raise ValueError('preferences DEX entry point missing')
        return {'kind':'dex-jar','entry_point':'a9.aod.Preferences','target_executed':False}
    with path.open('rb') as f:data=f.read(20)
    if data[:6]!=b'\x7fELF\x02\x01' or len(data)<20 or struct.unpack_from('<H',data,18)[0]!=183:raise ValueError('ELF64 little-endian AArch64 required')
    return {'kind':'aarch64-elf','target_executed':False}
