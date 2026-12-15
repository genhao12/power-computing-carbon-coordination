"""Build a local reading copy and evidence archive after all acceptance checks."""
from pathlib import Path
import base64
import hashlib
import json
import re
from zipfile import ZipFile, ZIP_DEFLATED
from .controlled import ROOT, OUT
from .run_controlled import protocol_hash

PAPER=ROOT/'paper_5dc_controlled_v2'
REPORT=ROOT/'reviews/rectification'
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))

def hashfile(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def html_render(md,folder):
    from bs4 import BeautifulSoup
    from markdown import markdown
    from latex2mathml.converter import convert
    eqs={}
    def formula(m):
        formula=m.group(1) or m.group(2)
        display=m.group(1) is not None
        key='FORMULANUMBER'+str(len(eqs))+'X'
        tags=re.findall(r'\\tag\{(\d+)\}',formula)
        text=re.sub(r'\\tag\{\d+\}','',formula).strip()
        math=convert(text,display='block' if display else 'inline')
        eqs[key]=('<span class="equation">'+math+(' ('+tags[0]+')' if tags else '')+'</span>') if display else math
        return key
    source=re.sub(r'\\\[(.*?)\\\]|\\\((.*?)\\\)',formula,md,flags=re.S)
    body=markdown(source,extensions=['tables','fenced_code','sane_lists'])
    for key,math in eqs.items():body=body.replace(key,math)
    doc=BeautifulSoup(body,'html.parser')
    sections=[]
    for i,h in enumerate(doc.select('h2')):
        h['id']='section-'+str(i)
        sections.append(f'<a href="#{h["id"]}">{h.text}</a>')
    for t in doc.select('table'):
        t.wrap(doc.new_tag('div',attrs={'class':'scroll'}))
    for img in doc.select('img'):
        file=folder/img['src']
        img['src']='data:image/png;base64,'+base64.b64encode(file.read_bytes()).decode()
        f=img.wrap(doc.new_tag('figure'))
        caption=doc.new_tag('figcaption')
        caption.string=img.get('alt','')
        f.append(caption)
    for a in doc.select("a[href]"):
        if not a['href'].startswith(('https:','#','http:')):
            assert (folder/a['href']).exists(),a['href']
    css="""body{font:16px/1.9 'Microsoft YaHei',sans-serif;color:#183247;background:#f1f5f5;margin:0}main{background:white;max-width:1020px;margin:auto;padding:4vw}h1{font-size:2em;line-height:1.4}h2{border-top:2px solid #186453;padding-top:12px;margin-top:2em;color:#115c50}h3{color:#274865;margin-top:1.8em}nav{display:flex;flex-wrap:wrap;gap:8px}nav a{font-size:14px;text-decoration:none;background:#e8f4ef;padding:3px 9px}a{color:#076c68;text-underline-offset:4px}p{margin:1.1em 0}th{color:white;background:#173e52}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:8px;border-bottom:1px solid #cfdbdf;vertical-align:top}tr:nth-child(even){background:#f2f7f8}figure{margin:1.8em 0}figcaption{font-size:.92em;color:#334d65}img{width:100%}.equation{display:flex;align-items:center;gap:10px;background:#f5f9fa;padding:10px}math{font-family:'Cambria Math',math}.scroll,.equation{overflow:auto}@media print{nav{display:none}body{background:white;font-size:10pt}main{padding:0}table{font-size:8pt}h2,h3{break-after:avoid}tr,figure{break-inside:avoid}.scroll{overflow:visible}}"""
    return '<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+doc.h1.text+'</title><style>'+css+'</style><main><nav>'+''.join(sections)+'</nav>'+str(doc)+'</main></html>'

def main():
    acceptance=read(OUT/'acceptance/acceptance.json')
    controls=read(OUT/'acceptance/sensitivity.json')
    assert acceptance['scope']=='full' and acceptance['evidence_valid'] and controls['verified']
    assert acceptance['protocol']==controls['protocol']==protocol_hash()
    assert all(hashfile(OUT/'analysis'/name)==sha for name,sha in acceptance['sha256'].items())
    files=read(PAPER/'manifest.json')
    assert all(hashfile(PAPER/name)==sha for name,sha in files.items())
    for folder,name in [(PAPER,'manuscript_zh'),(REPORT,'整改验收')]:
        md=folder/(name+'.md')
        html=folder/(name+'.html')
        html.write_text(html_render(md.read_text(encoding='utf8'),folder),encoding='utf8')
        if folder==PAPER:files[html.name]=hashfile(html)
    (PAPER/'manifest.json').write_text(json.dumps(files,indent=2,ensure_ascii=False),encoding='utf8')
    bundle=REPORT/'五站整改与验收.zip'
    pack=[PAPER/n for n in files]+[PAPER/'manifest.json']
    pack.extend(REPORT/n for n in ['整改验收.md','整改验收.html','criteria.md'])
    pack.extend(OUT.glob('acceptance/*.*'))
    pack.extend(OUT.glob('frontier/*.*'))
    pack.extend(OUT.glob('logs/tests_final.log'))
    pack.append(OUT/'analysis/public_input_audit.csv')
    pack.extend([ROOT/'run_controlled_5dc.ps1',ROOT/'data_processed/alibaba_v2020_24h_mwh.csv'])
    for pat in ['*.py','data_io/*.py','tests/*.py','configs/*.json','rectified_manuscript.md']:
        pack.extend((ROOT/'v70_lcc_v4').glob(pat))
    digests={f.relative_to(ROOT).as_posix():hashfile(f) for f in pack}
    with ZipFile(bundle,'w',compression=ZIP_DEFLATED) as z:
        for name in digests:
            z.write(ROOT/name,name)
        z.writestr('sha256.json',json.dumps(digests,ensure_ascii=False,indent=2))
    with ZipFile(bundle) as z:
        assert z.testzip() is None
        assert all(hashlib.sha256(z.read(n)).hexdigest()==h for n,h in digests.items())
    print('Verified files',len(digests),'bytes',bundle.stat().st_size)

if __name__=='__main__':
    main()
