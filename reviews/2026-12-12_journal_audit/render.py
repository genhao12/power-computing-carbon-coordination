"""Build the offline reader from review.md and the evidence tables."""
from pathlib import Path
import csv,json,re,html
import markdown
from bs4 import BeautifulSoup
H=Path(__file__).resolve().parent
def read(name):
    with (H/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def load(name):return (H/name).read_text(encoding='utf-8-sig')
doc=BeautifulSoup(markdown.markdown(load('review.md'),extensions=['tables','sane_lists']),'html.parser')
title=doc.h1.get_text()
doc.h1.decompose()
nav=[]
for i,heading in enumerate(doc.select('h2,h3')):
    heading['id']='s'+str(i)
    t=heading.get_text().strip()
    if heading.name=='h2':nav.append('<a href="#s%d">%s</a>'%(i,html.escape(t)))
    elif t.startswith('C'):nav.append('<a class="sub" href="#s%d">%s</a>'%(i,['','C1　能量量纲','C2　共址发电替代','C3　物理限制','C4　日前碳信号','C5　学术增量'][int(t[1])]))
    if re.match('[CM][0-9]',t):heading['class']='crit' if t[0]=='C' else 'major'
for table in doc.select('table'):table.wrap(doc.new_tag('div',attrs={'class':'tablebox','tabindex':'0'}))
for a in doc.select('a'):
    if a.get('href','').startswith('https://'):
        a['rel']='noreferrer'
        a['target']='_blank'
data={}
checks=read('dispatch_checks.csv')
gates=read('service_gates.csv')
daily=read('daily.csv')
for k,pre in [('published',''),('bus8','bus8_'),('three','three_')]:
    def delta(day):
        d={r['arm']:float(r[pre+'spill']) for r in checks if r['case']==day}
        return d['S4']-d['S0']
    data[k]={'regular':delta('regular'),'tight':delta('congested'),
        'days':[[r['date'][5:],float(r[pre+'spill'])] for r in daily],
        'gates':[r['union'] for r in gates if r['method']==k and r['minimum_saving_MWh']=='1e-06']}
    assert len(data[k]['gates'])==2
reader=r"""<!doctype html>
<html lang="zh-Hans"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>投稿前同行评审 | 五站配对实验</title>
<style>
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:26px}body{--ink:#152f41;--ink2:#3f5564;--line:#d7dfdf;--green:#076d63;--red:#a03b2b;background:#f4f6f6;color:var(--ink);margin:0;font:16px/1.88 "Microsoft YaHei UI","Noto Sans SC",sans-serif;font-variant-numeric:tabular-nums}
main{display:grid;grid-template-columns:242px minmax(0,1fr);max-width:1360px;margin:auto;background:white;min-height:100vh;box-shadow:0 2px 18px #16324b0b}
aside{background:#102e40;color:white;min-width:0}nav{position:sticky;top:0;max-height:100vh;overflow:auto;padding:38px 16px 22px;font-size:14px}
nav b{display:block;letter-spacing:2px;margin:0 12px 18px;font-size:16px}nav .tag{margin:0 12px 20px;color:#98c8c4;font-size:12px;letter-spacing:.6px}
a{color:var(--green);text-underline-offset:4px;text-decoration-color:#b5d1cb}a:hover{text-decoration-color:currentColor}
nav a{display:block;padding:7px 10px;text-decoration:none;color:#eff7fb;border-radius:4px;line-height:1.55}
nav .sub{padding:5px 10px 5px 23px;color:#bdd6de;font-size:13px}nav a:hover,nav a.here{background:#254d5d;color:white}nav hr{border:0;border-top:1px solid #335361;margin:19px 9px}
article{min-width:0;padding:52px clamp(24px,5vw,78px) 80px;overflow-wrap:anywhere}h1{line-height:1.38;font-size:clamp(26px,2.6vw,40px);max-width:24em;letter-spacing:.02em;margin:.5em 0 .8em}
h2{margin:2.3em 0 .8em;padding-top:18px;font-size:25px;border-top:2px solid #23465a;line-height:1.5}
h3{font-size:20px;line-height:1.55;margin:1.85em 0 .7em}h3.crit{color:#893929}h3.major{color:#145858}
p,li{color:var(--ink2)}p{margin:.9em 0}strong{color:var(--ink)}li{margin-bottom:8px}ul{padding-left:22px}
.start{font-size:13px;display:flex;align-items:center;gap:12px;color:var(--green);text-transform:uppercase;letter-spacing:1px;font-weight:700}
.start:before{content:'';width:32px;height:4px;background:var(--green)}article>p:first-of-type{display:none}
article>p:nth-of-type(2){background:#fff6ef;color:#723926;padding:14px 18px;border-left:4px solid #b54b31}article>p:nth-of-type(2) strong{color:#883723}
code{font:90% Consolas,monospace;background:#eef3f5;border-radius:4px;padding:2px 4px;word-break:break-word}
.tablebox{overflow-x:auto;margin:20px 0;border:1px solid var(--line);border-radius:6px}
table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.7}
th,td{border-bottom:1px solid var(--line);text-align:left;vertical-align:top;padding:11px 12px}tr:last-child td{border-bottom:0}th{background:#e6f0f0;color:#204958;white-space:nowrap}tr:nth-child(even) td{background:#f8fafa}td:first-child{min-width:95px;font-weight:600}td[style]{white-space:nowrap}td strong{color:#22495c}
figure{margin:30px 0;border:1px solid #c7d7d9;border-radius:9px;padding:24px;background:linear-gradient(155deg,#f6faf9,#fff)}
figure h2{border:none;margin:0;padding:0;font-size:21px}figure p{font-size:13px;margin:6px 0 14px;line-height:1.65}
.buttons{display:flex;gap:6px;margin:17px 0;flex-wrap:wrap}button{font:inherit;font-size:14px;line-height:1.6;cursor:pointer;border-radius:5px;padding:7px 14px;border:1px solid #b3c7cc;color:#245162;background:#fff}
button[aria-pressed=true]{background:#16495a;border-color:#16495a;color:#fff}button:focus-visible,a:focus-visible{outline:3px solid #db8937;outline-offset:2px}
.vals{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0 8px}
.vals>div{border-left:2px solid #cbddde;padding-left:11px}.vals b{display:block;font:600 clamp(20px,2vw,26px)/1.55 Consolas,monospace;letter-spacing:-.6px}
.vals span,.vals small{display:block;color:#4c646e;font-size:13px;line-height:1.6}.vals small{font-size:12px}
.charthead{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;border-top:1px solid var(--line);padding-top:14px;margin:16px 0 7px;font-size:14px}
#chart{display:grid;grid-template-columns:repeat(50,1fr);height:142px;gap:2px;position:relative;padding:0 1px;background:linear-gradient(#0000 calc(50% - .5px),#96acb2 calc(50% - .5px),#96acb2 calc(50% + .5px),#0000 calc(50% + .5px))}
#chart button{position:relative;margin:0;padding:0;border:0;background:none;min-width:0;border-radius:0}
#chart button:hover,#chart button:focus{outline:1px solid #748d9c;background:#dde9ea77}#chart i{width:100%;left:0;position:absolute}
#chart i.clip{outline:2px solid #284954;outline-offset:-1px}#readout{display:block;text-align:center;background:#edf4f4;padding:4px;margin:6px 0;font-size:14px;color:#244454;border-radius:4px}
figcaption{font-size:13px;color:#465f68;margin-top:11px}label{font-size:13px;cursor:pointer}input{accent-color:#076d63}#down{color:var(--green)}#up{color:var(--red)}
@media(max-width:980px){main{display:block}nav{position:relative;max-height:none;padding:10px;display:flex;white-space:nowrap;overflow-x:auto}nav a{flex-shrink:0;font-size:13px}nav .sub,nav b,nav hr,nav .tag{display:none}article{padding-top:29px}}
@media(max-width:680px){body{font-size:15px}article{padding:24px 17px 42px}figure{padding:14px}.vals{grid-template-columns:repeat(2,minmax(0,1fr))}#chart{gap:1px}table{min-width:560px}h2{font-size:22px}h3{font-size:18px}.start{font-size:12px}button{font-size:13px;padding:6px 9px}}
@media print{body{font-size:10pt;background:white;color:black}aside,.buttons,label{display:none}main{display:block;box-shadow:none}article{padding:0}h2,h3{break-after:avoid}h2{font-size:15pt}h3{font-size:12pt}table{font-size:8pt;min-width:0}.tablebox{overflow:visible}tr,figure{break-inside:avoid}th,td{padding:5px}a{text-decoration:none;color:inherit}*{print-color-adjust:exact}}
h1{text-wrap:balance}#chart button{touch-action:manipulation}
</style></head>
<body><main><aside><nav aria-label="审查目录"><b>投稿前同行评审</b><div class="tag">IEEE 14 / 39　·　五站研究</div><a href="#top">结论与交互复核</a>@@NAV@@<hr><a href="review.md">Markdown 原文 ↗</a><a href="README.md">复算说明 ↗</a><a href="dispatch_checks.csv">逐方案核算表 ↗</a></nav></aside>
<article id="top"><div class="start">2026.12.12　 /　电力系统与综合能源</div><h1>@@TITLE@@</h1>@@BODY@@</article></main>
<script>
const data=@@DATA@@;
const by=id=>document.getElementById(id);
let mode="published",selected=0;
function fmt(v,d=3){return (v>1e-6?"+":"")+(Math.abs(v)<=1e-6?0:v).toFixed(d).replace("-","−")}
function read(i){selected=i;const [d,x]=data[mode].days[i];by("readout").textContent="2023-"+d+"　S4 − S0　"+fmt(x,6)+" MWh"}
function draw(){
  const x=data[mode],arr=x.days.map(y=>y[1]),small=by("small").checked,max=small?1:40;
  document.querySelectorAll(".buttons button").forEach(el=>el.setAttribute("aria-pressed",String(el.dataset.k===mode)));
  by("reg").textContent=fmt(x.regular, Math.abs(x.regular)<0.001?6:3);
  by("tight").textContent=fmt(x.tight);
  by("mean").textContent=fmt(arr.reduce((a,b)=>a+b,0)/arr.length);
  by("gate").textContent=x.gates.join(" / ");
  const down=arr.filter(y=>y< -1e-6).length,up=arr.filter(y=>y>1e-6).length;
  by("down").textContent="减少 "+down+" 天";by("up").textContent="增加 "+up+" 天";by("tie").textContent="持平 "+(50-down-up)+" 天";
  const chart=by("chart");chart.replaceChildren();
  x.days.forEach(([d,v],i)=>{
    const b=document.createElement("button"),a=document.createElement("i"),tie=Math.abs(v)<=1e-6;
    b.type="button";b.title="2023-"+d+"　"+fmt(v,6)+" MWh";b.setAttribute("aria-label",b.title);
    a.style.background=tie?"#829aa4":v<0?"#0b796d":"#b74930";
    a.style.height=tie?"2px":Math.max(2,Math.min(69,Math.abs(v)*69/max))+"px";
    a.style[v>0&&!tie?"bottom":"top"]="50%";if(Math.abs(v)>max)a.className="clip";
    b.appendChild(a);["focus","mouseenter","click"].forEach(e=>b.addEventListener(e,()=>read(i)));chart.appendChild(b);
  });
  by("range").textContent=small?"纵轴 ±1 MWh，描边表示超范围。":"纵轴 ±40 MWh。";
  read(selected);
}
document.querySelectorAll(".buttons button").forEach(b=>b.addEventListener("click",()=>{mode=b.dataset.k;draw()}));
by("small").addEventListener("change",draw);selected=data[mode].days.findIndex(x=>x[0]==="05-22");draw();
if("IntersectionObserver" in window){const ob=new IntersectionObserver(entries=>{entries.forEach(e=>{if(e.isIntersecting){document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("here",a.hash==="#"+e.target.id))}})},{rootMargin:"0px 0px -70% 0px"});document.querySelectorAll("article h2[id],article h3.crit").forEach(h=>ob.observe(h))}
</script></body></html>"""
panel="""<figure aria-label="反事实检验"><h2>固定算力轨迹，发电规则如何改变比较结果？</h2>
<p>切换规则，比较 S4 相对 S0 的弃电变化。两组始终使用相同处理，负值表示 S4 少弃电。</p>
<div class="buttons" role="group" aria-label="发电规则"><button data-k="published" aria-pressed="true">原执行结果</button><button data-k="bus8" aria-pressed="false">仅母线 8 替代</button><button data-k="three" aria-pressed="false">母线 3、6、8 替代</button></div>
<div class="vals" aria-live="polite"><div><span>合成常规日</span><b id="reg">−3.069</b><small>MWh</small></div><div><span>合成收紧日</span><b id="tight">−2.987</b><small>MWh</small></div><div><span>气象日均值</span><b id="mean">−0.252</b><small>MWh / 日</small></div><div><span>达标天数</span><b id="gate">27 / 13</b><small>不限等待 / 限 1 h</small></div></div>
<div class="charthead"><span>50 个气象日　<b id="down"></b> · <b id="up"></b> · <b id="tie"></b></span><label><input type="checkbox" id="small"> 放大零点附近</label></div>
<div id="chart" aria-label="按日期排序的逐日差值，向上为增加，向下为减少"></div><output id="readout"></output>
<figcaption><span id="range"></span> 按日期从左至右排列，每列一天。悬停、点选或用 Tab 查看原值，极小差异以最小可见高度显示。达标指 S0–S4 中存在成本与排放不增且严格减弃的方案，限时列再要求首次等待 P95 ≤ 1 h。</figcaption>
<figcaption>气象日沿用原稿工作量尺度。两种替代均是固定轨迹的离线诊断，放宽原反馈临时上界，未重新优化或修复无功与初值问题。<a href="daily.csv">逐日数据</a> · <a href="service_gates.csv">门槛明细</a></figcaption></figure>"""
doc.find('h2').insert_before(BeautifulSoup(panel,'html.parser'))
out=reader.replace('@@TITLE@@',html.escape(title)).replace('@@NAV@@',''.join(nav)).replace('@@BODY@@',str(doc)).replace('@@DATA@@',json.dumps(data,ensure_ascii=False))
(H/'review.html').write_text(out,encoding='utf-8')
print(len(out),'characters')

