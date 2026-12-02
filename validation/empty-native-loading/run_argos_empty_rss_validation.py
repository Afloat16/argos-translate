import json,os,pathlib,statistics,subprocess
ROOT=pathlib.Path(__file__).resolve().parent
python=ROOT/'.venv-argos/bin/python'
versions={'baseline':ROOT/'argos_empty_probe_work','patched':ROOT/'argos_empty_model_work'}
rows=[]
log=ROOT/'argos_empty_rss_validation.log';log.write_text('')
for case in ['hello','mixed','empty_then_hello']:
 for repeat in range(3):
  order=['baseline','patched'] if repeat%2==0 else ['patched','baseline']
  for version in order:
   cmd=[str(python),str(ROOT/'probe_argos_empty_input.py'),'--case',case]
   p=subprocess.run(cmd,cwd=ROOT,env=dict(os.environ,PYTHONPATH=str(versions[version])),text=True,capture_output=True)
   with log.open('a') as f:f.write(f'{case} {repeat} {version}\n'+p.stdout+p.stderr+'\n')
   assert p.returncode==0,(cmd,p.returncode,p.stderr)
   r=json.loads(next(line for line in p.stdout.splitlines() if line.startswith('{')))
   r.update(version=version,repeat=repeat,command=cmd,exit_code=p.returncode)
   assert r['error'] is None,r
   assert len(r['native_constructors'])==1,r
   if case=='empty_then_hello': assert r['after_empty']['native_constructors']==(1 if version=='baseline' else 0),r
   rows.append(r)
   (ROOT/'argos_empty_rss_validation.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
   print(version,case,repeat,'current delta KiB',r['current_rss_after_kib']-r['current_rss_before_kib'],'peak delta KiB',r['peak_rss_after_kib']-r['peak_rss_before_kib'],flush=True)
summary=[]
for case in ['hello','mixed','empty_then_hello']:
 s={'case':case}
 for version in versions:
  selected=[r for r in rows if r['case']==case and r['version']==version]
  s[version]={'runs':len(selected),'current_rss_delta_kib':[r['current_rss_after_kib']-r['current_rss_before_kib'] for r in selected],'median_current_rss_delta_kib':statistics.median(r['current_rss_after_kib']-r['current_rss_before_kib'] for r in selected),'median_peak_rss_delta_kib':statistics.median(r['peak_rss_after_kib']-r['peak_rss_before_kib'] for r in selected)}
 values=[r['result'] for r in rows if r['case']==case]; assert all(v==values[0] for v in values)
 summary.append(s)
(ROOT/'argos_empty_rss_validation_summary.json').write_text(json.dumps({'all_outputs_match':True,'summary':summary},indent=2)+'\n')
print(json.dumps(summary,indent=2),flush=True)
for version in versions:
 cmd=[str(python),str(ROOT/'probe_argos_empty_boundaries.py'),str(ROOT/('argos_empty_all_boundaries_'+version+'.json'))]
 p=subprocess.run(cmd,cwd=ROOT,env=dict(os.environ,PYTHONPATH=str(versions[version])),text=True,capture_output=True)
 (ROOT/('argos_empty_all_boundaries_'+version+'.log')).write_text(p.stdout+p.stderr)
 assert p.returncode==0,(version,p.stderr)
 print(version,'full boundaries complete',flush=True)
