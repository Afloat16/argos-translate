"""Fresh-process real-model ABBA timing and public API output comparison."""
import json, os, pathlib, re, statistics, subprocess
ROOT=pathlib.Path(__file__).resolve().parent
python=ROOT/'.venv-argos/bin/python'
versions={'baseline':ROOT/'argos_empty_probe_work','patched':ROOT/'argos_empty_model_work'}
rows=[]
log=ROOT/'argos_empty_real_comparison.log'
log.write_text('')
def run(version,case,n,phase):
    env=dict(os.environ,PYTHONPATH=str(versions[version]))
    cmd=[str(python),str(ROOT/'probe_argos_empty_input.py'),'--case',case,'--hypotheses',str(n)]
    p=subprocess.run(cmd,cwd=ROOT,env=env,text=True,capture_output=True)
    with log.open('a') as f: f.write(f'{version} {case} {n} {phase}\n'+p.stdout+p.stderr+'\n')
    assert p.returncode==0,(cmd,p.returncode,p.stderr)
    row=json.loads(next(line for line in p.stdout.splitlines() if line.startswith('{')))
    row.update(version=version,phase=phase,exit_code=p.returncode,command=cmd)
    assert row['source_file'].startswith(str(versions[version])),row
    rows.append(row)
    (ROOT/'argos_empty_real_comparison.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    print(version,case,n,round(row['seconds']*1000,3),'ms',row['peak_rss_after_kib']-row['peak_rss_before_kib'],'KiB native',len(row['native_constructors']),flush=True)
for case,n in [('empty',1),('newlines',4)]:
    for version in ['baseline','patched','patched','baseline','baseline','patched','patched','baseline']:
        run(version,case,n,'benchmark')
for case,n in [('empty',4),('newlines',1),('spaces',1),('hello',1),('hello',4),('mixed',1),('mixed',4),('empty',0),('empty',-1)]:
    for version in ['baseline','patched']: run(version,case,n,'controls')
for case,n in sorted(set((r['case'],r['num_hypotheses']) for r in rows)):
    selected=[r for r in rows if (r['case'],r['num_hypotheses'])==(case,n)]
    expected=next(r for r in selected if r['version']=='baseline')
    for r in selected:
        assert r['result']==expected['result'],(case,n,'result mismatch',r,expected)
        def normalized_error(error):
            if error is None: return None
            return {'type': error['type'], 'message': re.sub(r'object at 0x[0-9a-f]+', 'object at <address>', error['message'])}
        assert normalized_error(r['error'])==normalized_error(expected['error']),(case,n,'error mismatch',r,expected)
summary=[]
for case,n in [('empty',1),('newlines',4)]:
    row={'case':case,'num_hypotheses':n}
    for version in versions:
        selected=[r for r in rows if r['phase']=='benchmark' and r['case']==case and r['version']==version]
        row[version]={'runs':len(selected),'median_seconds':statistics.median(r['seconds'] for r in selected),'median_peak_rss_delta_kib':statistics.median(r['peak_rss_after_kib']-r['peak_rss_before_kib'] for r in selected),'native_constructors':[len(r['native_constructors']) for r in selected]}
    summary.append(row)
(ROOT/'argos_empty_real_comparison_summary.json').write_text(json.dumps({'all_values_and_scores_match':True,'records':len(rows),'summary':summary},indent=2)+'\n')
print(json.dumps(summary,indent=2),flush=True)
