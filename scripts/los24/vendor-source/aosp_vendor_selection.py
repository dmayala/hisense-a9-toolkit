# SPDX-License-Identifier: Apache-2.0
"""Run unchanged AOSP NOTICE resolution for the RC1 vendor file selection.

The GSI product does not install vendor. Change only the installed-file input in
an output-local compliance DB; keep AOSP module/package/static-license logic.
Unknown providers and license diagnostics are reports, not release blockers.
"""
import argparse
from contextlib import closing
import gzip
import json
import re
from pathlib import Path
import sqlite3
import subprocess


def generate(plan, database, output, command=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    c=sqlite3.connect(output/'selected-compliance.db');c.row_factory=sqlite3.Row
    with closing(sqlite3.connect('file:'+str(Path(database).resolve())+'?mode=ro',uri=True)) as original:original.backup(c)
    rows=[dict(r) for r in c.execute('select * from modules')]
    by_file={}
    for row in rows:
        for source in set(row['installed_files'].split()+row['built_files'].split()):by_file.setdefault(source,[]).append(row)
    c.execute('delete from make_metadata')
    # Aliases use the original module's complete metadata, with only its install
    # destination changed. Static-dependency rows and default licenses stay intact.
    c.execute("update modules set installed_files=''")
    columns=[r[1] for r in c.execute('pragma table_info(modules)')]
    selected=[];unresolved=[]
    product=plan['out_dir']+'/target/product/generic_arm64'
    for i,item in enumerate(plan['aosp_notice_selection']):
        candidates=[]
        for source in item.get('sources',[item.get('source','')]):candidates.extend(by_file.get(source,[]))
        exact=[r for r in candidates if r['name']==item['module'].removesuffix('.vendor') or r['name']==item['module']]
        if exact:candidates=exact
        # Multiple architecture/Make aliases can describe identical provenance.
        unique={(r['name'],r['package'],r['licenses'],r['static_dep_files'],r['whole_static_dep_files']):r for r in candidates}
        if len(unique)!=1:
            unresolved.append(dict(item,reason='AOSP compliance provider unavailable/ambiguous',providers=len(unique)));continue
        row=dict(next(iter(unique.values())));row['id']='rc1-selected-'+str(i);row['installed_files']=product+'/'+item['target']
        c.execute('insert into modules ('+','.join(columns)+') values ('+','.join('?' for _ in columns)+')',[row[k] for k in columns])
        values={k:'' for k in [r[1] for r in c.execute('pragma table_info(make_metadata)')]}
        values.update(installed_file=row['installed_files'],module_path=row['package'],is_soong_module='true')
        c.execute('insert into make_metadata ('+','.join(values)+') values ('+','.join('?' for _ in values)+')',list(values.values()))
        selected.append(dict(item,package=row['package']))
    c.commit();c.close()
    tool=plan['out_dir']+'/host/linux-x86/bin/gen_notice_xml'
    args=(command or [tool])+['--output_file',str(output/'NOTICE.xml.gz'),'--metadata',str(output/'selected-compliance.db'),'--partition','vendor','--product_out',product,'--soong_out',plan['out_dir']+'/soong']
    run=subprocess.run(args,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (output/'aosp-tool.log').write_text(run.stdout)
    # Preserve tool diagnostics, including any missing source license. They do
    # not stop a hardware candidate. A partial XML is never used as a notice.
    if run.returncode:
        (output/'NOTICE.xml.gz').write_bytes(gzip.compress(b'<?xml version="1.0"?><licenses/>',mtime=0))
    xml=gzip.decompress((output/'NOTICE.xml.gz').read_bytes()).decode()
    # Some upstream GPL texts contain form-feed pagination, emitted verbatim by
    # AOSP. Counting/reporting must not turn that into another licensing gate.
    covered=set(re.findall(r'<file-name\b[^>]*>([^<]*)</file-name>',xml))
    unlicensed=[dict(r,reason='No license text returned by AOSP for shipped file') for r in selected if '/'+r['target'] not in covered]
    report={'status':'REPORT_ONLY','resolver':'unchanged AOSP gen_notice_xml','scope':'exact RC1 shipped LOS/native file selection; no build-only nodes',
        'selected_files':len(selected),'notice_file_entries':xml.count('<file-name '),'license_texts':xml.count('<file-content '),
        'unresolved_providers':unresolved,'without_aosp_notice':unlicensed,'tool_exit_code':run.returncode,'tool_log':'aosp-tool.log'}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('AOSP vendor NOTICE:',len(selected),'selected,',report['license_texts'],'texts;',len(unresolved)+len(unlicensed),'informational findings')
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--plan',required=True);parser.add_argument('--database',required=True);parser.add_argument('--out',required=True)
    args=parser.parse_args();generate(json.loads(Path(args.plan).read_text()),args.database,args.out)
