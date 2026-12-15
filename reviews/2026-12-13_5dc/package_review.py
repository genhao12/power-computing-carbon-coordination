"""Render and verify the local report. No external requests."""
from pathlib import Path
import markdown,hashlib,json,zipfile,base64
from bs4 import BeautifulSoup
H=Path(__file__).resolve().parent
def read(p):return (H/p).read_text(encoding='utf-8-sig')
calls=json.loads(read('run.json'))['calls']
assert len(calls)==len(set(c['session_id'] for c in calls))==6
assert all(c['model']=='gpt-6.3-astra' and c['status']=='completed' for c in calls)
assert {c['role'] for c in calls}==set('coordinator experiment workload grid_carbon publication verifier'.split())
x=json.loads(read('checks.json'))
assert (x['manifest'],x['executed'],x['qbad'],x['q_pair_pass'],x['tradeoff'])==(30,502,2581,3,29)
assert max(x['abs_max_errors'].values())<1e-6
def md(name):return BeautifulSoup(markdown.markdown(read(name),extensions=['tables','toc','fenced_code']),"html.parser")
body=md('审查报告.md')
assert [len(body.find_all('td',string=v)) for v in ['CRITICAL','MAJOR','MINOR']]==[3,8,5]
nav=[]
for i,h in enumerate(body.find_all('h2'),1):
    h['id']='sec'+str(i)
    nav.append(f'<a href="#sec{i}">{h.text}</a>')
for tbl in body.find_all('table'):
    tbl.wrap(body.new_tag('div',attrs={'class':'wrap'}))
    for td in tbl.find_all('td'):
        if td.text in ['CRITICAL','MAJOR','MINOR']: td['class']=td.text
for a in body.find_all('a',href=True):
    if not a['href'].startswith('https://'):assert (H/a['href']).is_file(),a
style="""body{font:16px/1.85 'Microsoft YaHei',sans-serif;background:#eff4f6;color:#193443;margin:0}main{max-width:1050px;margin:auto;background:white;padding:4vw}h1{line-height:1.4;font-size:1.95em}h2{margin-top:2.2em;border-top:2px solid #176965;padding-top:14px;color:#135d5a}h3{margin-top:1.8em}a{color:#126a76;text-underline-offset:3px}nav{display:flex;flex-wrap:wrap;gap:6px}nav a{font-size:14px;text-decoration:none;padding:4px 11px;background:#e6f5ef}table{border-collapse:collapse;min-width:600px;width:100%;font-size:14px}th,td{padding:8px 10px;border-bottom:1px solid #dbe6ea;vertical-align:top}th{background:#234657;color:white}tr:nth-child(even){background:#f5f8fa}.wrap{overflow:auto}.CRITICAL{font-weight:bold;color:#ac3425}.MAJOR{color:#98490f}.MINOR{color:#31616e}img{width:100%;max-width:490px}li{margin-bottom:7px}summary{color:#115c63;cursor:pointer;font-weight:bold}@media print{main{padding:0}body{font-size:10pt;background:white}table{font-size:8pt;min-width:0}tr,h2,h3{break-inside:avoid}h2,h3{break-after:avoid}nav{display:none}.wrap{overflow:visible}}"""
imgs=''.join('<img alt="图%d" src="data:image/png;base64,%s">'%(i,base64.b64encode((H/f'fig{i}.png').read_bytes()).decode()) for i in range(1,5))
html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>六角色科研审查 · 五站配对研究</title><style>'+style+'</style><main><nav>'+''.join(nav)+'</nav>'+str(body)+'<details><summary>查看四幅原图缩略图</summary>'+imgs+'</details></main></html>'
(H/'审查报告.html').write_text(html,encoding='utf8')
for anchor in md('README.md').find_all('a',href=True):assert (H/anchor['href']).exists()
files=sorted(p for p in H.iterdir() if p.is_file() and p.name!='sha256.json')
(H/'sha256.json').write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files},ensure_ascii=False,indent=2),encoding='utf8')
archive=H.with_suffix('.zip')
with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for p in files+[H/'sha256.json']:z.write(p,H.name+'/'+p.name)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    print('Verified',len(z.namelist()),'files',len(nav),'sections',len(body.find_all("table")),'tables',archive.stat().st_size,'bytes')
