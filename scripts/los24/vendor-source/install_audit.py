# SPDX-License-Identifier: Apache-2.0
"""Stdlib-only generated Kati install-rule audit; never builds or changes sources.

Ownership is the actual first native producer input, not an installed basename.
Every colliding platform peer is retained. No system/host exemption is inferred
from a similarly named module or from a successful Soong graph generation.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re


def sha(data):return hashlib.sha256(data).hexdigest()


def normalized(value,plan):
    root=plan.get('root','').rstrip('/')
    if root and value.startswith(root+'/'):value=value[len(root)+1:]
    return value


def ownership(source,plan):
    source=normalized(source,plan)
    base=plan['out_dir'].rstrip('/')+'/soong/.intermediates/'
    device=plan['device_relative'].strip('/')
    for suffix in ('rc1m-batch2/','rc1m-batch3/'):
        prefix=base+device+'/'+suffix
        if source.startswith(prefix):return {'scope':suffix.rstrip('/'),'relative':source[len(prefix):]}
    prefix=base+'hardware/interfaces/configstore/'
    if source.startswith(prefix):return {'scope':'configstore','relative':source[len(prefix):]}
    return None


def location(target,plan):
    target=normalized(target,plan);base=plan['out_dir'].rstrip('/')+'/'
    if target.startswith(base+'host/'):return 'host'
    match=re.match(re.escape(base)+r'target/product/([^/]+)/([^/]+)(?:/|$)',target)
    if match:
        suffix=target[match.end():]
        if match[2]=='system' and suffix.startswith('product/'):return 'product'
        if match[2]=='system' and suffix.startswith('system_ext/'):return 'system_ext'
        return match[2]
    if target.startswith(base+'target/common/'):return 'target-common'
    if target.startswith(base+'soong/'):return 'soong-intermediate'
    return 'other'


def parse(text):
    """Only command-bearing target rules; declarations without commands do not install."""
    lines=text.splitlines();rules=[];pending=None;continuation='';start=0
    def commit():
        if pending and pending['commands']:
            for target in pending['targets']:
                rules.append({'target':target,'source':pending['source'],'normal_inputs':pending['normal_inputs'],'order_only_inputs':pending['order_only_inputs'],'line':pending['line'],'commands':pending['commands'],'recipe_sha256':sha(('\n'.join(pending['commands'])+'\n').encode())})
    for number,line in enumerate(lines,1):
        if line.startswith('\t'):
            if pending:pending['commands'].append(line[1:])
            continue
        if continuation:
            line=continuation+line.lstrip();number=start;continuation=''
        if line.rstrip().endswith('\\'):
            continuation=line.rstrip()[:-1]+' ';start=number;continue
        if not line.strip() or line.lstrip().startswith('#'):continue
        commit();pending=None
        if ':' not in line or re.search(r'(?::=|::=)',line):continue
        left,right=line.split(':',1)
        targets=left.split();normal,separator,order=right.partition('|')
        inputs=normal.split()
        if not targets:continue
        pending={'targets':targets,'source':inputs[0] if inputs else None,'normal_inputs':inputs,'order_only_inputs':order.split() if separator else [],'line':number,'commands':[]}
    commit()
    return rules


def exception(rule,plan,allowed):
    target=normalized(rule['target'],plan);source=normalized(rule['source'],plan)
    base=plan['out_dir'].rstrip('/')+'/target/product/'
    # Exactly this vendor storage APEX's internal packaging tree, never SYSTEM.
    tail=target[len(base):].split('/',2) if target.startswith(base) else []
    storage_source=plan['out_dir'].rstrip('/')+'/soong/.intermediates/'+plan['device_relative'].strip('/')+'/rc1m-batch3/health-source/storage/'
    if len(tail)==3 and tail[0] and tail[1]=='apex' and tail[2].startswith('com.google.cf.health.storage/') and source.startswith(storage_source):
        return 'exact storage APEX internal staging'
    pair=(target,source)
    if pair in allowed:return allowed[pair]
    return None


def audit(plan,text):
    rules=parse(text);by_target=defaultdict(list);owned=[];malformed=[]
    for rule in rules:
        rule['target']=normalized(rule['target'],plan)
        if rule['source'] is not None:rule['source']=normalized(rule['source'],plan)
        by_target[rule['target']].append(rule)
        owner=ownership(rule['source'],plan) if rule['source'] else None
        if rule['source'] and owner is None and any(marker in rule['source'] for marker in ('/rc1m-batch2/','/rc1m-batch3/','/hardware/interfaces/configstore/')):
            malformed.append({'line':rule['line'],'target':rule['target'],'source':rule['source'],'reason':'owned source marker has foreign output root or unresolved source syntax'})
        if owner:
            rule.update(owned=owner,classification=location(rule['target'],plan));owned.append(rule)
            if any(char in rule['target']+rule['source'] for char in ('$','\\')) or '..' in Path(rule['target']).parts or '..' in Path(rule['source']).parts:
                malformed.append({'line':rule['line'],'target':rule['target'],'source':rule['source'],'reason':'owned rule path contains unresolved Make expression or unsafe syntax'})
    allowed={}
    for row in plan.get('install_audit',{}).get('allowed_nonvendor',[]):
        if set(row)!={'target','source','reason'} or not isinstance(row['reason'],str) or not row['reason'].strip():raise ValueError('exact documented configstore install exception required')
        target,source=normalized(row['target'],plan),normalized(row['source'],plan)
        owner=ownership(source,plan)
        interface=re.fullmatch(r'(1\.[01])/(android\.hardware\.configstore@1\.[01])/(android_(?:product_|recovery_)?arm64_[^/]+_shared|linux_glibc_x86_64_shared)/(android\.hardware\.configstore@1\.[01]\.so)',owner['relative']) if owner and owner['scope']=='configstore' else None
        if not interface or interface[2]!='android.hardware.configstore@'+interface[1] or interface[4]!=interface[2]+'.so' or not target.endswith('/lib64/'+interface[4]) or location(target,plan) not in ('system','product','recovery','host') or any(c in target+source for c in ('*','?','$','\\')) or '..' in Path(target).parts or '..' in Path(source).parts:
            raise ValueError('nonvendor exception must be one exact generated configstore counterpart')
        if (target,source) in allowed:raise ValueError('duplicate configstore install exception')
        allowed[target,source]=row['reason']
    collisions=[];identical=[]
    for target,entries in sorted(by_target.items()):
        if not any(ownership(row['source'],plan) for row in entries if row['source']):continue
        unique={(row['source'],row['recipe_sha256']) for row in entries}
        if len(unique)>1:collisions.append({'target':target,'classification':location(target,plan),'native_producers':sorted({row['source'] for row in entries if row['source']}),'rules':entries})
        elif len(entries)>1:identical.append({'target':target,'rules':entries})
    nonvendor=[];unexpected=[]
    for row in owned:
        if row['classification']=='vendor':continue
        record=dict(row,exception=exception(row,plan,allowed));nonvendor.append(record)
        if record['exception'] is None:unexpected.append(record)
    counts={'all_command_rules':len(rules),'owned_rules':len(owned),'missing_owned_rules':not bool(owned),'owned_unique_targets':len({r['target'] for r in owned}),'owned_collisions':len(collisions),'owned_nonvendor_rules':len(nonvendor),'unexpected_nonvendor_rules':len(unexpected),'allowed_nonvendor_rules':len(nonvendor)-len(unexpected),'malformed_owned_rules':len(malformed),'repeated_identical_owned_targets':len(identical)}
    counts['owned_by_scope']=dict(sorted(Counter(r['owned']['scope'] for r in owned).items()))
    counts['owned_by_classification']=dict(sorted(Counter(r['classification'] for r in owned).items()))
    counts['nonvendor_by_producer']=dict(sorted(Counter(r['source'].split('/soong/.intermediates/',1)[-1].rsplit('/',2)[0] for r in nonvendor).items()))
    counts['collisions_by_owned_producer']=dict(sorted(Counter(source.split('/soong/.intermediates/',1)[-1].rsplit('/',2)[0] for r in collisions for source in r['native_producers'] if ownership(source,plan)).items()))
    return {'schema':1,'kind':'owned-kati-install-audit','status':'FAIL' if collisions or unexpected or malformed or not owned else 'PASS','counts':counts,'owned_rules':owned,'collisions':collisions,'nonvendor_rules':nonvendor,'unexpected_nonvendor':unexpected,'malformed_owned_rules':malformed,'repeated_identical_owned_targets':identical,'declared_configstore_exceptions':[{'target':t,'source':s,'reason':reason} for (t,s),reason in sorted(allowed.items())],'scope':'Actual generated command-bearing install target/native-producer collision and owned output partition gate only; not compilation, ABI or runtime qualification.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('plan','installs','out'):parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--gate',action='store_true');args=parser.parse_args()
    plan_data=args.plan.read_bytes();install_data=args.installs.read_bytes();result=audit(json.loads(plan_data),install_data.decode())
    result.update(plan_sha256=sha(plan_data),installs_sha256=sha(install_data))
    args.out.parent.mkdir(parents=True,exist_ok=True);args.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'counts':result['counts']},sort_keys=True))
    if args.gate and result['status']!='PASS':raise SystemExit(1)

if __name__=='__main__':main()
