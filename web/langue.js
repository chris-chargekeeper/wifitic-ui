// Langues : le français est la langue source, chaque phrase _t`…` sert de clé dans langues/xx.json.
const LANGUES={fr:['Français','fr-FR'],en:['English','en-GB'],es:['Español','es-ES'],it:['Italiano','it-IT'],de:['Deutsch','de-DE'],pt:['Português','pt-PT'],ru:['Русский','ru-RU'],zh:['中文','zh-CN'],hi:['हिन्दी','hi-IN-u-nu-latn'],ar:['العربية','ar-u-nu-latn']};
const LANGUE=(()=>{let v=null;try{v=localStorage.getItem('langue')}catch(e){}
 if(LANGUES[v])return v;for(const l of navigator.languages||[navigator.language]){const c=String(l).slice(0,2).toLowerCase();if(LANGUES[c])return c}return 'en'})();
let LOC=LANGUES.fr[1],DICO={phrases:{},noms:{}};
const _t=(s,...v)=>{const cle=typeof s==='string'?s:s.reduce((a,x,i)=>a+`{${i-1}}`+x),nu=cle.trim();return cle.replace(nu,()=>DICO.phrases[nu]||nu).replace(/\{(\d+)\}/g,(m,i)=>i in v?v[i]:m)};
// Noms fixes du programme (postes, pistes) : gardés en français dans les données, traduits à l'affichage.
const nomT=n=>{const p=/^Phase (\d)$/.exec(n);const g=/^G(\d+)$/.exec(n);return p?_t`Phase ${p[1]}`:g?_t`Inconnu ${g[1]}`:DICO.noms[n]||n};
function traduirePage(){const net=x=>x.replace(/\s+/g,' ').trim();
 for(const e of document.body.querySelectorAll('p,li'))if([...e.children].some(c=>/^(B|A)$/.test(c.tagName)))e.innerHTML=_t(net(e.innerHTML));
 const W=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT),L=[];while(W.nextNode())L.push(W.currentNode);
 for(const n of L)if(net(n.data)&&!/^(SCRIPT|STYLE)$/.test(n.parentNode.tagName))n.data=n.data.replace(/\S[\s\S]*\S|\S/,x=>_t(net(x)));
 for(const a of ['aria-label','placeholder'])for(const e of document.querySelectorAll(`[${a}]`))e.setAttribute(a,_t(e.getAttribute(a)))}
// En arabe, un nombre et son unité restent dans l'ordre « 5,0 kWh » au milieu d'une phrase lue de droite à gauche.
function garderNombres(){const M=/(?:≈ ?)?[+−▲▼]?[+−\s]{0,2}[\d.,]*\d\s?(?:[kM]?Wh|kVA|VA|W|°C|%|€|h|min)(?![A-Za-z])/g,isole=n=>{if(n.parentNode?.closest?.('svg,textarea,option')||n.data.includes('\u2066'))return;const t=n.data.replace(/\u200f/g,'').replace(M,x=>/^\s*/.exec(x)[0]+'\u2066'+x.trim()+'\u2069');if(t!==n.data)n.data=t},
 tout=e=>{if(e.nodeType===3)return isole(e);if(e.nodeType!==1)return;const W=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);while(W.nextNode())isole(W.currentNode)};
 tout(document.body);new MutationObserver(L=>L.forEach(m=>m.type==='characterData'?isole(m.target):m.addedNodes.forEach(tout))).observe(document.body,{childList:true,characterData:true,subtree:true})}
document.documentElement.classList.add('attend');
document.addEventListener('DOMContentLoaded',async()=>{const H=document.documentElement;
 if(LANGUE!=='fr')try{const r=await fetch(`langues/${LANGUE}.json`);if(!r.ok)throw 0;DICO=await r.json();LOC=LANGUES[LANGUE][1];H.lang=LANGUE;H.dir=LANGUE==='ar'?'rtl':'ltr';traduirePage();if(H.dir==='rtl')garderNombres()}catch(e){}
 for(const f of (document.body.dataset.scripts||'pictos,guide,foyer,chasse,reperes,capteurs,gains,app').split(',')){const s=document.createElement('script');s.src=f+'.js';s.async=false;document.body.append(s)}
 H.classList.remove('attend')});
