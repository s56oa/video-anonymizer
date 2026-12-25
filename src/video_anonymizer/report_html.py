import json

from .i18n import for_page

TEMPLATE = r"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__STEM__</title>
<style>
:root{--bg:#fff;--fg:#1b1b1b;--mut:#666;--card:#f4f4f5;--bd:#d8d8dc;--ok:#1a7f37;--bad:#c62828;--face:#d32f2f;--plate:#b58900}
@media (prefers-color-scheme:dark){:root{--bg:#161618;--fg:#ececec;--mut:#9a9aa0;--card:#232326;--bd:#38383d;--ok:#4cc26a;--bad:#ff6b6b;--face:#ff6b6b;--plate:#f2c94c}}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--bd);padding:10px 16px;z-index:5}
h1{font-size:16px;margin:0 0 6px}.warn{color:var(--bad);font-weight:600}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
select,button{font:inherit;padding:4px 8px;border:1px solid var(--bd);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
main{padding:12px 16px;display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px}
.card{background:var(--card);border:2px solid var(--bd);border-radius:8px;padding:6px}
.card.true{border-color:var(--ok)}.card.false{border-color:var(--bad)}
.card img{width:100%;height:130px;object-fit:contain;background:#000;border-radius:4px;image-rendering:pixelated}
.drop{color:var(--bad);font-weight:600}.cand{color:var(--plate);font-weight:600}.card.iscand{border-style:dashed}.meta{font-size:12px;color:var(--mut);margin:4px 0}.k-face{color:var(--face);font-weight:600}.k-plate{color:var(--plate);font-weight:600}
.btns{display:flex;gap:6px}.btns button{flex:1}.btns .t.on{background:var(--ok);color:#fff}.btns .f.on{background:var(--bad);color:#fff}
details{padding:0 16px 16px}summary{cursor:pointer;font-weight:600;margin:8px 0}
.prev{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:8px}.prev img{width:100%}
</style></head><body>
<header><h1><span data-i18n="r.title"></span>: __STEM__</h1>
<div class="warn" data-i18n="r.warn"></div>
<div class="bar">
<label><span data-i18n="r.kind"></span> <select id="fk"><option value="" data-i18n="r.all"></option><option value="face" data-i18n="r.faces"></option><option value="plate" data-i18n="r.plates"></option></select></label>
<label><span data-i18n="r.cards"></span> <select id="fc"><option value="" data-i18n="r.all"></option><option value="no" data-i18n="r.hidden"></option><option value="yes" data-i18n="r.cands"></option></select></label>
<label><span data-i18n="r.state"></span> <select id="fs"><option value="" data-i18n="r.all"></option><option value="none" data-i18n="r.none"></option><option value="true" data-i18n="r.is_right"></option><option value="false" data-i18n="r.is_wrong"></option></select></label>
<label><span data-i18n="r.sort"></span> <select id="so"><option value="asc" data-i18n="r.asc"></option><option value="desc" data-i18n="r.desc"></option><option value="t" data-i18n="r.time"></option></select></label>
<button id="exp" data-i18n="r.export"></button><button id="clr" data-i18n="r.clear"></button>
<select id="lang"></select>
<span id="cnt"></span></div></header>
<main id="grid"></main>
<details><summary data-i18n="r.previews"></summary><div class="prev" id="prev"></div></details>
<script>
const LANGS=__I18N__, LK='va-language'; let LANG=(navigator.languages||[navigator.language]).map(x=>x.split('-')[0]).find(x=>x in LANGS)||'en';
try{const x=localStorage.getItem(LK);if(x in LANGS)LANG=x}catch(e){}
const say=(k,v={})=>LANGS[LANG]['r.'+k].replace(/\{(\w+)\}/g,(m,x)=>x in v?v[x]:m);
const CARDS=__CARDS__, PREV=__PREV__, STEM=__STEMJSON__, TOTAL=__TOTAL__;
const SK='va-labels:'+STEM; let L={};
try{L=JSON.parse(localStorage.getItem(SK)||'{}')}catch(e){}
const save=()=>{try{localStorage.setItem(SK,JSON.stringify(L))}catch(e){}};
const $=id=>document.getElementById(id);
function render(){
  const fk=$('fk').value, fs=$('fs').value, so=$('so').value, fc=$('fc').value;
  let c=CARDS.filter(x=>(!fk||x.kind===fk)&&(!fc||(fc==='yes')===!!x.cand)&&(!fs||(fs==='none'?!L[x.key]:L[x.key]===fs)));
  c.sort((a,b)=>so==='asc'?a.conf-b.conf:so==='desc'?b.conf-a.conf:a.t-b.t);
  $('grid').innerHTML=c.map(x=>`<div class="card ${L[x.key]||''} ${x.cand?'iscand':''}" data-k="${x.key}">
   <img src="${x.img}" alt=""><div class="meta"><span class="k-${x.kind}">${say(x.kind)}</span> #${x.id} · ${say('camera',{n:x.stream})}<br>${say('facts',{conf:x.conf,detected:x.detected,held:x.held,t:x.t})}${x.drop?'<br><span class="drop">'+say('dropped')+'</span>':''}${x.cand?'<br><span class="cand">'+say('cand_'+x.kind)+'</span>':''}</div>
   <div class="btns"><button class="t ${L[x.key]==='true'?'on':''}" data-v="true">${say('right')}</button><button class="f ${L[x.key]==='false'?'on':''}" data-v="false">${say('wrong')}</button></div></div>`).join('');
  const n=Object.keys(L).length, bad=Object.values(L).filter(v=>v==='false').length;
  $('cnt').textContent=say('counts',{shown:c.length,cards:CARDS.length,total:TOTAL,n,bad});
}
$('grid').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const k=b.closest('.card').dataset.k;
  L[k]=L[k]===b.dataset.v?undefined:b.dataset.v; if(!L[k])delete L[k]; save(); render();});
['fk','fc','fs','so'].forEach(i=>$(i).onchange=render);
$('clr').onclick=()=>{if(confirm(say('ask_clear'))){L={};save();render();}};
$('exp').onclick=()=>{const blob=new Blob([JSON.stringify({video:STEM,labels:L},null,1)],{type:'application/json'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=STEM+'_labels.json';a.click();};
$('prev').innerHTML=PREV.map(p=>`<a href="${p}" target="_blank"><img loading="lazy" src="${p}" alt="${p}"></a>`).join('');
function translate(){document.documentElement.lang=LANG;for(const e of document.querySelectorAll('[data-i18n]'))e.textContent=say(e.dataset.i18n.slice(2));render()}
for(const c in LANGS)$('lang').add(new Option(LANGS[c]._name,c));$('lang').value=LANG;
$('lang').onchange=()=>{LANG=$('lang').value;try{localStorage.setItem(LK,LANG)}catch(e){}translate()};
translate();
</script></body></html>"""


def render_html(stem: str, cards: list[dict], previews: list[str], total: int) -> str:
    def js(o):  # safe inside <script>
        return json.dumps(o).replace("</", "<\\/")

    return (TEMPLATE.replace("__I18N__", for_page("r.")).replace("__STEMJSON__", js(stem)).replace("__STEM__", stem.replace("<", "&lt;"))
            .replace("__CARDS__", js(cards)).replace("__PREV__", js(previews)).replace("__TOTAL__", str(total)))
