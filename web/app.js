const $=i=>document.getElementById(i), tous=(q,e=document)=>e.querySelectorAll(q), presse=(id,v)=>tous('button',$(id)).forEach(b=>b.setAttribute('aria-pressed',b.dataset.v===v)), S=['--s1','--s2','--s3'];
const FOND='Consommation permanente',RESTE='Non identifié',PETITS='Petits appareils',VOITURE='Voiture',APP='Appareils de la maison';
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const RECUL=8;    // jours de mesures avant de parler d'un coût par mois
const DP=LANGUE==='fr'?' : ':': ', Q=LANGUE==='fr'?' ?':'?', X=n=>esc(nomT(n)), brut=v=>v===nomT('Maison')?'Maison':v, nb=(x,n=1)=>Number(x).toLocaleString(LOC,{minimumFractionDigits:n,maximumFractionDigits:n});
const va=x=>x>=1000?nb(x/1000)+' kVA':Math.round(x)+' VA';
// Énergie : une unité adaptée à la valeur, ou à la plus grande du graphique ou du tableau (m).
const ech=m=>{m=Math.abs(m);return m>=9999.5?[1e3,'MWh']:m>0&&m<.9995?[1e-3,'Wh']:[1,'kWh']};
const enN=(x,n=1,m=x)=>{const k=ech(m)[0];return nb(x/k,k===1?n:k===1e3?1:0)}, en=(x,n=1,m=x)=>enN(x,n,m)+' '+ech(m)[1];
const duree=s=>s<5400?Math.round(s/60)+' min':nb(s/3600)+' h';
const TZ={timeZone:'Europe/Paris'}, hm=t=>new Date(t*1000).toLocaleTimeString(LOC,{...TZ,hour:'2-digit',minute:'2-digit'});
const jj=j=>new Date(j+'T12:00').toLocaleDateString(LOC,{day:'2-digit',month:'2-digit'});
const eur=(x,n=0)=>Number(x).toLocaleString(LOC,{style:'currency',currency:'EUR',minimumFractionDigits:n,maximumFractionDigits:n});
let etat=null, rendu=null, couches=[], vue='tableaux', dernier=null, jour=null, demandeJour=0, demandeEtat=0;
async function api(u,o){let r;try{r=await fetch(u,{...o,headers:{...o?.headers,'X-Langue':LANGUE}})}catch(e){throw new Error(_t`« Ma conso » ne répond plus. Vérifie qu'elle est bien lancée, puis réessaie.`)}
 if(r.status===401)location.href='connexion';if(!r.ok)throw new Error((await r.text())||r.status);return r.json()}
function bulle(e,txt){const b=$('bulle');if(!txt){b.style.display='none';tous('.heures .vise').forEach(r=>r.classList.remove('vise'));return}b.textContent=txt;b.style.left='0';b.style.display='block';
 b.style.left=Math.max(8,Math.min(e.clientX+14,innerWidth-b.offsetWidth-8))+'px';b.style.top=Math.max(8,e.clientY-b.offsetHeight-18)+'px'}
const survol=(el,txt)=>{el.onpointermove=el.onpointerdown=e=>bulle(e,typeof txt==='function'?txt(e):txt);el.onpointerleave=e=>{if(e.pointerType==='mouse')bulle()}};
addEventListener('scroll',()=>bulle(),{passive:true});document.addEventListener('pointerdown',e=>{if(!e.target.closest('svg.graphe,svg.heures,[data-mois]'))bulle()});
// Un tableau large devient une pile de fiches sur téléphone : chaque case porte le nom de sa colonne.
const fiches=t=>{const h=[...t.rows[0]?.cells||[]].map(c=>c.textContent);t.classList.add('fiches');for(const l of [...t.rows].slice(1))[...l.cells].forEach((c,i)=>c.dataset.l=h[i]||'')};
const graphe=(W,H,nom,d,role='img')=>`<svg class="graphe" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="${role}" aria-label="${nom}">${d}</svg>`;
const grille=(m,y,x0,W,f)=>echelle(m).map(v=>`<line x1="${x0}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="var(--l)"/><text x="${x0-7}" y="${y(v)+4}" text-anchor="end">${f(v)}</text>`).join('');
const barreV=(x,y,w,h,c,plus='')=>{const q=Math.min(7,w/2,h);return h<.5?'':`<path d="M${x} ${y+h}V${y+q}q0 ${-q} ${q} ${-q}H${x+w-q}q${q} 0 ${q} ${q}V${y+h}z" fill="var(${c})" ${plus}/>`};
function echelle(max){const b=max/4||1,p=10**Math.floor(Math.log10(b));const k=[1,2,2.5,5,10].find(k=>p*k>=b)*p,o=[];for(let v=0;v<=max;v+=k)o.push(v);return o}

function couleur(n){const i=etat.tableaux.indexOf(n),k=Math.min(3,etat.tableaux.length);
 if(n===RESTE)return '--g';if(i>=0)return '--s'+(Math.min(i,2)+1);
 return '--s'+(k+(n===VOITURE?1:n===FOND?3:2))}

let liaison=null;
function voyant(l){liaison=l;const b=$('voyant'),t=l.titre;b.className='voyant '+l.niveau;b.setAttribute('aria-label',t);if(b.lastChild.textContent!==t)b.lastChild.textContent=t;if($('etatwifi').open&&!guide)detailWifi()}
function detailWifi(){const l=liaison,h=t=>new Date(t*1000).toLocaleString(LOC,{...TZ,day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'}),D=$('etatwifi'),R=[];
 if(l.vu)R.push([_t`Dernier contact`,h(l.vu)]);if(l.recu!=null)R.push([_t`Mesures reçues sur 24 h`,nb(100*l.recu,l.recu<1&&l.recu>.99?1:0)+' %']);if(l.mode)R.push([_t`Mode du Linky`,l.mode]);
 if(l.hote)R.push([_t`Page du boîtier`,`<a href="http://${esc(l.hote)}/" target="_blank" rel="noopener noreferrer" title="${_t`Ouvre la configuration du WifiTIC dans un nouvel onglet`}">${esc(l.hote)}</a>`,1]);
 if(l.copies){const c=l.copies,j=c.date?Math.round((new Date(l.aujourdhui)-new Date(c.date))/864e5):null,ko=j==null||j>1;R.push([_t`Dernière sauvegarde`,`<span class="pt ${ko?'panne':c.meme_disque?'attention':'ok'}"></span> `+(j==null?_t`aucune`:dl(c.date))+(!ko&&c.meme_disque?`<br><span class="n">${_t`sur le même disque que la base`}</span>`:''),1])}
 for(const c of l.capteurs||[])R.push([_t`Capteur ${c.nom}`,`<span class="pt ${c.ok?'ok':'panne'}"></span> `+(c.ok?_t`connecté`:c.vu?_t`muet depuis le `+h(c.vu):_t`jamais vu`),1]);
 D.innerHTML=`<h2><span class="pt ${l.niveau}"></span> ${esc(l.titre)}</h2><p>${esc(l.detail)}</p>${l.conseil?`<p>${_t`<b>À faire :</b> ${esc(l.conseil)}`}</p>`:''}<table>${R.map(([a,b,html])=>`<tr><td>${esc(a)}<td class=r>${html?b:esc(b)}</tr>`).join('')}</table>${l.arret?`<ol class="suite"><li>${_t`Va sur l'ordinateur où « Ma conso » est installée.`}</li><li>${_t`Ouvre son dossier et double-clique sur <b>Ma conso.command</b>.`}</li><li>${_t`Reviens ici : la page se reconnecte toute seule.`}</li></ol>`:''}<div class="actions">${l.arret?`<button class="fort" data-a="essai">${_t`Réessayer`}</button>`:`<button class="${l.niveau==='ok'?'':'fort'}" data-a="guide">${l.niveau==='ok'?_t`Aide et adresse du boîtier`:l.niveau==='absent'?_t`Connecter pas à pas`:_t`Reconnecter pas à pas`}</button>`}${publiee()&&!l.arret?`<button data-a="mqtt">${_t`Réglages MQTT du boîtier`}</button>`:''}<button class="discret" data-a="fermer">${_t`Fermer`}</button></div>`;
 tous('[data-a]',D).forEach(b=>b.onclick=()=>b.dataset.a==='guide'?ouvrirGuide():b.dataset.a==='mqtt'?ouvrirGuide('mqtt'):b.dataset.a==='essai'?direct():D.close())}
// Sans WifiTIC, l'accueil montre ce que l'on sait déjà grâce aux relevés.
let vierge=false;
// Équipements à dessiner : ceux que la maison possède vraiment, une fois connus.
let dessin='';
// Le ciel suit la hauteur du soleil. Les fenêtres éclairées sont une estimation : il fait sombre, ce n'est pas le cœur de la nuit, et la maison consomme plus que ses veilles.
function ambiance(d){const h=new Date(),[H,M]=new Intl.DateTimeFormat('en-GB',{...TZ,hour:'2-digit',minute:'2-digit'}).format(h).split(':').map(Number),t=H+M/60,s=d?.soleil??(t>=8&&t<18?20:-20),f=etat?.fond;
 return {moment:s>4?'jour':s>-6?'crepuscule':'nuit',lumiere:s<=4&&(t>=5.5||t<.5)&&(!f||d?.total==null||d.total>f*1.25+80)}}
// Dessiné : ce que l'on a vu consommer, et ce qui est déclaré dans Maison même au repos.
function dessiner(d){
 const N=etat?[...etat.postes,...etat.groupes].map(x=>x.nom).concat(etat.ranges).map(equipement):[],F=(d?.flux||[]).map(f=>f.genre),a=x=>!etat||N.includes(x),
  o={pac:a('pac'),auto:a('auto'),piscine:a('piscine'),solaire:F.includes('production')||F.includes('reseau'),batterie:F.includes('batterie'),...ambiance(d)},k=JSON.stringify(o);
 if(k!==dessin){dessin=k;$('scene').innerHTML=scene(o);$('scene').closest('.hero').dataset.moment=o.moment}}
async function sansMesure(){if(vierge)return;vierge=true;document.body.classList.add('vierge');tous('.mes').forEach(e=>e.hidden=true);$('choixperiode').hidden=true;
 $('videD').hidden=false;$('videD').innerHTML=picto('prise')+`<h2>${_t`Tes appareils apparaîtront ici`}</h2><p class="n">${_t`Dès que le WifiTIC sera branché, chaque appareil assez puissant sera reconnu avec son coût, ses horaires et son picto.`}</p>`;
 if(!histo)await chargerH();const d=histo?.douze;$('surtitre').textContent=d?.cout?_t`Sur 12 mois, ta maison coûte`:d?_t`Sur 12 mois`:_t`Bienvenue`;$('coutmois').textContent=d?.cout?eur(d.cout):d?en(d.kwh,0):_t`Prêt`;
 $('souscout').textContent=d?_t`${d.cout?_t`${en(d.kwh,0)}, au tarif actuel, abonnement compris. `:''}Relevés jusqu'au ${dl(d.fin)}.`:_t`Ajoute tes relevés dans Réglages, ou branche le WifiTIC.`;$('quand').textContent='';$('jauges').innerHTML='';accueilReleves();
 $('bilan').innerHTML=$('hbilan').innerHTML;$('chiffres').innerHTML=$('hchiffres').innerHTML;const b=document.createElement('button');b.className='fort';b.textContent=d?_t`Voir l'historique`:_t`Ajouter mes relevés`;b.style.marginTop='16px';b.onclick=()=>page(d?'H':'R');$('chiffres').after(b)}
$('etatwifi').addEventListener('close',()=>{guide=null});
$('voyant').onclick=()=>{guide=null;if(liaison){detailWifi();$('etatwifi').showModal()}};
// Ce que le compteur permet encore avant de couper, phase par phase.
const LANCER=[[3500,_t`une plaque de cuisson`],[2600,_t`un four`],[2200,_t`un lave-linge`],[1300,_t`un micro-ondes`]];
const kva=x=>nb(x/1000,x%1000?1:0)+' kVA';
function marge(d){const E=$('marge'),m=d.marge,frais=d.heure-d.ts<120;E.hidden=!m||!frais;if(E.hidden)return;
 const P=m.phases,k=m.permis,mono=P.length===1,i=P.indexOf(Math.max(...P)),t=P[i]/k,niv=x=>x>=1?'trop':x>=.8?'haut':'bon',libre=Math.max(0,k-P[i]),quoi=LANCER.find(x=>libre>=x[0]);
 if(E.dataset.n!==String(P.length)){E.dataset.n=P.length;
  E.innerHTML=`<div class="tete"><h2>${_t`Marge avant coupure`}</h2></div><div class="margev"><p class="verdict" id="verdict" role="status"></p><div class="cadrans">${P.map((_,j)=>`<figure class="cadran"><div><svg viewBox="0 0 120 104" aria-hidden="true"><path class="fondc" pathLength="100" d="M24.600 95.400A50 50 0 1 1 95.400 95.400"/><path class="plein" pathLength="100" d="M24.600 95.400A50 50 0 1 1 95.400 95.400"/></svg><b></b></div><figcaption><strong>${mono?_t`Toute la maison`:_t`Phase ${j+1}`}</strong><span></span></figcaption></figure>`).join('')}</div></div><details><summary>${_t`Comment ça marche ?`}</summary><p>${mono?_t`Ton abonnement permet ${kva(k)} en même temps. Au-delà, le compteur peut couper le courant.`:_t`Ton abonnement de ${kva(k*P.length)} est partagé en ${P.length} lignes de ${kva(k)}, les phases. Si une seule déborde, le compteur peut couper, même quand les autres sont presque vides.`}</p><p id="record"></p></details>`}
 tous('.cadran',E).forEach((c,j)=>{const x=P[j]/k;c.className='cadran '+niv(x);c.querySelector('.plein').style.strokeDasharray=`${Math.min(100,100*x)} 100`;c.querySelector('b').textContent=nb(100*x,0)+' %';c.querySelector('figcaption span').textContent=(d.exact===false?'≈ ':'')+_t`${va(d.exact===false?Math.round(P[j]/10)*10:P[j])} sur ${kva(k)}`.replace(/ (?=k?VA)/g,'\u00a0')});
 const V=$('verdict'),n=niv(t);V.className='verdict '+n;
 V.innerHTML=(n==='trop'?`<b><i aria-hidden="true">!</i>${_t`Attention, le compteur peut couper`}</b><span>${mono?_t`Arrête un gros appareil.`:_t`La phase ${i+1} déborde. Arrête un gros appareil.`}</span>`:
  `<b><i aria-hidden="true">${n==='bon'?'✓':'!'}</i>${n==='bon'?_t`Tout va bien`:_t`Presque plein`}</b><span>${mono?_t`Il reste ${va(libre)}.`:_t`Il reste ${va(libre)} sur la phase la plus chargée.`} ${quoi?_t`De quoi lancer ${quoi[1]}.`:_t`Attends avant de lancer un gros appareil.`}</span>`);
 const r=etat?.pointe,R=$('record');if(r){const x=r.phases.map(p=>p/k),j=x.indexOf(Math.max(...x)),q=new Date(r.ts*1000).toLocaleString(LOC,{...TZ,day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'}),autres=x.filter((_,h)=>h!==j);
  R.innerHTML=(mono?_t`Record de la période affichée : ${nb(100*x[j],0)} %, le ${q}.`:_t`Record de la période affichée : ${nb(100*x[j],0)} % sur la phase ${j+1}, le ${q}.`)+(!mono&&x[j]>=.8&&Math.max(...autres)<x[j]/2?' '+_t`Les autres phases étaient bien plus libres : un électricien peut mieux répartir tes circuits.`:'')}}
// Ce qui tourne à l'instant, et toute utilisation passée : chacune peut être corrigée d'un geste.
// Repère de phase : trois points aux couleurs des phases, pleins pour celles que l'appareil utilise. Rien à dire en monophasé.
const multi=()=>(etat?.nb||3)>1,badgeP=p=>{if(!multi())return '';const L=p.split('+');
 return `<span class="phases">${[1,2,3].map(i=>`<i ${L.includes(''+i)?`style="background:var(${S[i-1]})"`:''}></i>`).join('')}<span>${L.length>2?_t`Triphasé`:L.length>1?_t`Phases ${L.join(', ')}`:_t`Monophasé, phase ${p}`}</span></span>`};
const phasesU=p=>p.length>1?_t`phases ${p.replaceAll('+',', ')}`:_t`phase ${p}`;
const quandU=t=>new Date(t*1000).toLocaleString(LOC,{...TZ,weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const heureU=t=>new Date(t*1000).toLocaleTimeString(LOC,{...TZ,hour:'2-digit',minute:'2-digit'});
const nomU=u=>u.connu?u.doute?_t`${X(u.nom)} ou ${X(u.doute)} ?`:X(u.nom):petitU(u)?_t`Petit appareil`:_t`Appareil inconnu`;
// Un petit appareil ne se devine pas : trop d'autres ont la même trace. Son nom reste possible, sur sa fiche.
const petitU=u=>{if(u.connu)return false;const g=u.nom&&etat?.groupes.find(g=>g.nom===u.nom&&!g.connu);return g?g.petit:u.phases.length===1&&u.kwh<1};
// Rang des actions, partout : la question d'abord s'il y en a une, sinon « Détail » ; corriger est une exception, discrète et dans la fiche.
const boutonU=(u,cle)=>`<button type="button" class="${u.connu&&!u.doute?'discret':'fort'}" data-u="${cle}" aria-label="${esc((u.connu&&!u.doute?_t`Ce n'est pas lui`:_t`C'est quoi ?`)+' '+nomT(u.nom))}">${u.connu&&!u.doute?_t`Ce n'est pas lui`:_t`C'est quoi ?`}</button>`;
// Ce que l'application propose pour un inconnu : l'appareil déjà déclaré de ce type s'il existe, sinon le nom du type.
const typeU=n=>{const t=typePicto(n);return t==='voiture'?'borne':t},phasesV=v=>{const m=Math.max(...v);return v.map((p,i)=>p>=.25*m?i+1:0).filter(Boolean).join('+')};
function choixU(u){const ici_=l=>u.tableau?l===u.tableau:!etat.tableaux.includes(l),K=[...etat.groupes.filter(g=>g.connu),...etat.absents],noms=new Set(K.map(g=>g.nom)),n=u.phases.split('+').length;
 const bons=K.filter(g=>ici_(g.lieu)),libres=etat.ranges.filter(n=>!noms.has(n)&&(!etat.places[n]||ici_(etat.places[n]))),tous_=[...new Set([...bons.map(g=>g.nom),...libres])].filter(n=>n!==u.nom);
 // Un appareil d'une seule phase ne peut pas être ce triphasé : il reste dans la liste, sans être mis en avant.
 const types={};for(const [t,p] of Object.entries(etat.types))(types[typeU(t)]??=new Set()),p.forEach(x=>types[typeU(t)].add(x));
 const possible=x=>{const g=bons.find(g=>g.nom===x);return g?phasesV(g.v)===u.phases:types[typeU(x)]?types[typeU(x)].has(n):n===1};
 const pistes=u.connu?[]:(u.pistes?.length?u.pistes:etat.groupes.find(g=>g.nom===u.nom&&!g.connu)?.pistes||[]).filter(p=>etat.types[p]||!/ ou |,/.test(p));
 // Bouilloire et machine à café partagent un dessin sans être le même appareil : là, seul le nom compte.
 const T_=Object.keys(etat.types),seul=p=>T_.filter(t=>typeU(t)===typeU(p)).length<2,memeN=(x,p)=>[p,nomT(p)].some(y=>y.toLowerCase()===x.toLowerCase());
 // Ce que l'on vient d'écarter pour cette utilisation ne se repropose pas.
 const non=etat.corrections.filter(k=>k.tableau===u.tableau&&k.debut>=u.debut-60&&k.debut<=u.fin).flatMap(k=>k.refus);
 const recos=[...new Set(pistes.filter(p=>!non.some(x=>seul(p)?typeU(x)===typeU(p):memeN(x,p))).map(p=>tous_.find(x=>(seul(p)?typeU(x)===typeU(p):memeN(x,p))&&possible(x))||(s=>s[0].toUpperCase()+s.slice(1))(nomT(p))))];
 // Tout le catalogue reste au choix, même ce qui n'est pas encore déclaré dans Maison.
 const catalogue=T_.filter(t=>etat.types[t].includes(n)&&![...K.map(g=>g.nom),...etat.ranges,...recos].some(x=>seul(t)?typeU(x)===typeU(t):memeN(x,t))).map(t=>(s=>s[0].toUpperCase()+s.slice(1))(nomT(t))).sort((a,b)=>a.localeCompare(b));
 return {K,catalogue,recos,autres:tous_.filter(x=>!recos.includes(x)&&possible(x)),loin:tous_.filter(x=>!recos.includes(x)&&!possible(x))}}
const poserU=(u,nom)=>envoyer('api/corriger',{tableau:u.tableau,debut:u.debut,appareil:u.connu?u.nom:'',nom});
let marcheU=[];
// La même carte sur l'accueil et dans Appareils.
let vuM='';
function enMarche(d){const L=d.marche||[],vide=!d.marche||d.heure-d.ts>120;tous('.enmarche').forEach(E=>E.hidden=vide);if(vide)return;marcheU=L;
 const h=L.map((u,i)=>{const petit=petitU(u),p=etat&&!u.connu&&!petit?choixU(u).recos[0]:null;return `<div class="usage clic ${u.connu?'':'inconnu'}">${picto(p||(petit?PETITS:u.nom),u.connu||!!p||petit)}<span><b><button type="button" class="ouvrir" data-voir="${i}">${p?_t`Peut-être : ${X(p)}`:nomU(u)}</button></b><span class="n">${_t`Depuis ${heureU(u.debut)}, ${duree(Math.max(60,d.ts-u.debut)).replace(' ','\u00a0')}`}<br>${va(u.va)}${u.tableau?', '+X(u.tableau):''}</span>${badgeP(u.phases)}</span><span class="ouinon">${p?`<button type="button" class="fort" data-oui="${i}" data-n="${esc(p)}">${_t`Oui, c'est ça`}</button>`:petit||u.connu&&!u.doute?'':boutonU(u,i)}<button type="button" data-voir="${i}">${_t`Détail`}</button></span></div>`}).join('')||`<p class="n">${_t`Aucun gros appareil repéré en ce moment. Les petits restent comptés dans le total.`}</p>`;
 if(vuM!==h){vuM=h;tous('.encours').forEach(E=>E.innerHTML=h)}}
tous('.encours').forEach(E=>E.onclick=async e=>{const b=e.target.closest('[data-u]'),o=e.target.closest('[data-oui]'),f=e.target.closest('[data-voir]');if(f){const u=marcheU[f.dataset.voir];return ouvrirF({nom:u.nom,u})}if(b)return quoiU(marcheU[b.dataset.u]);if(!o)return;
 const u=marcheU[o.dataset.oui];tous('.encours button').forEach(x=>x.disabled=true);o.textContent=_t`Calcul…`;
 try{await poserU(u,o.dataset.n);await charger()}catch(x){alert(_t`Non enregistré : `+x.message)}vuM=''});
// « C'était quoi ? » : un choix en un geste, sinon une liste, sinon on ne sait pas.
async function quoiU(u,g=null){if(!u)return;const D=$('saisie');if(!etat)try{etat=await api('api/etat?'+qp())}catch(e){return}
 const G=u.connu?null:[g,...etat.groupes].find(x=>x&&!x.connu&&x.nom===u.nom&&enseignables(x).length);
 const {K,recos,autres,loin,catalogue}=choixU(u),reco=u.doute||petitU(u)?null:recos[0],vite=u.doute?[u.nom,u.doute]:[...recos,...autres].filter(n=>n!==reco).slice(0,6),reste=[...recos,...autres,...loin,...catalogue].filter(n=>n!==reco&&!vite.includes(n));
 D.innerHTML=`<div class="tetea">${picto(u.nom,u.connu,'geant')}<div><h2>${u.connu&&!u.doute?_t`Si ce n'est pas « ${X(u.nom)} », c'est quoi ?`:u.en_cours?_t`C'est quoi ?`:_t`C'était quoi ?`}</h2><p class="n">${quandU(u.debut)}, ${u.en_cours?_t`toujours en marche`:duree(u.fin-u.debut)}<br>${va(u.va)}</p>${badgeP(u.phases)}</div></div>
 ${reco?`<button type="button" class="reco" data-n="${esc(reco)}">${picto(reco,true)}<span><span class="n">${_t`Le plus probable`}</span><b>${X(reco)}</b></span><span class="ok">${_t`Oui, c'est ça`}</span></button>${G?`<button type="button" class="lien pasca" id="pasca">${_t`Ce n'est pas ça ?`}</button>`:''}`:''}
 ${vite.length?`${reco?`<p class="n sinon">${_t`Sinon, choisis :`}</p>`:''}<div class="choixu">${vite.map(n=>`<button type="button" data-n="${esc(n)}">${picto(n,true)}<span>${X(n)}</span></button>`).join('')}</div>`:''}
 <form style="display:block">${reste.length?menu('nom',reco||vite.length?_t`Un autre appareil`:_t`Quel appareil ?`,reste):`<label>${reco||vite.length?_t`Un autre appareil`:_t`Quel appareil ?`}<input name="nom" maxlength="40" autocomplete="off" placeholder="${_t`Nom`}"></label>`}<p class="n" role="alert"></p><div class="actions"><button class="fort">${_t`Enregistrer`}</button>${u.connu&&!u.doute?`<button type="button" id="saispas">${_t`Je ne sais pas`}</button>`:''}<button type="button" class="fermer">${_t`Annuler`}</button></div></form>
 ${u.connu&&!u.doute?`<p class="n">${_t`Cette utilisation ne sera plus comptée pour ${X(u.nom)}, et l'application en tiendra compte pour les suivantes. Tu pourras annuler dans Appareils.`}</p><button type="button" class="lien" id="retest">${_t`Refaire le test de ${X(u.nom)}`}</button>`:`<div class="plusu"><h3>${_t`Pas sûr de ce que c'est ?`}</h3><p class="n">${_t`Allume puis éteins l'appareil : en deux minutes, tu sais si c'est bien lui.`}</p><button type="button" id="testeru">${_t`Lancer l'identification`}</button></div>`}`;
 const F=D.querySelector('form'),dire=t=>D.querySelector('[role=alert]').textContent=t,bs=()=>tous('button',D);
 // Depuis la fiche d'un inconnu, la réponse vaut pour toutes ses utilisations ; ailleurs, pour celle que l'on montre.
 const tout=nom=>{const k=K.find(x=>x.nom.toLowerCase()===nom.toLowerCase());return k?envoyer('api/fusionner',{v:g.v,variable:g.variable,tableau:g.tableau,avec:k.nom}):envoyer('api/nommer',{ancien:null,v:g.v,variable:g.variable,nom,tableau:g.tableau||g.lieu})};
 const poser=async nom=>{bs().forEach(b=>b.disabled=true);dire(_t`Calcul…`);try{await(g?tout(nom):poserU(u,nom));D.close();await apresF(nom||u.nom,nom?u:null);return true}catch(e){bs().forEach(b=>b.disabled=false);dire(_t`Non enregistré : `+e.message)}};
 tous('[data-n]',D).forEach(b=>b.onclick=()=>poser(b.dataset.n));D.querySelector('.fermer').onclick=()=>D.close();
 F.onsubmit=e=>{e.preventDefault();const n=brut(F.nom.value.trim());n?poser(n):dire(_t`Choisis un appareil dans la liste.`)};
 if($('testeru'))$('testeru').onclick=()=>{D.close();assistant()};if($('pasca'))$('pasca').onclick=()=>ecarter(G);
 if($('saispas'))$('saispas').onclick=()=>poser('');
 if($('retest'))$('retest').onclick=async()=>{const lieu=K.find(g=>g.nom===u.nom)?.lieu;if(await poser(''))assistant({nom:u.nom,lieu})};
 D.showModal()}
// Ce que l'utilisateur sait de sa maison : une réponse écarte la suggestion partout où elle est impossible.
const enseignables=g=>g.connu?[]:g.pistes.filter(p=>etat.types[p]);
const memoire=async(d,D)=>{try{await envoyer('api/savoir',d);D?.close();await apresF()}catch(e){D?D.querySelector('[role=alert]').textContent=e.message:alert(e.message)}};
function ecarter(g,p){const D=$('saisie'),P=enseignables(g);p=p||P[0];const n=g.phases.split('+').length,autre=n===1?3:n===3?1:0,ph=multi()&&etat.types[p].includes(autre);
 D.innerHTML=`<h2>${_t`Pourquoi ce n'est pas ça ?`}</h2>${P.length>1?`<div class="puces">${P.map(x=>`<button type="button" data-p="${esc(x)}" aria-pressed="${x===p}">${X(x)}</button>`).join('')}</div>`:`<p class="n" style="margin-bottom:14px"><b>${X(p)}</b></p>`}
 <div class="listeu">${ph?`<button type="button" data-r="${autre}"><span><b>${autre===3?_t`Chez moi, c'est du triphasé`:_t`Chez moi, c'est du monophasé`}</b><span class="n">${autre===3?_t`Ne plus le proposer pour un appareil monophasé.`:_t`Ne plus le proposer pour un appareil triphasé.`}</span></span></button>`:''}
 <button type="button" data-r="absent"><span><b>${_t`Je n'en ai pas`}</b><span class="n">${_t`Ne plus jamais le proposer.`}</span></span></button>
 <button type="button" data-r="pas"><span><b>${_t`J'en ai, mais ce n'est pas celui-ci`}</b><span class="n">${_t`Ne plus le proposer pour ce signal.`}</span></span></button></div>
 <p class="n" role="alert"></p><div class="actions"><button type="button" class="fermer">${_t`Annuler`}</button></div>`;
 D.querySelector('.fermer').onclick=()=>D.close();tous('[data-p]',D).forEach(b=>b.onclick=()=>ecarter(g,b.dataset.p));
 tous('[data-r]',D).forEach(b=>b.onclick=()=>{tous('button',D).forEach(x=>x.disabled=true);memoire({type:p,genre:b.dataset.r,v:g.v,tableau:g.tableau},D).finally(()=>tous('button',D).forEach(x=>x.disabled=false))});
 if(!D.open)D.showModal()}
// Horaires d'un appareil : un repère général d'abord, puis ce que ses utilisations montrent.
const plagesH=P=>P.length?P.map(([a,b])=>_t`${a} h à ${b||24} h`).join(', '):_t`à toute heure`;
const quandH=h=>h.quand.map(([k,P])=>`${k==='semaine'?_t`Démarre en semaine`:k==='weekend'?_t`Le week-end`:_t`Démarre d'habitude`}${DP}${plagesH(P)}`).join(' · ');
const horairesU=h=>!h?'':h.quand.length?quandH(h):h.jours<h.faut?_t`Horaires en apprentissage : ${h.jours} jours vus, il en faut ${h.faut}.`:_t`Horaires en apprentissage : encore quelques utilisations.`;
function appris(){const L=etat.savoir,A=etat.deduits,Q=etat.groupes.filter(g=>g.connu&&g.habitude?.quand.length),dit=k=>k.genre==='3'?_t`En triphasé chez toi`:k.genre==='1'?_t`En monophasé chez toi`:k.genre==='absent'?_t`Tu n'en as pas`:_t`Pas l'appareil de ${va(k.v.reduce((a,b)=>a+b,0))}`+(multi()?', '+phasesU(k.v.map((x,i)=>x>=.25*Math.max(...k.v)?i+1:0).filter(Boolean).join('+')):'');
 $('blocsu').hidden=!L.length&&!A.length&&!Q.length;$('titresu').textContent=_t`Ce que l'application a appris de ta maison (${L.length+A.length+Q.length})`;
 $('savoir').innerHTML=L.map(k=>`<div class="usage">${picto(k.type,true)}<span><b>${X(k.type)}</b><span class="n">${dit(k)}</span></span><button type="button" data-s="${k.id}">${_t`Oublier`}</button></div>`).join('')+A.map(k=>`<div class="usage clic">${picto(k.type,true)}<span><b>${lienF(k.nom,X(k.type))}</b><span class="n">${dit(k)}. ${_t`Appris grâce à « ${X(k.nom)} ».`}</span></span></div>`).join('')+Q.map(g=>`<div class="usage clic">${picto(g.nom,true)}<span><b>${lienF(g.nom)}</b><span class="n">${quandH(g.habitude)}</span></span></div>`).join('');
 tous('[data-s]',$('savoir')).forEach(b=>b.onclick=()=>{b.disabled=true;memoire({oublier:+b.dataset.s}).finally(()=>b.disabled=false)})}
function corrigees(){const L=etat.corrections;$('bloccor').hidden=!L.length;$('titrecor').textContent=_t`Tes corrections (${L.length})`;
 $('corrections').innerHTML=L.map((k,i)=>`<div class="usage clic">${picto(k.nom||'inconnu',!!k.nom)}<span><b>${k.nom?lienF(k.nom):_t`Pas ${k.refus.map(X).join(', ')}`}</b><span class="n">${quandU(k.debut)}${k.nom&&k.refus.length?'<br>'+_t`Pas ${k.refus.map(X).join(', ')}`:''}</span></span><button type="button" data-k="${i}">${_t`Annuler`}</button></div>`).join('');
 tous('[data-k]',$('corrections')).forEach(b=>b.onclick=async()=>{b.disabled=true;const k=L[b.dataset.k];try{await envoyer('api/corriger',{annuler:true,tableau:k.tableau,debut:k.debut});await charger()}catch(e){b.disabled=false;alert(e.message)}})}
// Le compteur surveille des kVA, la facture compte des kW.
const kw=x=>x>=1000?nb(x/1000)+' kW':Math.round(x/10)*10+' W';
function facture(d){const w=d.watts,ok=w!=null&&d.heure-d.ts<120,f=d.forfait,p=!ok?0:f?f.prix:etat?.jours.length?prixkwh():0,H=$('heure'),P=$('tarifvif');H.hidden=!p;if(p)H.innerHTML=`≈ <b>${eur(w/1000*p,2)}</b> ${_t`de l'heure`}`;
 P.hidden=!ok||!f?.niveau;if(!P.hidden){P.className='tarifvif '+(['rouge','pointe'].includes(f.jour)&&f.niveau==='hp'?'cher':f.niveau==='hp'?'plein':'creux');P.innerHTML=`<i></i><span>${periodeF(f,UNJOUR)}<b>${_t`${eur(f.prix,2)} le kWh`}</b></span>`}
 const E=$('infokva');E.hidden=!ok||d.flux?.length||w>d.total*1.02;if(E.hidden)return;$('titrekva').textContent=_t`Tu paies ${kw(w)}, pas ${va(d.total)}`;
 $('textekva').textContent=_t`Le compteur affiche des kVA : la place que tes appareils prennent sur la ligne. Ta facture, elle, compte des kW : ce qu'ils consomment vraiment. Moteurs, veilles et électronique prennent plus de place qu'ils ne consomment, c'est normal. Mesuré sur les deux dernières minutes.`}
async function direct(){
 try{const d=await api('api/direct');if(liaison?.arret){location.reload();return}voyant(d.liaison);if(!d.ts){sansMesure();return}
  const age=Date.now()/1000-d.ts;$('quand').textContent=age>180?_t`Dernière mesure le `+new Date(d.ts*1000).toLocaleString(LOC,TZ):_t`Mesuré à `+new Date(d.ts*1000).toLocaleTimeString(LOC,TZ);
  if(vierge){location.reload();return}$('live').hidden=$('infolive').hidden=false;$('total').textContent=va(d.total);marge(d);facture(d);enMarche(d);
  const L=Object.entries(d.tableaux).map(([n,v])=>[n,v,etat?couleur(n):'--s1']);
  if(L.length)L.push(['Reste de la maison',Math.max(0,d.total-L.reduce((s,x)=>s+x[1],0)),'--g']);else d.phases.slice(0,etat?.jours.length?Math.max(etat.nb,...d.phases.map((p,i)=>p?i+1:1)):3).forEach((p,i)=>L.push(['Phase '+(i+1),p,S[i]]));
  dessiner(d);const G={production:['Solaire',_t`produit`,''],batterie:['Batterie',_t`se décharge`,_t`se charge`],reseau:['Réseau',_t`achat`,_t`injection`]},FL=(d.flux||[]).map(f=>[G[f.genre][0],Math.abs(f.w),Math.abs(f.w)<20?_t`au repos`:G[f.genre][f.w>=0?1:2]]);
  $('jauges').innerHTML=FL.map(([n,w,s])=>`<div class="puce">${picto(n,true,'petit')}<span>${X(n)}, ${s}<b>${va(w).replace('VA','W')}</b></span></div>`).join('')+L.map(([n,p])=>`<div class="puce">${/^Phase/.test(n)?'':picto(n,true,'petit')}<span>${X(n)}<b>${/^Phase/.test(n)&&d.exact===false?'≈ '+va(Math.round(p/10)*10):va(p)}</b></span></div>`).join('');
  // Animé : ce qui tourne vraiment, qu'un capteur le mesure ou que le Linky l'ait reconnu. Une supposition n'anime rien.
  const E=d.heure-d.ts>120?[]:[...L.filter(([,p])=>p>300).map(([n])=>equipement(n)),...(d.marche||[]).filter(u=>u.connu&&!u.doute).map(u=>equipement(u.nom)),...(d.flux||[]).filter(f=>Math.abs(f.w)>20).map(f=>f.genre)];
  for(const x of ['pac','piscine','auto','batterie'])document.querySelector('.s-'+x)?.classList.toggle('marche',E.includes(x))
 }catch(e){$('quand').textContent=_t`Programme injoignable`;voyant({niveau:'panne',titre:_t`Ma conso est arrêtée`,detail:_t`L'application ne répond plus sur l'ordinateur qui la fait tourner. Le WifiTIC n'est pas en cause, et tes données sont conservées.`,arret:true,capteurs:[]})}}

async function charger(){
 if(ici==='M'){etat=null;return chargerM()}
 if(vierge)return;
 const n=++demandeEtat;document.querySelector('main').classList.add('charge');
 try{const e=await api('api/etat?'+qp());if(n!==demandeEtat)return;etat=rendu=e;ICONES=e.icones;afficher();direct();
  const js=etat.jours.map(j=>j.jour);if(!js.includes(jour))jour=js.at(-1);if(jour)await chargerJour()
 }catch(e){$('attente').hidden=false;$('attente').textContent=_t`Analyse impossible : `+e.message}
 finally{if(n===demandeEtat)document.querySelector('main').classList.remove('charge')}}

function afficher(){
 $('demo').hidden=!etat.demo;$('vue').hidden=!etat.tableaux.length;
 $('bilan').innerHTML=(etat.bilan.length?etat.bilan:[_t`Pas encore de mesures.`]).map(b=>`<p class="bilan">${esc(b)}</p>`).join('');
 const p=etat.jours.filter(j=>!j.partiel),moy=k=>p.reduce((s,j)=>s+j[k],0)/p.length,C=[];
 if(p.length){if(etat.prix)C.push([eur(moy('cout')*30),_t`par mois à ce rythme, hors abonnement`],[eur(moy('cout'),2),_t`par jour en moyenne`]);C.push([en(moy('kwh')),_t`par jour en moyenne`])}
 const r=etat.postes.find(p=>p.nom===RESTE);if(etat.postes.length)C.push([nb(100*(1-(r?r.part:0)),0)+' %',etat.prix?_t`du coût expliqué`:_t`de la consommation expliquée`]);
 $('chiffres').innerHTML=C.map(([a,b])=>`<div><b>${a}</b>${b}</div>`).join('');
 gourmands();forfaitA();agir(etat.constats)
 classement();barres();lecture();equilibre();variations();tableau()}

const SOURCES={'mesuré':_t`mesuré par capteur`,'sessions':_t`mesuré par la borne`,'permanent':_t`estimé la nuit`,'reste':_t`petits appareils, trop discrets pour être séparés`,'reconnu':_t`reconnu dans le signal`,'à nommer':_t`inconnu, à identifier`,petits:_t`trop semblables pour être nommés à coup sûr`};
// L'essentiel d'un coup d'œil : les trois premiers en grand, puis toute la facture en une bande.
function tuiles(L,total,fin){$('attente').hidden=true;
 $('podium').innerHTML=L.slice(0,3).map((p,i)=>`<article class="tuile ${p.cle?'clic':''}"><span class="rang">${i+1}</span>${picto(p.sujet||p.nom,!p.flou,'geant')}<div><h3>${p.cle?lienF(p.cle):X(p.nom)}</h3><p class="prixt">${p.prix}</p><p class="n">${p.sous}</p></div></article>`).join('');
 $('bande').innerHTML=L.length>1?`<p class="n">${fin}</p><div class="segments" role="img" aria-label="${esc(L.map(p=>nomT(p.nom)+' '+nb(100*p.part,0)+' %').join(', '))}">${L.map((p,i)=>`<span data-i="${i}" style="flex-grow:${Math.max(.004,p.part)};--c:var(${p.c})">${p.part>.09?picto(p.sujet||p.nom,!p.flou,'petit'):''}</span>`).join('')}</div>`:'';
 tous('.segments>span').forEach(e=>{const p=L[e.dataset.i];survol(e,`${nomT(p.nom)}\n${p.prix.replace(/<[^>]+>/g,'')}, ${nb(100*p.part,0)} %`)})}
function gourmands(){const px=etat.prix,n=Math.max(1,etat.jours.length),L=etat.postes.map(p=>{const m=30/n,d=p.avant!=null&&p.jour!=null?p.jour-p.avant:null;
  return {nom:p.nom,cle:p.nom,flou:p.genre==='à nommer'||p.genre==='reste',part:p.part,c:couleur(p.nom),prix:n<RECUL?`${px?eur(p.cout,2):en(p.kwh,1)} <small>${depuisU()}</small>`:px?_t`${eur(p.cout*m)} <small>par mois</small>`:_t`${en(p.kwh*m,0)} <small>par mois</small>`,sous:`${nb(100*p.part,0)} % ${px?_t`de la facture`:_t`de la conso`}${d==null||Math.abs(d)<.1?'':d>0?_t`, en hausse`:_t`, en baisse`}`}});
 const p=etat.jours.filter(j=>!j.partiel),moy=k=>p.reduce((s,j)=>s+j[k],0)/p.length;
 if(p.length){const passe=!/^jours/.test(periode.q),tot=etat.jours.reduce((s,j)=>s+j[px?'cout':'kwh'],0),v=x=>px?eur(x):en(x,0),mois=v(moy(px?'cout':'kwh')*30),court=etat.premier>etat.du?_t` Mesures depuis le ${dl(etat.premier)}.`:'';
  $('surtitre').textContent=passe?periode.nom:px?_t`À ce rythme, un mois te coûte`:_t`À ce rythme, un mois consomme`;$('coutmois').textContent=passe?v(tot):mois;
  $('souscout').textContent=_t`${en(moy('kwh'),0)} par jour${px?_t`, hors abonnement`:''}. ${passe?_t`À ce rythme, un mois : `+mois:periode.nom+DP+v(tot)}.${court}`}else{const debut=/^jours/.test(periode.q);$('surtitre').textContent=debut?_t`Les mesures arrivent`:periode.nom;$('coutmois').textContent=debut?_t`C'est parti`:'–';$('souscout').textContent=debut?_t`Le coût d'un mois s'affichera après une première journée complète.`:_t`Aucune journée complète sur cette période.`}
 production();$('attente').hidden=!!L.length;if(!L.length)$('attente').textContent=/^jours/.test(periode.q)?_t`Tes appareils apparaîtront ici au fil de leurs démarrages. Un classement fiable demande environ une semaine.`:_t`Aucune mesure sur cette période.`
 tuiles(L,1,_t`Toute ta consommation, du plus gros poste au plus petit`)}
// Panneaux et batterie : visible seulement s'ils existent.
function production(){const e=etat.energie,E=$('energie');E.hidden=!e;if(!e)return;const C=[],k=x=>en(x,x<10?1:0);
 if(e.production)C.push([k(e.produit),_t`produits sur la période`]);if(e.complet&&e.production&&e.produit)C.push([nb(100*e.garde/e.produit,0)+' %',_t`de ta production utilisée chez toi`]);
 if(e.injecte)C.push([k(e.injecte),_t`envoyés au réseau`]);if(e.vendu)C.push([eur(e.vendu,2),_t`de surplus vendu`]);if(e.complet){C.push([nb(100*e.autonomie,0)+' %',_t`de ta conso couverte sans achat`]);if(e.evite)C.push([eur(e.evite),_t`d'achat évité, estimation`])}
 if(e.batterie)C.push([k(e.decharge),_t`rendus par la batterie`]);
 const seul=!e.production&&!e.batterie;
 E.innerHTML=`<div class="tete"><h2>${seul?_t`Ton surplus solaire`:_t`Ta production`}</h2></div><div class="duo">${e.production||seul?picto('solaire',true,'geant'):''}${e.batterie?picto('batterie',true,'geant'):''}<div class="chiffres">${C.map(([a,b])=>`<div><b>${a}</b>${b}</div>`).join('')}</div></div><p class="n">${e.complet?_t`Le coût des appareils tient compte du soleil : chaque kWh de la journée porte la même part achetée.`:seul?_t`Ton Linky compte ce qui part au réseau, pas ce que tu utilises directement sous tes panneaux. Un petit capteur sur les panneaux montrerait aussi cette part.`:_t`Le Linky n'a pas encore vu de surplus partir au réseau. En attendant, seule l'énergie achetée est analysée.`}</p>`}
// Où agir : du plus gros montant en jeu au plus petit. Les problèmes de collecte passent en dernier.
function agir(C){const E=$('constats'),P=$('priorite'),L=[...C].sort((a,b)=>(b.mois||0)-(a.mois||0)),connu=c=>etat?.groupes.some(g=>g.nom===c.sujet),veilles=c=>c.sujet===FOND&&etat?.fond_w;
 const carte=(c,premier,seule)=>`<article class="agir ${premier&&c.mois?'premier':''} ${connu(c)?'clic':''}">${picto(c.sujet||'inconnu',!!c.sujet)}<div><h3>${connu(c)?lienF(c.sujet,esc(c.action)):esc(c.action)}</h3>${c.mois?`<p class="enjeu">${c.an?_t`<b>${eur(c.mois)}</b> par an à gagner`:_t`<b>${eur(c.mois)}</b> par mois en jeu`}</p>`:''}${veilles(c)?`<button type="button" class="chasser">${etat.circuits.length?_t`Voir ce que tu as trouvé`:_t`Trouver d'où ça vient`}</button>`:!vierge&&!seule&&c.mois?`<button type="button" class="fait" data-fait="${L.indexOf(c)}">${_t`Je l'ai fait`}</button>`:''}<details class="n"><summary>${c.urgent?_t`À regarder vite : pourquoi`:_t`Pourquoi`}</summary><p>${esc(c.texte)}</p></details></div></article>`;
 // L'accueil ne montre que la priorité ; tout le reste est dans Diagnostic.
 P.hidden=!L.length;P.innerHTML=L.length?`<div class="tete"><h2>${_t`À faire en premier`}</h2><button type="button" id="versdiag">${L.length>1?_t`Voir les ${L.length} pistes`:_t`Voir le diagnostic`}</button></div><div class="actionsc">${carte(L[0],true,true)}</div>`:'';if(L.length)$('versdiag').onclick=()=>page('G');
 E.innerHTML=`<div class="tete"><h2>${_t`Où agir pour baisser la facture`}</h2></div>`+(L.length?`<div class="actionsc">${L.map((c,i)=>carte(c,!i)).join('')}</div>${L.some(c=>c.an)?`<p class="n">${_t`Ordres de grandeur, calculés sur tes relevés. Ils se recoupent, ne les additionne pas.`}</p>`:L.some(c=>c.mois)?`<p class="n">${_t`« En jeu » : ce que coûte le point signalé, au maximum. Ces montants peuvent se recouper, ne les additionne pas.`}</p>`:''}`:`<p>${_t`Rien d'anormal pour l'instant. Dès qu'une économie se dessine, elle apparaît ici.`}</p>`);
 for(const X of [P,E])tous('.chasser',X).forEach(b=>b.onclick=()=>etat.circuits.length?voirC():chasse());tous('.fait',E).forEach(b=>b.onclick=()=>noterE(L[b.dataset.fait].sujet||''));diagnostic()}
// Diagnostic : sur quoi il s'appuie, puis la chasse à la consommation permanente.
function diagnostic(){const n=etat?etat.jours.filter(j=>!j.partiel).length:0,E=$('chasseg');
 $('appui').textContent=!etat?'':n<RECUL?_t`Jours complets mesurés : ${n}. Les montants deviennent fiables après une semaine.`:_t`Jours complets mesurés : ${n}.`;
 E.hidden=!etat?.fond_w&&!etat?.circuits.length;if(E.hidden)return;
 E.innerHTML=`<div class="tetea">${picto(FOND,true,'geant')}<div><h2>${_t`Ce qui tourne jour et nuit`}</h2><p class="n">${_t`${nb(etat.fond_w,0)} W en permanence, environ ${anC(etat.fond_w)} par an`}</p></div></div>`+bilanC();brancherC(E)}
// Sans WifiTIC, les relevés mensuels disent déjà quelle saison coûte et combien rapporterait un retour en arrière.
function accueilReleves(){const h=histo,R=h?.repartition,px=h?.prix_moyen,A=(h?.civiles||[]).filter(a=>!a.en_cours),C=[];
 if(R){const f=(nom,sujet,k,c,sous)=>({nom,sujet,part:k/R.total,k,c,prix:px?_t`${eur(k*px)} <small>par an</small>`:_t`${en(k,0)} <small>par an</small>`,sous:_t`${nb(100*k/R.total,0)} % du total. ${sous}`});
  $('titregourmands').textContent=_t`Ce qui pèse dans l'année`;
  tuiles([f(_t`Toute l'année`,'maison',R.base,'--s5',_t`Cuisson, eau chaude, veilles…`),f(_t`L'hiver en plus`,'chauffage',R.hiver,'--s1',_t`Surtout le chauffage`),f(_t`L'été en plus`,'piscine',R.ete,'--s2',_t`Piscine, clim`),f(_t`Avril et octobre`,'inconnu',R.autre,'--g','')].sort((a,b)=>b.k-a.k),1,_t`Les 12 derniers mois. Le détail par appareil viendra avec le WifiTIC.`)}
 else $('attente').textContent=_t`Ajoute 12 relevés mensuels dans Réglages, ou branche le WifiTIC, pour voir ce qui pèse.`;
 const der=A.at(-1),min=A.reduce((a,b)=>!a||b.kwh<a.kwh?b:a,null);
 if(px&&der&&min&&min!==der&&der.kwh>1.05*min.kwh)C.push({action:_t`Retrouve ta conso de ${min.an}`,sujet:'maison',mois:(der.kwh-min.kwh)*px,an:true,texte:_t`${der.an} : ${en(der.kwh,0)}, contre ${en(min.kwh,0,der.kwh)} en ${min.an}. Le montant est l'écart entre ces deux années, au tarif actuel.`});
 if(px&&R)C.push({action:_t`Allège ce qui consomme toute l'année`,sujet:FOND,mois:R.base*.1*px,an:true,texte:_t`Même le mois le plus sobre consomme ${en(R.par_jour)} par jour. Le montant correspond à 10 % de moins sur cette base.`});
 if(px&&R&&R.hiver>.1*R.total)C.push({action:_t`Surveille le chauffage`,sujet:'pompe à chaleur',mois:R.hiver*.1*px,an:true,texte:_t`De novembre à mars, tu consommes ${en(R.hiver,0)} de plus que ta base. Le montant correspond à 10 % de moins.`});
 if(px&&R&&R.ete>.1*R.total)C.push({action:_t`Raccourcis la filtration de la piscine`,sujet:'piscine',mois:R.ete*.1*px,an:true,texte:_t`De mai à septembre, tu consommes ${en(R.ete,0)} de plus que ta base. Le montant correspond à 10 % de moins ; à vérifier si c'est bien la piscine.`});
 agir(C)}
let vuec='postes';
const poste=(nom,sous,part,val,droite,c,p='',cle='')=>`<div class="poste ${p?'':'nu'} ${cle?'clic':''}">${p}<span class="nom">${cle?lienF(cle,nom):nom}<span class="n">${sous}</span></span><span class="val"><b>${val}</b><span class="n">${droite}</span></span><span class="piste"><i style="width:${Math.max(0,100*part)}%;background:var(${c||'--s1'})"></i></span></div>`;
function classement(){
 const px=etat.prix,k=px?'cout':'kwh',T=vuec==='lieux',L=T?etat.lieux:etat.postes,m=Math.max(...L.map(p=>p[k]))||1;
 presse('vuec',vuec);
 $('titrepostes').textContent=!T&&L.some(p=>p.avant!=null)?_t`Évolution en kWh par jour, par rapport à la période précédente`:'';
 $('postes').innerHTML=L.map(p=>{const d=!T&&p.avant!=null&&p.jour!=null?p.jour-p.avant:null;
  const sous=T?(p.mesure?_t`mesuré`:_t`estimé`)+(p.appareils.length?DP+p.appareils.map(nomT).join(', '):''):p.piste?_t`peut-être ${nomT(p.piste)}`:SOURCES[p.genre];
  return poste(X(p.nom),esc(sous),p[k]/m,px?eur(p.cout,p.cout<10?2:0):en(p.kwh,0,Math.max(...L.map(p=>p.kwh))),nb(p.part*100,0)+' %'+(d==null?'':' · '+(Math.abs(d)<.1?_t`stable`:(d>0?'▲ +':'▼ −')+nb(Math.abs(d)))),couleur(p.nom),picto(p.nom,p.genre!=='à nommer'),p.nom)}).join('');
 $('notepostes').textContent=!L.length?'':T?_t`Un tableau sans capteur ne compte que les appareils que tu y as rattachés ; le reste est dans Maison.`:_t`La somme des postes est le total du compteur Linky.`}
$('vuec').onclick=e=>{if(e.target.dataset.v){vuec=e.target.dataset.v;if(etat)classement()}};

function preparer(){
 const seuls=new Set([...etat.tableaux,VOITURE,FOND,RESTE]),z=()=>etat.jours.map(()=>0),app=z();
 for(const [n,v] of Object.entries(etat.par_jour))if(!seuls.has(n))v.forEach((x,i)=>app[i]+=x);
 couches=[...etat.tableaux,VOITURE].map(n=>[n,etat.par_jour[n]||z()]);couches.push([APP,app],[FOND,etat.par_jour[FOND]||z()],[RESTE,etat.par_jour[RESTE]||z()]);
 couches=couches.filter(c=>c[1].some(x=>x>.05))}

function barres(){
 const js=etat.jours;preparer();if(!js.length){$('barres').innerHTML='';return}
 $('legjours').innerHTML=couches.map(([n])=>`<span><i style="background:var(${couleur(n)})"></i>${X(n)}</span>`).join('');
 const W=$('barres').clientWidth;if(!W)return;const TH=js.some(j=>j.temp!=null)?68:0,H=(W<600?230:270)+TH,HB=H-44-TH,m=Math.max(...js.map(j=>j.kwh))||1,y=v=>H-26-HB*v/m,w=(W-36)/js.length,b=Math.min(34,w*.74),pasj=Math.ceil(js.length*54/(W-36)),loin=i=>(js.length-1-i)%pasj;
 let s=grille(m,y,36,W,v=>enN(v,0,m))+(TH?bandeTemp(js,36,w,W,loin):'');
 js.forEach((j,i)=>{const x=36+w*i+(w-b)/2;let bas=0;const haut=couches.reduce((a,[,v],k)=>v[i]/m>.004?k:a,-1);
  s+=`<g class="jour ${j.jour===jour?'sel':''}" data-i="${i}" data-j="${j.jour}" tabindex="0" role="button" aria-label="${jj(j.jour)}, ${en(j.kwh)}">`;
  couches.forEach(([n,v],k)=>{const h=HB*v[i]/m;if(h>.5)s+=k===haut?barreV(x,y(bas+v[i]),b,Math.max(.5,h-(bas?1.5:0)),couleur(n),`opacity="${j.partiel?.45:1}"`):`<rect x="${x}" y="${y(bas+v[i])}" width="${b}" height="${Math.max(.5,h-(bas?1.5:0))}" fill="var(${couleur(n)})" opacity="${j.partiel?.45:1}"/>`;bas+=v[i]});
  s+=(loin(i)?'':`<text x="${Math.min(x+b/2,W-19)}" y="${H-7}" text-anchor="middle">${jj(j.jour)}</text>`)+`<rect class="z" x="${36+w*i}" y="8" width="${w}" height="${H-8}" rx="8" fill="transparent"/></g>`});
 $('barres').innerHTML=graphe(W,H,_t`Consommation en ${ech(m)[1]} par jour et par poste`,s,'group');
 $('barres').querySelectorAll('.jour').forEach(g=>{const i=+g.dataset.i,j=js[i];
  const t=`${jj(j.jour)}${DP}${en(j.kwh)}`+(etat.prix?`, ${eur(j.cout,2)}`:'')+(j.temp!=null?`, ${nb(j.temp)} °C`:'')+[...couches].reverse().filter(c=>c[1][i]>.05).map(([n,v])=>`\n${nomT(n)}${DP}${en(v[i])}`).join('')+(j.refait>=.05?_t`\nreconstitués : ${en(j.refait)}`:'')+(j.partiel?_t`\njournée incomplète`:'');
  survol(g,t);let doigt=false;g.addEventListener('pointerdown',e=>doigt=e.pointerType!=='mouse');
  g.onclick=()=>{const deja=jour===j.jour;jour=j.jour;chargerJour();if(doigt&&!deja)return;bulle();$('titre').scrollIntoView({block:'start'})};g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();g.onclick()}}});
 const r=js.reduce((s,j)=>s+j.refait,0);
 $('note').textContent=_t`En ${ech(m)[1]}. Touche ou clique sur un jour pour ouvrir son détail. Barres pâles : journées incomplètes.`+(r>=.05?_t` ${en(r)} ont été reconstitués après une interruption.`:'')}

// La température a sa propre bande, au-dessus des barres et aux mêmes dates : deux mesures, deux échelles, jamais superposées.
function bandeTemp(js,X,w,W,loin){const V=js.map(j=>j.temp).filter(t=>t!=null),a=Math.min(...V),b=Math.max(...V),e=Math.max(6,b-a),c=(a+b)/2,y=t=>50-18*(t-c)/e,L=[];
 js.forEach((j,i)=>{if(j.temp==null)return;const p={i,t:j.temp,x:X+w*i+w/2,y:y(j.temp)};if(L.at(-1)?.at(-1).i===i-1)L.at(-1).push(p);else L.push([p])});
 return `<circle cx="6" cy="8" r="5" fill="var(--jaune)"/><text x="17" y="12">${_t`Température moyenne`}</text>`+L.map(P=>(P.length>1?`<path d="M${P.map(p=>p.x.toFixed(1)+' '+p.y.toFixed(1)).join('L')}" fill="none" stroke="var(--jaune)" stroke-width="2.500" stroke-linejoin="round" stroke-linecap="round"/>`:'')+P.map(p=>`<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${w<14?2:4}" fill="var(--jaune)"/>`+(loin(p.i)?'':`<text x="${Math.min(p.x,W-11).toFixed(1)}" y="${(p.y-8).toFixed(1)}" text-anchor="middle">${nb(p.t,0)}°</text>`)).join('')).join('')}
function lecture(){const t=etat.temps,E=$('lecture'),px=prixkwh(),d=!etat.climat.length&&t.degre;
 E.innerHTML=!t.connue&&!etat.demo?`<p class="n">${_t`Indique ta commune dans Réglages pour voir ce que la température change à ta consommation.`}</p>`:
  (t.phrases.length?`<p>${t.phrases.map(esc).join(' ')}</p>`:'')+(d?`<p class="n">${px?_t`D'après tes relevés, chaque degré de moins dehors ajoute environ ${en(d)} par jour, soit ${eur(d*px,2)}.`:_t`D'après tes relevés, chaque degré de moins dehors ajoute environ ${en(d)} par jour.`}</p>`:'')}

// Les phases : la charge moyenne de chacune, et surtout le moment où l'une a frôlé sa limite.
function equilibre(){const E=$('equilibre'),q=etat.equilibre;E.hidden=!q;if(!q)return;
 const k=q.permis,N=q.moyennes.length,som=q.moyennes.reduce((a,b)=>a+b,0)||1,parts=q.moyennes.map(v=>v/som),r=etat.pointe,x=r.phases.map(p=>p/k),j=x.indexOf(Math.max(...x)),h=q.haut[j],
  quand=new Date(r.ts*1000).toLocaleString(LOC,{...TZ,day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'}),
  avec=[...new Set(etat.groupes.filter(g=>g.connu&&g.phases.split('+').includes(''+(j+1))&&g.usages.some(u=>u.debut<=r.ts&&r.ts<u.fin)).map(g=>nomT(g.nom)))],
  egal=Math.max(...parts)<=1.35/N,n=x[j]>=1?'eleve':x[j]>=.8?'confirmer':'normal';
 E.innerHTML=`<div class="tete"><h2>${_t`Tes phases sont-elles équilibrées ?`}</h2></div><p>${egal?_t`Oui, en moyenne : chacune porte une part proche des autres.`:_t`Pas tout à fait : la phase ${parts.indexOf(Math.max(...parts))+1} porte ${nb(100*Math.max(...parts),0)} % de ta consommation.`}</p>`+
  q.moyennes.map((v,i)=>poste(X('Phase '+(i+1)),_t`${va(v)} en moyenne`,parts[i],nb(100*parts[i],0)+' %','',S[i])).join('')+
  `<div class="repere ${n}"><div><div class="tete"><h3>${_t`Risque de coupure`}</h3><span class="etatr">${n==='eleve'?_t`Limite dépassée`:n==='confirmer'?_t`Presque plein`:_t`De la marge`}</span></div><p>${_t`Au plus fort, la phase ${j+1} est montée à ${va(r.phases[j])} pour ${va(k)} permis, le ${quand}.`}${avec.length>1?' '+_t`Tournaient alors dessus : ${esc(avec.join(', '))}.`:''}</p>${n==='normal'?'':`<p>${h>=60?_t`Cette phase a passé ${dureeP(Math.round(h/60)*60)} au-dessus de 80 % de sa limite.`+' ':''}${_t`Évite de lancer plusieurs gros appareils ensemble sur la phase ${j+1}. Si le compteur coupe souvent, un électricien peut en déplacer un sur une autre phase.`}</p>`}</div></div>`+
  `<details class="n"><summary>${_t`Et sur la facture ?`}</summary><p>${_t`Le compteur additionne les phases : mal réparties, elles ne font pas payer le kWh plus cher. Mais chacune n'a droit qu'à une part de ton abonnement. Mieux réparties, elles peuvent éviter de payer un abonnement plus gros.`}</p></details>`}

function variations(){
 const v=etat.variations;let h='';
 if(v){const L=v.postes.map(p=>({...p,d:p.fort-p.calme})).filter(p=>Math.abs(p.d)>=.3).sort((a,b)=>b.d-a.d).slice(0,6),m=Math.max(...L.map(p=>Math.abs(p.d)))||1;
  h=`<p>${_t`Les jours les plus chargés consomment <b>${en(v.fort,0)}</b>, contre <b>${en(v.calme,0,v.fort)}</b> les jours calmes. L'écart vient de :`}</p>`+
  L.map(p=>poste(X(p.nom),'',Math.abs(p.d)/m,(p.d>0?'+':'−')+en(Math.abs(p.d)),'',couleur(p.nom),picto(p.nom,!/^G\d+$/.test(p.nom),'petit'),p.nom)).join('')+
  `<p class="n">${_t`Comparaison du tiers de jours le plus élevé et du tiers le plus bas, sur ${v.jours} jours complets.`}</p>`}
 else h=`<p class="n">${_t`Il faut au moins 7 jours complets et des écarts nets pour comparer.`}</p>`;
 for(const c of etat.climat)h+=`<p>${_t`${esc(c.nom||_t`La maison`)} : chaque degré de moins ajoute environ <b>${en(c.degre)} par jour</b>. Depuis une semaine : ${en(c.constate,0,Math.max(c.constate,c.attendu))} par jour, pour ${en(c.attendu,0,Math.max(c.constate,c.attendu))} attendus à cette température.`}</p>`;
 $('variations').innerHTML=h}

async function chargerJour(){
 if(!etat||!jour)return;
 const n=++demandeJour,js=etat.jours.map(j=>j.jour),i=js.indexOf(jour);
 $('avant').disabled=i<=0;$('apres').disabled=i>=js.length-1;
 document.querySelectorAll('.jour').forEach(g=>g.classList.toggle('sel',g.dataset.j===jour));
 $('titre').textContent=_t`Journée du `+new Date(jour+'T12:00').toLocaleDateString(LOC,{weekday:'long',day:'numeric',month:'long'})+(etat.jours[i]?.temp!=null?`, ${nb(etat.jours[i].temp)} °C`:'');
 const d=await api(`api/jour?date=${jour}&${qp()}`);if(n===demandeJour){
  // Les petits tiennent sur une seule ligne ; `vrai` garde de quoi ouvrir la bonne fiche.
  const P=new Set(petitsG().map(g=>g.nom));for(const c of d.cycles)if(!c.connu&&P.has(c.nom)){c.vrai=c.nom;c.nom=PETITS}
  dernier=d;courbe(d)}}

const oeil=(x,y,ouvert)=>`<g fill="none" stroke="var(${ouvert?'--s1':'--t2'})" stroke-width="1.6" stroke-linecap="round" ${ouvert?'':'opacity=".7"'}><path d="M${x-8} ${y}q8-9.500 16 0q-8 9.500-16 0z"/>${ouvert?`<circle cx="${x}" cy="${y}" r="2.300" fill="var(--s1)"/>`:`<path d="M${x-6} ${y+6}L${x+6} ${y-6}"/>`}</g>`;
// Appareils cachés de la courbe ; « * » est tout ce qui n'est pas un appareil repéré.
const caches=new Set();
// Puissance des appareils retenus pendant le pas de temps p, par colonne du graphique.
function partJour(d,t,garde,col,N){const s=Array(N).fill(0);for(const c of d.cycles)if(garde(c.nom)){const k=Math.max(0,Math.min(c.fin,t+d.pas)-Math.max(c.debut,t))/d.pas;if(k)col(c,k,s)}return s}
function courbe(d){
 const W=$('courbe').clientWidth;if(!W)return;const etroit=W<640,PH=etroit?200:250,LH=etroit?44:28;
 const T=vue==='tableaux'&&etat.tableaux.length>0,noms_=T?[...etat.tableaux,'Reste de la maison']:S.slice(0,etat.nb).map((_,i)=>'Phase '+(i+1)),N=noms_.length,
  coul=i=>T?(i<N-1?couleur(noms_[i]):'--g'):S[i],
  P0=d.points.map(p=>T?[p[0],...p[2],Math.max(0,p[1].reduce((a,b)=>a+b,0)-p[2].reduce((a,b)=>a+b,0))]:[p[0],...p[1]]),points=multi()&&d.cycles.some(c=>c.phases),X0=etroit?34:points?224:182,X1=W-8,x=t=>X0+(X1-X0)*(t-d.debut)/(d.fin-d.debut),tot=p=>p.slice(1,N+1).reduce((a,b)=>a+b,0);
 const noms=[...new Set(d.cycles.map(c=>c.nom))],R='*',lignes=noms.length?[...noms,R]:[],vu=n=>!caches.has(n),filtre=lignes.some(n=>!vu(n)),visibles=lignes.filter(vu),seul=lignes.length>1&&visibles.length===1?visibles[0]:null;
 const col=T?(c,k,s)=>{const i=noms_.indexOf(c.tableau);s[i<0?N-1:i]+=c.va*k}:(c,k,s)=>c.v.forEach((x,i)=>{if(i<N)s[i]+=x*k});
 // Le reste affiché : on retire les cachés du total. Le reste caché : on dessine chaque utilisation gardée, à son heure et à sa puissance exactes.
 const actifs=t=>{const s=Array(N).fill(0);for(const c of d.cycles)if(vu(c.nom)&&c.debut<=t&&t<c.fin)col(c,1,s);return s},pur=filtre&&!vu(R);
 const P=!filtre?P0:pur?(()=>{const f=P0.length?P0[P0.length-1][0]+d.pas:d.debut,B=[...new Set([d.debut,f,...d.cycles.filter(c=>vu(c.nom)).flatMap(c=>[c.debut,c.fin])])].filter(t=>t>=d.debut&&t<=f).sort((a,b)=>a-b);return B.slice(0,-1).flatMap((t,k)=>{const s=actifs(t);return [[t,...s],[B[k+1],...s]]})})():
  P0.map(p=>{const s=partJour(d,p[0],n=>!vu(n),col,N);return [p[0],...s.map((x,i)=>Math.max(0,p[i+1]-x))]});
 const m=Math.max(filtre?300:1000,...P.map(tot)),y=v=>PH-(PH-25)*v/m;
 const H=PH+34+lignes.length*LH;
 $('legende').innerHTML=noms_.map((n,i)=>`<span><i style="background:var(${coul(i)})"></i>${X(n)}</span>`).join('');
 let s=d.trous.map(([a,b])=>`<rect x="${x(a)}" y="25" width="${x(b)-x(a)}" height="${PH-25}" fill="var(--trou)"/><text x="${(x(a)+x(b))/2}" y="40" text-anchor="middle">${x(b)-x(a)>70?_t`Interruption`:''}</text>`).join('');
 s+=echelle(m).map(v=>`<line x1="${X0}" x2="${X1}" y1="${y(v)}" y2="${y(v)}" stroke="var(--l)"/><text x="${X0-8}" y="${y(v)+4}" text-anchor="end">${m<1000?nb(v,0):nb(v/1000)}</text>`).join('')+`<text x="${X0-8}" y="14" text-anchor="end">${m<1000?'VA':'kVA'}</text>`;
 const blocs=[];let b=[];P.forEach((p,i)=>{if(!pur&&i&&p[0]-P[i-1][0]>d.pas*1.5){blocs.push(b);b=[]}b.push(p)});if(b.length)blocs.push(b);
 for(const b of blocs){let bas=b.map(()=>0);for(let i=0;i<N;i++){const haut=b.map((p,k)=>bas[k]+p[i+1]);
  s+=`<path d="M${b.map((p,k)=>x(p[0]).toFixed(1)+' '+y(haut[k]).toFixed(1)).join('L')}L${b.map((p,k)=>x(p[0]).toFixed(1)+' '+y(bas[k]).toFixed(1)).reverse().join('L')}Z" fill="var(${coul(i)})" fill-opacity=".85" ${pur?`stroke="var(${coul(i)})" stroke-width=".8"`:''}/>`;bas=haut}}
 for(let h=0;h<=24;h+=etroit?6:3)s+=`<text x="${X0+(X1-X0)*h/24}" y="${PH+17}" text-anchor="${h===24?'end':'middle'}">${h} h</text>`;
 lignes.forEach((nom,i)=>{const n=nom===R?_t`Tout le reste`:nomT(nom),Y=PH+28+i*LH,by=etroit?Y+24:Y+5;s+=`<line x1="${etroit?0:X0}" x2="${X1}" y1="${Y+LH-2}" y2="${Y+LH-2}" stroke="var(--l)"/><text class="fortt${vu(nom)?'':' cache'}" x="${etroit?(points?68:26):X0-(points?50:8)}" y="${Y+(etroit?12:16)}" text-anchor="${etroit?'start':'end'}">${esc(n.length>18?n.slice(0,17)+'…':n)}</text>`+oeil(etroit?10:12,Y+(etroit?8:11),vu(nom));
  const F=points&&nom!==PETITS&&d.cycles.find(c=>c.nom===nom)?.phases.split('+');if(F)s+=[1,2,3].map(k=>`<circle cx="${(etroit?32:X0-38)+(k-1)*12}" cy="${Y+(etroit?8:11)}" r="4" ${F.includes(''+k)?`fill="var(${S[k-1]})"`:'fill="none" stroke="var(--t2)" stroke-opacity=".45"'}/>`).join('');
  d.cycles.filter(c=>c.nom===nom).forEach(c=>{const a=x(Math.max(c.debut,d.debut)),z=x(Math.min(c.fin,d.fin));s+=`<rect x="${a}" y="${by}" width="${Math.max(4,z-a)}" height="13" rx="5" fill="${c.alerte?'var(--al)':'var(--s1)'}" ${vu(nom)?'':'opacity=".25"'}/><rect class="barreu" data-c="${d.cycles.indexOf(c)}" x="${(a+Math.max(4,z-a)/2-Math.max(24,z-a)/2)}" y="${by-7}" width="${Math.max(24,z-a)}" height="27" fill="transparent"/>`});
  const zone=(cls,x,w,on,dit)=>`<rect class="oeil ${cls}" data-o="${i}" role="button" tabindex="0" aria-pressed="${on}" aria-label="${esc(dit+' '+n)}" x="${x}" y="${Y-3}" width="${w}" rx="8" height="${etroit?25:LH-2}" fill="transparent"/>`,oe=etroit?28:34;
  s+=zone('cacheo',0,oe-2,vu(nom),vu(nom)?_t`Cacher`:_t`Afficher`)+zone('isole',oe,etroit?W*.62:X0-4-oe,seul===nom,seul===nom?_t`Tout afficher`:_t`Voir seulement`)});
 s+=`<line id="curseur" y1="25" y2="${H-8}" stroke="var(--t)" stroke-dasharray="3 3" visibility="hidden"/>`;
 $('courbe').innerHTML=graphe(W,H,_t`Puissance au fil de la journée et appareils détectés`,s)+(noms.length?'':`<p class="n">${_t`Aucun appareil détecté ce jour-là.`}</p>`)+(points?`<p class="n legp">${[1,2,3].map(k=>`<span><i style="background:var(${S[k-1]})"></i>${X('Phase '+k)}</span>`).join('')}<span>${_t`Trois points pleins : triphasé. Un seul : monophasé.`}</span></p>`:'')+(d.cycles.some(c=>c.alerte)?`<p class="n legp"><span><i style="background:var(--al)"></i>${_t`En rouge : tourne bien plus longtemps que d'habitude. Vérifie qu'il n'est pas resté allumé.`}</span></p>`:'');
 const bascule=(n,sel,clavier)=>{if(sel==='.isole'){const tout=seul===n;lignes.forEach(x=>tout||x===n?caches.delete(x):caches.add(x))}else caches.has(n)?caches.delete(n):caches.add(n);bulle();const k=lignes.indexOf(n);courbe(d);if(clavier)$('courbe').querySelector(`${sel}[data-o="${k}"]`)?.focus({preventScroll:true})};
 for(const sel of ['.cacheo','.isole'])tous(sel,$('courbe')).forEach(r=>{r.onclick=()=>bascule(lignes[r.dataset.o],sel);r.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();bascule(lignes[r.dataset.o],sel,true)}}});
 $('filtrej').hidden=!lignes.length;$('toutvoir').hidden=!filtre;$('toutvoir').onclick=()=>{lignes.forEach(n=>caches.delete(n));courbe(d)};$('seulsapp').hidden=!vu(R);$('seulsapp').onclick=()=>{caches.add(R);courbe(d)};
 tous('.barreu',$('courbe')).forEach(r=>r.onclick=()=>{bulle();const c=d.cycles[r.dataset.c],u=c.vrai?{...c,nom:c.vrai}:c;ouvrirF({nom:u.nom,u})});$('aidejour').hidden=!noms.length;
 const svg=$('courbe').firstChild,cur=$('curseur');
 const cacher=()=>{cur.setAttribute('visibility','hidden');bulle()};svg.onpointerleave=e=>{if(e.pointerType==='mouse')cacher()};
 svg.onpointerdown=svg.onpointermove=e=>{const X=e.clientX-svg.getBoundingClientRect().left;if(X<X0||X>X1){cacher();return}
  const t=d.debut+(X-X0)/(X1-X0)*(d.fin-d.debut);cur.setAttribute('x1',X);cur.setAttribute('x2',X);cur.setAttribute('visibility','visible');
  const p=pur&&P.length&&t<=P[P.length-1][0]?[t,...actifs(t)]:P.reduce((a,b)=>Math.abs(b[0]-t)<Math.abs(a[0]-t)?b:a,P[0]);let txt=hm(t);
  if(p&&Math.abs(p[0]-t)<d.pas*1.5){txt+=DP+va(tot(p));for(let i=0;i<N;i++)txt+=`\n${nomT(noms_[i])}${DP}${va(p[i+1])}`}else txt+=_t` : pas de mesure`;
  const c=[...new Set(d.cycles.filter(c=>c.debut<=t&&t<c.fin).map(c=>nomT(c.nom)))];if(c.length)txt+='\nEn marche : '+c.join(', ');bulle(e,txt)}}

// Choix dans une liste, ou « Autre » pour un nom libre. Le champ `nom` porte toujours la valeur retenue.
const menu=(nom,titre,L,v='',bloque=false)=>{L=[...new Set([...(v?[v]:['']),...L])];return `<label>${titre}<select data-liste="${nom}" ${bloque?'disabled':''}>${L.map(x=>`<option value="${esc(x)}" ${x===v?'selected':''}>${esc(x)||'–'}</option>`).join('')}<option value="*">${_t`Autre…`}</option></select></label><label hidden>${_t`Nom`}<input name="${nom}" maxlength="40" autocomplete="off" value="${esc(v)}" ${bloque?'disabled':''}></label>`};
document.addEventListener('change',e=>{const s=e.target.closest('[data-liste]');if(!s)return;const i=s.form[s.dataset.liste],libre=s.value==='*';i.closest('label').hidden=!libre;i.value=libre?'':s.value;if(libre)i.focus()});
const lieuxConnus=()=>[...new Set(['Maison',...etat.tableaux,...etat.groupes.map(g=>g.lieu),...etat.absents.map(g=>g.lieu)])].map(nomT);
const envoyer=(u,d)=>api(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
// Petite barre d'une carte : l'heure, ce qu'elle a consommé et, s'il y en a peu, chaque utilisation.
const heureDe=t=>+new Date(t*1000).toLocaleTimeString('en-GB',{...TZ,hour:'2-digit'}).slice(0,2);
const dansHeure=(u,h)=>{for(let t=u.debut;t<u.fin;t+=900)if(heureDe(t)===h)return true;return heureDe(u.fin-1)===h};
function heureCarte(g,h){const v=g.heures[h],hh=x=>String(x).padStart(2,'0')+':00',L=g.usages?.length===g.nb?g.usages.filter(u=>dansHeure(u,h)):[];
 return `${hh(h)} – ${hh(h+1)}\n`+(v?_t`${en(v,v<10?1:0)} sur la période`:_t`Rien consommé à cette heure-là`)+(v?L.slice(0,4).map(u=>`\n${jourU(u.debut)}, ${hms(u.debut)} – ${u.en_cours?'…':hms(u.fin)}`).join('')+(L.length>4?'\n…':''):'')}
// Détail d'un appareil : chaque utilisation à la seconde près, et la forme de sa consommation.
const hms=t=>new Date(t*1000).toLocaleTimeString(LOC,{...TZ,hour:'2-digit',minute:'2-digit',second:'2-digit'});
const jourU=t=>new Date(t*1000).toLocaleDateString(LOC,{...TZ,weekday:'short',day:'numeric',month:'short'});
const dureeP=s=>{s=Math.round(s);const h=Math.floor(s/3600),m=Math.floor(s/60)%60,r=s%60;return h?`${h} h ${String(m).padStart(2,'0')}`:m?`${m} min${r?` ${r} s`:''}`:`${r} s`};
// Une seule fiche pour tout : appareil, inconnu, tableau, pièce ou poste. Toucher un nom l'ouvre, où que l'on soit.
// Les fenêtres qui modifient s'ouvrent par-dessus ; en les fermant, on retrouve la fiche à jour.
let fiche=null,pile=[];
const lienF=(nom,txt=X(nom))=>`<button type="button" class="ouvrir" data-f="${esc(nom)}">${txt}</button>`;
const blocF=(a,b)=>`<div><dt>${a}</dt><dd>${b}</dd></div>`;
const CROIX=`<button type="button" class="croix" aria-label="${_t`Fermer`}">×</button>`;
tous('dialog').forEach(D=>new MutationObserver(()=>{if(D.firstChild&&!D.querySelector(':scope>.croix'))D.insertAdjacentHTML('afterbegin',CROIX)}).observe(D,{childList:true}));
document.addEventListener('click',e=>{const b=e.target.closest('[data-f],[data-n-f],.croix,.retour');if(!b)return;
 if(b.matches('.croix'))b.closest('dialog').close();else if(b.matches('.retour')){pile.pop();peindreF()}else ouvrirF(b.dataset.nF?{n:b.dataset.nF}:{nom:b.dataset.f})});
$('fiche').addEventListener('close',()=>{if(!$('fiche').open){pile=[];fiche=null}});
$('fiche').addEventListener('click',e=>{if(e.target===$('fiche'))$('fiche').close()});
async function donneesF(){if(!etat)etat=await api('api/etat?'+qp());if(ici!=='M'||!foyer)foyer=await api('api/maison?'+qp())}
async function ouvrirF(c){bulle();try{await donneesF()}catch(e){alert(_t`Lecture impossible : `+e.message);return}if(!$('fiche').open)pile=[];const h=pile.at(-1);if(h&&h.n===c.n&&h.nom===c.nom)pile.pop();pile.push(c);peindreF()}
// Après un changement : la page se recalcule, puis la fiche restée dessous montre le résultat.
async function apresF(nom,u,frais=false){if(!frais)await charger();if(!$('fiche').open)return;
 const h=pile.at(-1);if(h&&nom)pile[pile.length-1]={nom,u:u===undefined?h.u:u};
 try{await donneesF()}catch(e){$('fiche').close();return}peindreF()}
const memeU=(a,b)=>a.debut<=b.fin&&b.debut<=a.fin&&a.tableau===b.tableau;
function peindreF(){while(pile.length){if(rendreF(pile.at(-1))){const D=$('fiche');if(!D.open)D.showModal();D.scrollTop=0;if(fiche)montrerU();return}pile.pop()}$('fiche').close()}
function rendreF(c){fiche=null;const N=foyer.noeuds,n=c.n&&N.find(x=>x.id===c.n);if(c.n&&!n)return false;if(n&&n.genre!=='appareil')return ficheLieu([n]);
 if(c.nom?.startsWith('§')){const [,genre,nom]=c.nom.split('§');return ficheLieu(N.filter(x=>x.genre===genre&&x.nom.toLowerCase()===nom.toLowerCase()))}
 const nom=n?n.nom:c.nom,u=c.u,lieux=N.filter(x=>x.genre!=='appareil'&&(x.capteur===nom||x.nom===nom)),p=etat.postes.find(x=>x.nom===nom);
 if(!n&&etat.tableaux.includes(nom))return lieux.length?ficheLieu(lieux.slice(0,1)):fichePoste(p);
 // Les inconnus sont renumérotés d'un calcul à l'autre : même nom ne suffit pas, il faut la même trace.
 const g=[...etat.groupes,...etat.absents.map(a=>({...a,connu:true,absent:true}))].find(g=>g.nom===nom&&(g.connu||!u||g.phases===u.phases&&Math.abs(g.va-u.va)<.35*g.va));
 if(g)return ficheAppareil(g,u);
 // Les recharges importées s'appellent « Voiture » dans le classement, et sont rangées sous la borne dans la maison.
 const m=n||p?.genre==='sessions'&&N.find(x=>x.genre==='appareil'&&typeN(x)==='borne'&&x.kwh>0)||N.find(x=>x.genre==='appareil'&&x.nom===nom);
 if(m&&!(p&&m.nom===VOITURE))return ficheAppareil({nom:m.nom,connu:true,absent:true,noeud:m,lieu:lieuM(m)});
 if(u)return ficheAppareil({nom:u.nom,connu:u.connu,seul:true,phases:u.phases,v:u.v,va:u.va,kwh:u.kwh,tableau:u.tableau,lieu:u.tableau||'Maison',pistes:u.pistes||[],usages:[u]},u);
 return lieux.length?ficheLieu(lieux.slice(0,1)):p?fichePoste(p):false}
const teteF=(dessin,titre,sous,plus='')=>`<div class="tetea">${pile.length>1?`<button type="button" class="retour" aria-label="${_t`Retour`}">‹</button>`:''}${dessin}<div><h2>${titre}</h2><p class="n">${sous}</p>${plus}</div></div>`;
// L'appareil : ce qu'il a fait, ce que l'on peut corriger, ce qu'il coûte, quand il tourne, où il est rangé.
function ficheAppareil(g,u){const D=$('fiche'),k=g.seul?null:coutU(g),V=g.v?.reduce((a,b)=>a+b,0);let L=[...(g.usages||[])];
 if(u&&u.fin){const i=L.findIndex(x=>memeU(x,u));if(i<0){L.push(u);L.sort((a,b)=>b.debut-a.debut)}else if(u.en_cours)L[i]=u;else u=L[i]}
 if(L.length)fiche={g,L,k:Math.max(0,L.indexOf(u)),tout:false,vus:{}};
 const n=g.noeud||(g.connu?foyer.noeuds.find(x=>x.genre==='appareil'&&x.nom===g.nom):null),note=n&&infoM(n);
 D.innerHTML=teteF(picto(g.petit?PETITS:g.nom,g.connu||!!g.petit,'geant'),g.petit?_t`Petit appareil`:g.seul?nomU(u):X(g.nom),g.connu?X(g.lieu):g.petit?_t`Trop semblable à d'autres pour être nommé à coup sûr`:g.pistes.length?(g.sur?_t`Sans doute : `:_t`Peut-être : `)+g.pistes.map(X).join(', '):_t`Pas encore d'idée`,g.phases?badgeP(g.phases):'')+
 (g.connu?'':`<div class="actions"><button type="button" id="umod" class="${g.petit?'':'fort'}">${g.petit?_t`Lui donner un nom`:_t`C'est quoi ?`}</button></div>`)+
 (L.length?`<div class="navu"><button type="button" id="uavant" aria-label="${_t`Utilisation précédente`}">←</button><div id="uquand" role="status"></div><button type="button" id="uapres" aria-label="${_t`Utilisation suivante`}">→</button></div>
 <dl id="uchiffres"></dl><div class="seg" id="uvue"><button type="button" data-v="0" aria-pressed="true">${_t`Cet appareil`}</button><button type="button" data-v="1" aria-pressed="false">${_t`Toute la maison`}</button></div>
 <div id="ucourbe"></div><p class="n" id="ulu"></p>`:n?.kwh>0?`<dl class="chiffresu">${blocF(_t`Conso`,en(n.kwh,n.kwh<10?1:0))}${foyer.prix?blocF(_t`Coût`,eur(n.cout,2)):''}</dl>`:`<p class="n">${V?_t`Pas vu sur la période, ${va(V)}.`:_t`Pas encore reconnu dans les mesures`}</p>`)+
 (note&&!L.length?`<div class="note"><i class="info" aria-hidden="true">i</i><span><b>${note[0]}</b><span class="n">${note[1]}</span></span></div>`:'')+
 (g.connu?`<div class="actions">${g.noeud&&!(n.kwh>0)?`<button type="button" id="utest" class="fort">${_t`Identifier cet appareil`}</button>`:''}<button type="button" id="umod">${_t`Modifier`}</button><span id="ucor"></span></div>`:'')+`
 ${k?`<h3>${_t`Ce qu'il te coûte`}</h3><dl class="chiffresu">${k.mois?blocF(_t`Par mois`,k.mois)+blocF(_t`Par an`,k.an)+blocF(esc(periode.nom),k.c):blocF(depuisU(),k.c)}</dl><p class="n">${k.mois?_t`Au prix de ton contrat, hors abonnement, si tu continues à ce rythme. Un appareil surtout utilisé l'hiver ou l'été n'a pas le même coût toute l'année.`:_t`Au prix de ton contrat, hors abonnement. Le coût par mois et par an s'affichera après une semaine de mesures.`}</p>`:''}
 ${g.connu&&g.habitude?`<h3>${_t`Ses horaires`}</h3><p class="n">${horairesU(g.habitude)}</p>`:''}
 ${g.connu?`<h3>${_t`Sa place dans la maison`}</h3><div class="usage ${n?.parent?'clic':''}">${pictoType(n?.parent?typeN(foyer.noeuds.find(x=>x.id===n.parent)):'maison')}<span><b>${n?n.parent?lienN(foyer.noeuds.find(x=>x.id===n.parent)):_t`Tout en haut, sous le compteur`:_t`Pas encore rangé`}</b></span><button type="button" id="uranger">${n?_t`Déplacer`:_t`Ranger`}</button></div>`:''}
 ${L.length?`<h3>${_t`Dernières utilisations`}</h3><div class="listeu">${L.map((x,i)=>`<button type="button" data-k="${i}"><span><b>${jourU(x.debut)}, ${hms(x.debut)}</b>${x.doute?`<span class="n">${nomU(x)}</span>`:''}</span><span class="n">${x.en_cours?_t`toujours en marche`:dureeP(x.fin-x.debut)}<br>${en(x.kwh,x.kwh<10?2:1)}</span></button>`).join('')}</div>`:''}`;
 $('umod').onclick=()=>g.noeud?editer(n):g.seul?quoiU(u):corrigerG(g);if($('uranger'))$('uranger').onclick=()=>editer(n||{genre:'appareil',nom:g.nom,parent:null});
 if($('utest'))$('utest').onclick=()=>assistant({id:n.id,nom:n.nom,lieu:lieuM(n)});
 if(!L.length)return true;const aller=k=>{fiche.k=k;montrerU()};$('uavant').onclick=()=>aller(fiche.k+1);$('uapres').onclick=()=>aller(fiche.k-1);
 tous('[data-k]',D).forEach(b=>b.onclick=()=>{aller(+b.dataset.k);D.scrollTo({top:0,behavior:'smooth'})});
 $('uvue').onclick=e=>{const v=e.target.dataset.v;if(v){fiche.tout=v==='1';presse('uvue',v);courbeU()}};return true}
const lienN=n=>`<button type="button" class="ouvrir" data-n-f="${n.id}">${esc(chemin(n))}</button>`;
// Un tableau, un secteur ou une pièce : son total, puis ce qu'il contient. Une pièce sur deux tableaux réunit ses deux morceaux.
function ficheLieu(N){if(!N.length)return false;const n=N[0],t={kwh:0,cout:0},p=foyer.noeuds.find(x=>x.id===n.parent),reste={kwh:0,cout:0};
 N.forEach(x=>{t.kwh+=x.kwh;t.cout+=x.cout;reste.kwh+=x.propre[0];reste.cout+=x.propre[1]});const L=N.flatMap(x=>enfants(x.id)).sort((a,b)=>b.cout-a.cout||b.kwh-a.kwh);
 const D=$('fiche'),ligne=(dessin,nom,sous,x,c)=>`<div class="usage ${c}">${dessin}<span><b>${nom}</b><span class="n">${sous}</span></span><b>${x.kwh>0?valeur(x):'–'}</b></div>`;
 D.innerHTML=teteF(pictoType(typeN(n),'geant'),X(n.nom),GENRES[n.genre]+(p&&N.length===1?DP+esc(chemin(p)):''))+
 `<dl class="chiffresu">${blocF(_t`Conso`,en(t.kwh,t.kwh<10?1:0))}${foyer.prix?blocF(_t`Coût`,eur(t.cout,2)):''}${blocF(_t`Part de la maison`,nb(100*partM(t),0)+' %')}</dl><p class="n">${esc(periode.nom)}, ${n.mesure?_t`mesuré`:_t`estimé`}.</p>
 <div class="actions">${N.map(x=>`<button type="button" data-mod="${x.id}">${N.length>1?_t`Modifier « ${esc(chemin(x))} »`:_t`Modifier`}</button>`).join('')}<button type="button" id="lajout">${_t`Ajouter un appareil`}</button></div>
 <h3>${_t`Ce qu'il y a dedans`}</h3><div class="usages">${L.map(x=>ligne(dessinN(x),`<button type="button" class="ouvrir" data-n-f="${x.id}">${X(x.nom)}</button>`,x.kwh>0?sousM(x):_t`pas vu sur la période`,x,'clic')).join('')}${reste.kwh>.05&&L.length?ligne(pictoType(n.genre,'petit'),_t`Autres usages de ${X(n.nom)}`,_t`mesuré, pas encore détaillé`,reste,''):''}${L.length?'':`<p class="n">${_t`Rien pour l'instant.`}</p>`}</div>`;
 tous('[data-mod]',D).forEach(b=>b.onclick=()=>editer(N.find(x=>x.id===b.dataset.mod)));$('lajout').onclick=()=>editer({genre:'appareil',parent:n.id});return true}
// Ce qui n'est pas un appareil : veilles, petits usages, recharges importées, capteur sans tableau déclaré.
const EXPLIQUE={permanent:_t`Ce que ta maison consomme sans arrêt, de jour comme de nuit : box, veilles, ventilation, frigo. C'est estimé pendant les heures les plus calmes.`,reste:_t`Ce qui est trop petit ou trop bref pour être reconnu seul : lumières, télé, petits appareils. C'est ce qui reste du compteur une fois tout le reste retiré.`,sessions:_t`Mesuré par ta borne, recharge par recharge.`,'mesuré':_t`Mesuré par le capteur de ce tableau.`,petits:_t`Bouilloire, café, fer, sèche-cheveux : pour le Linky, ce sont presque les mêmes. Plutôt que de deviner, on les compte ensemble. Si l'un d'eux t'intéresse, ouvre-le et donne-lui un nom.`};
function fichePoste(p){if(!p)return false;$('fiche').innerHTML=teteF(picto(p.nom,true,'geant'),X(p.nom),SOURCES[p.genre]||'')+`<dl class="chiffresu">${blocF(_t`Conso`,en(p.kwh,p.kwh<10?1:0))}${etat.prix?blocF(_t`Coût`,eur(p.cout,2)):''}${blocF(_t`Part de la maison`,nb(100*p.part,0)+' %')}</dl><p class="n">${esc(periode.nom)}.</p>${EXPLIQUE[p.genre]?`<p>${EXPLIQUE[p.genre]}</p>`:''}`+
 (p.genre==='petits'?`<div class="usages">${petitsG().map(g=>`<div class="usage clic"><span><b>${lienF(g.nom,_t`Petit appareil`+', '+va(g.va))}</b><span class="n">${_t`${g.nb} fois`}${g.usages.length?', '+_t`la dernière ${quandU(g.usages[0].debut)}`:''}</span>${badgeP(g.phases)}</span><b>${en(g.kwh,2)}</b></div>`).join('')}</div>`:'')+(p.genre==='permanent'?bilanC():'');brancherC($('fiche'));return true}
const petitsG=()=>etat.groupes.filter(g=>g.petit);
async function montrerU(){const f=fiche,k=f.k,L=f.L,u=L[k],D=$('fiche'),bloc=(a,b)=>`<div><dt>${a}</dt><dd>${b}</dd></div>`,p=prixkwh();
 $('uavant').disabled=k>=L.length-1;$('uapres').disabled=!k;tous('[data-k]',D).forEach(b=>b.setAttribute('aria-current',+b.dataset.k===k));
 const autre=!u.en_cours&&jourU(u.fin)!==jourU(u.debut)?jourU(u.fin)+', ':'';
 $('uquand').innerHTML=`<span class="n">${new Date(u.debut*1000).toLocaleDateString(LOC,{...TZ,weekday:'long',day:'numeric',month:'long'})}</span><b>${hms(u.debut)} → ${u.en_cours?_t`toujours en marche`:autre+hms(u.fin)}</b>`;
 $('uchiffres').innerHTML=bloc(_t`Durée`,dureeP(u.fin-u.debut))+bloc(_t`Conso`,en(u.kwh,u.kwh<10?2:1))+bloc(_t`Puissance`,va(u.va))+(p?bloc(_t`Coût`,u.kwh*p<.01?'< '+eur(.01,2):eur(u.kwh*p,2)):'');
 if(u.connu&&$('ucor')){$('ucor').innerHTML=boutonU(u,k);$('ucor').firstChild.onclick=()=>quoiU(u)}
 if(!f.vus[k]){$('ucourbe').innerHTML=`<p class="n">${_t`Chargement…`}</p>`;$('ulu').textContent='';
  try{f.vus[k]=await api(`api/signal?debut=${u.debut}&fin=${u.fin}&tableau=${encodeURIComponent(u.tableau)}&phases=${encodeURIComponent(f.g.phases)}`)}catch(e){if(fiche===f&&f.k===k&&$('ucourbe'))$('ucourbe').innerHTML=`<p class="n">${esc(e.message)}</p>`;return}}
 if(fiche===f&&f.k===k)courbeU()}
function courbeU(){const E=$('ucourbe'),f=fiche,d=f?.vus[f.k],W=E?.clientWidth;if(!d||!W)return;
 const P=d.points.filter(Boolean);if(!P.length){E.innerHTML=`<p class="n">${_t`Pas de mesures à ce moment-là.`}</p>`;return}
 const H=230,X0=44,q=f.tout?1:2,N=etat.nb,u=f.L[f.k],T0=P[0][0],T1=Math.max(T0+60,P[P.length-1][0]+d.pas),x=t=>X0+(W-6-X0)*(t-T0)/(T1-T0),som=p=>p[q].reduce((a,b)=>a+b,0),m=Math.max(300,...P.map(som)),y=v=>H-26-(H-42)*v/m,z=t=>Math.max(X0,Math.min(W-6,x(t)));
 let s=`<rect x="${z(u.debut)}" y="10" width="${Math.max(2,z(u.fin)-z(u.debut))}" height="${H-36}" rx="6" fill="var(--doux)"/>`+grille(m,y,X0,W-6,v=>m<1000?nb(v,0):nb(v/1000))+`<text x="${X0-7}" y="9" text-anchor="end">${m<1000?'VA':'kVA'}</text>`;
 // En escalier : chaque mesure vaut jusqu'à la suivante, sans pente inventée.
 const blocs=[[]];d.points.forEach(p=>p?blocs[blocs.length-1].push(p):blocs.push([]));
 for(const b of blocs.filter(b=>b.length)){const bas=b.map(()=>0);for(let i=0;i<N;i++){if(!b.some(p=>p[q][i]))continue;const L=v=>b.flatMap((p,k)=>{const fin=k<b.length-1?b[k+1][0]:p[0]+d.pas;return [[x(p[0]),y(v(k))],[x(fin),y(v(k))]]}).map(c=>c[0].toFixed(1)+' '+c[1].toFixed(1)),haut=L(k=>bas[k]+b[k][q][i]),pied=L(k=>bas[k]);
  s+=`<path d="M${haut.join('L')}L${pied.reverse().join('L')}Z" fill="var(${S[i]})" fill-opacity=".88"/>`;b.forEach((p,k)=>bas[k]+=p[q][i])}}
 const D=T1-T0,pas=[15,30,60,120,300,600,900,1800,3600,7200,10800,21600,43200,86400].find(v=>D/v<=(W<420?4:7))||172800,decal=new Date(T0*1000).toLocaleTimeString('en-GB',{...TZ}).split(':').reduce((a,b)=>a*60+ +b,0);
 for(let t=T0+(pas-decal%pas)%pas;t<T1;t+=pas)if(x(t)>X0+14&&x(t)<W-26)s+=`<line x1="${x(t)}" x2="${x(t)}" y1="${H-26}" y2="${H-21}" stroke="var(--t2)"/><text x="${x(t)}" y="${H-7}" text-anchor="middle">${pas<60?hms(t):hm(t)}</text>`;
 s+=`<line id="ucur" y1="10" y2="${H-26}" stroke="var(--t)" stroke-dasharray="3 3" visibility="hidden"/>`;
 E.innerHTML=graphe(W,H,_t`Consommation pendant cette utilisation`,s)+(N>1?`<p class="n legp">${[0,1,2].filter(i=>P.some(p=>p[q][i])).map(i=>`<span><i style="background:var(${S[i]})"></i>${X('Phase '+(i+1))}</span>`).join('')}</p>`:'');
 const G=E.firstChild,repos=()=>{$('ucur').setAttribute('visibility','hidden');$('ulu').textContent=f.tout?_t`Tout ce que mesure le compteur à ce moment-là.`:_t`Sa part seule, estimée : ce que les autres appareils ajoutent en même temps est retiré. Pour tout voir, touche « Toute la maison ».`};repos();
 G.onpointerleave=e=>{if(e.pointerType==='mouse')repos()};G.onpointerdown=G.onpointermove=e=>{const t=T0+(e.clientX-G.getBoundingClientRect().left-X0)/(W-6-X0)*D,p=P.reduce((a,b)=>Math.abs(b[0]+d.pas/2-t)<Math.abs(a[0]+d.pas/2-t)?b:a);
  $('ucur').setAttribute('x1',x(p[0]));$('ucur').setAttribute('x2',x(p[0]));$('ucur').setAttribute('visibility','visible');const A=[0,1,2].filter(i=>p[q][i]);$('ulu').innerHTML=`<b>${hms(p[0])}${DP}${va(som(p))}</b>`+(N>1&&A.length>1?' · '+A.map(i=>`${X('Phase '+(i+1))} ${va(p[q][i])}`).join(' · '):'')}}
function tableau(){
 const rangs=[...etat.groupes,...etat.absents.map(a=>({...a,connu:true,tableau:'',absent:true}))],bloc=(a,b)=>`<div><dt>${a}</dt><dd>${b}</dd></div>`;
 const carte=(g,i)=>{const m=g.absent?1:Math.max(...g.heures)||1;return `<article class="appareil clic"><div class="haut">${picto(g.nom,g.connu)}<span>${lienF(g.nom)}<span class="n">${g.connu?X(g.lieu):g.pistes.length?(g.sur?_t`Sans doute : `:_t`Peut-être : `)+`<b>${g.pistes.map(X).join(', ')}</b>`:_t`Pas encore d'idée`}</span></span></div>${g.absent?'':badgeP(g.phases)}`+
  (g.absent?`<p class="n">${_t`Pas vu sur la période, ${va(g.v.reduce((a,b)=>a+b,0))}.`}</p>`:`<dl>${bloc(_t`Conso`,en(g.kwh,g.kwh<10?1:0))}${bloc(_t`Puissance`,va(g.va))}${bloc(_t`Durée`,duree(g.duree))}</dl><svg class="heures" data-g="${i}" viewBox="0 0 240 36" preserveAspectRatio="none" role="img" aria-label="${_t`Répartition sur 24 heures`}">${g.heures.map((v,h)=>`<rect x="${h*10+1}" y="${35-33*v/m}" width="8" height="${Math.max(1.5,33*v/m)}" rx="2" fill="var(--s1)" opacity="${v?1:.25}"/>`).join('')}</svg><span class="n">${_t`De 0 h à minuit. ${g.nb} fois.`}</span>${g.connu?'':`<span class="n">${_t`Indices : `}${esc(g.indices.join(', '))}.</span>`}`)+
  (k=>k?`<p class="n vuu">${k.mois?_t`<b>${k.mois}</b> par mois, <b>${k.an}</b> par an`:`<b>${k.c}</b> ${depuisU()}`}</p>`:'')(coutU(g))+
  (!g.connu&&g.usages?.length?`<p class="n vuu">${_t`Vu`}${DP}<b>${g.usages.slice(0,3).map(u=>quandU(u.debut)).join(' · ')}</b></p>`:'')+(double(g).length?`<p class="n">${_t`Regroupe ${double(g).length+1} fiches`}</p>`:'')+
  `<div class="duob">${g.connu?'':`<button data-i="${i}" class="fort">${_t`C'est quoi ?`}</button>`}<button data-f="${esc(g.nom)}">${_t`Détail`}</button></div></article>`};
 // « Reconnu » est réservé à ce qui porte un nom ; le reste n'est qu'une puissance repérée dans le signal.
 const T=rangs.map((g,i)=>[g,carte(g,i)]),connus=T.filter(([g])=>g.connu),autres=T.filter(([g])=>!g.connu&&!g.petit),P=petitsG(),pp=etat.postes.find(p=>p.genre==='petits');
 $('appareils').innerHTML=(connus.map(x=>x[1]).join('')||`<p class="n">${_t`Aucun pour l'instant : un appareil est reconnu une fois que tu lui as donné un nom.`}</p>`)+
  (P.length&&pp?`<article class="appareil clic"><div class="haut">${picto(PETITS)}<span>${lienF(PETITS)}<span class="n">${SOURCES.petits}</span></span></div><dl>${bloc(_t`Conso`,en(pp.kwh,pp.kwh<10?1:0))}${etat.prix?bloc(_t`Coût`,eur(pp.cout,2)):''}${bloc(_t`Repérés`,P.length)}</dl><div class="duob"><button data-f="${PETITS}">${_t`Détail`}</button></div></article>`:'');
 $('inconnus').innerHTML=autres.map(x=>x[1]).join('');$('blocinconnus').hidden=!autres.length;
 tous('#inconnus [data-i]').forEach(b=>b.onclick=()=>corrigerG(rangs[b.dataset.i]));
 tous('svg.heures').forEach(s=>{s.onpointerleave=e=>{if(e.pointerType==='mouse')bulle()};
  s.onpointermove=s.onpointerdown=e=>{const b=s.getBoundingClientRect(),h=Math.max(0,Math.min(23,Math.floor((e.clientX-b.left)/b.width*24)));tous('.heures .vise').forEach(r=>r.classList.remove('vise'));s.children[h].classList.add('vise');bulle(e,heureCarte(rangs[s.dataset.g],h))};
  s.onclick=e=>{if(e.pointerType==='touch')return;const b=s.getBoundingClientRect(),g=rangs[s.dataset.g],u=g.usages?.find(u=>dansHeure(u,Math.floor((e.clientX-b.left)/b.width*24)));if(u){bulle();ouvrirF({nom:g.nom,u})}}});
 corrigees();appris()}

// Doublons : une fiche en rejoint une autre, et peut en ressortir.
const double=g=>g.connu?etat.doublons.filter(x=>x.avec===g.nom):[],signalU=l=>etat.tableaux.includes(l)?l:'';
const nomDouble=x=>{if(!x.anonyme)return X(x.nom);const m=Math.max(...x.v);return `${va(x.v.reduce((a,b)=>a+b,0))}, ${phasesU(x.v.map((p,i)=>p>=.25*m?i+1:0).filter(Boolean).join('+'))}`};
// Un inconnu se nomme, un appareil connu se modifie : le même bouton au même endroit.
const corrigerG=g=>g.connu?modifier(g):quoiU(g.usages?.[0]||{...g,debut:0,fin:0},g);
function modifier(g){const D=$('saisie'),autres=[...etat.groupes.filter(x=>x.connu),...etat.absents].filter(x=>x.nom!==g.nom&&signalU(x.lieu)===signalU(g.lieu)).map(x=>x.nom),L=double(g);
 D.innerHTML=`<div class="tetea"><span id="apercu">${picto(g.nom,true)}</span><div><h2>${_t`Modifier « ${X(g.nom)} »`}</h2><p class="n">${_t`Le picto suit le nom : essaie « Four », « Clim salon » ou « Lave-linge ».`}</p></div></div><form style="display:block"><label>${_t`Nom`}<input name="nom" maxlength="40" required value="${esc(g.nom)}"></label>${menu('lieu',_t`Tableau`,lieuxConnus(),nomT(g.tableau||g.lieu),!!g.tableau||etat.ranges.includes(g.nom))}${g.tableau?`<p class="n">${_t`Mesuré par le capteur de ce tableau.`}</p>`:etat.ranges.includes(g.nom)?`<p class="n">${_t`Son tableau se change dans Ma maison.`}</p>`:''}<p class="n" role="alert"></p><div class="actions"><button class="fort">${_t`Enregistrer`}</button><button type="button" class="fermer">${_t`Annuler`}</button><button type="button" class="oubli discret">${_t`Oublier`}</button></div></form>
 <div class="plusu"><h3>${_t`Un doute ?`}</h3><p class="n">${_t`Allume puis éteins l'appareil : en deux minutes, tu sais si c'est bien lui.`}</p><button type="button" id="testerm">${_t`Refaire l'identification`}</button></div>
 ${autres.length?`<div class="plusu"><h3>${_t`C'est le même appareil que…`}</h3><p class="n">${_t`Les deux fiches n'en feront plus qu'une. Tu pourras les séparer.`}</p><div class="choixu petits">${autres.map(n=>`<button type="button" data-avec="${esc(n)}">${picto(n,true,'petit')}<span>${X(n)}</span></button>`).join('')}</div></div>`:''}
 ${L.length?`<div class="plusu"><h3>${_t`Fiches regroupées ici`}</h3><div class="usages">${L.map((x,i)=>`<div class="usage"><span><b>${nomDouble(x)}</b></span><button type="button" data-sep="${i}">${_t`Séparer`}</button></div>`).join('')}</div></div>`:''}`;
 const F=D.querySelector('form'),dire=t=>D.querySelector('[role=alert]').textContent=t;F.nom.oninput=()=>$('apercu').innerHTML=picto(F.nom.value,!!F.nom.value.trim());D.querySelector('.fermer').onclick=()=>D.close();
 const agir=async(u,d,retour=g.nom)=>{tous('button',D).forEach(b=>b.disabled=true);dire(_t`Calcul…`);try{await envoyer(u,d);D.close();await apresF(retour)}catch(e){tous('button',D).forEach(b=>b.disabled=false);dire(_t`Non enregistré : `+e.message)}};
 F.onsubmit=e=>{e.preventDefault();const deja=autres.find(n=>n.toLowerCase()===F.nom.value.trim().toLowerCase());deja?rejoindre(deja):agir('api/nommer',{ancien:g.nom,v:g.v,variable:g.variable,nom:F.nom.value,tableau:g.tableau||brut(F.lieu.value)},F.nom.value.trim())};
 const rejoindre=avec=>agir('api/fusionner',{nom:g.nom,avec},avec);
 tous('[data-avec]',D).forEach(b=>b.onclick=()=>rejoindre(b.dataset.avec));tous('[data-sep]',D).forEach(b=>b.onclick=()=>agir('api/fusionner',{separer:L[b.dataset.sep].nom}));
 $('testerm').onclick=()=>{D.close();assistant({nom:g.nom,lieu:g.tableau||g.lieu})};
 D.querySelector('.oubli').onclick=()=>confirm(_t`Oublier « ${g.nom} » ? Ses mesures sont conservées, il redeviendra un appareil à identifier.`)&&agir('api/oublier',{nom:g.nom});
 D.showModal()}

// Assistant : on éteint l'appareil, on l'allume, on l'éteint de nouveau, et le programme cherche ce qui a bougé.
// La trace défile en direct pour que l'on voie soi-même la marche apparaître.
let essai=0;
const prixkwh=()=>{const k=etat.postes.reduce((s,p)=>s+p.kwh,0);return etat.prix&&k?etat.postes.reduce((s,p)=>s+p.cout,0)/k:0};
// Ce que coûte un appareil, heure par heure au prix du contrat. Un mois et une année ne se déduisent qu'après une semaine de mesures.
function coutU(g){const n=etat.jours.length;if(!etat.prix||g.absent||!n)return null;
 const p=g.tableau?null:etat.postes.find(p=>p.nom===g.nom),c=p?p.cout:g.kwh*prixkwh(),e=x=>x&&x<.01?'< '+eur(.01,2):eur(x,x<10?2:0);
 return {c:e(c),...n<RECUL?{}:{mois:e(c/n*30),an:e(c/n*365)}}}
const depuisU=()=>!/^jours/.test(periode.q)?esc(periode.nom):_t`depuis le ${dl(etat.premier>etat.du?etat.premier:etat.du)}`;
const TRACE=100;    // s visibles
function dessinTrace(E,P,bas,t){const W=480,H=150,B=H-8,vus=P.filter(p=>p[0]>t-TRACE-70);if(!vus.length){E.innerHTML='';return}
 // L'échelle suit ce qui est visible : sinon une ampoule disparaît dans le total de la maison.
 const V=vus.map(p=>p[1]),bas0=Math.min(...V),haut0=Math.max(...V),marge=Math.max(60,(haut0-bas0)*.18),lo=Math.max(0,bas0-marge),hi=haut0+marge,x=s=>W-14-(t-s)/TRACE*(W-14),y=v=>B-(v-lo)/(hi-lo)*(B-26);let d='',av=null;
 for(const p of vus){d+=av===null?`M${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`:`H${x(p[0]).toFixed(1)}V${y(p[1]).toFixed(1)}`;av=p[1]}
 const X=x(t),Y=y(av),saut=bas===null?0:moyen(P,t,10)-bas;d+=`H${X.toFixed(1)}`;
 E.innerHTML=`<defs><linearGradient id="gtrace" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--s1)" stop-opacity=".38"/><stop offset="1" stop-color="var(--s1)" stop-opacity="0"/></linearGradient></defs><path d="${d}V${B}H${x(vus[0][0]).toFixed(1)}Z" fill="url(#gtrace)"/><path d="${d}" fill="none" stroke="var(--s1)" stroke-width="3" stroke-linejoin="round"/>`+
  (bas===null?'':`<line x1="0" x2="${W}" y1="${y(bas)}" y2="${y(bas)}" stroke="var(--t2)" stroke-dasharray="4 5"/>`)+
  (saut>=SAUTMIN?`<line x1="${X}" x2="${X}" y1="${y(bas)}" y2="${Y}" stroke="var(--s6)" stroke-width="4" stroke-linecap="round"/><text x="${X-12}" y="${Math.max(18,Y-10)}" text-anchor="end" class="sautv">+${va(saut)}</text>`:'')+
  `<circle class="onde" cx="${X}" cy="${Y}" r="6" fill="var(--s1)"/><circle cx="${X}" cy="${Y}" r="6" fill="var(--s1)" stroke="var(--carte)" stroke-width="2.500"/>`}
const SAUTMIN=40;
const moyen=(P,t,s)=>{const L=P.filter(p=>p[0]>=t-s);return L.length?L.reduce((a,p)=>a+p[1],0)/L.length:P.at(-1)[1]};
// L'interrupteur montre le geste une seule fois, puis reste en place : pendant la mesure, plus rien ne bouge.
const geste=(nom,marche,agir=false)=>`<div class="geste ${marche===null?'fini':marche?'marche':'arret'} ${agir?'agir1':''}" aria-hidden="true">${picto(nom,true,'geant')}<svg viewBox="0 0 120 20"><path class="cable" d="M2 10H118"/><path class="courant" d="M2 10H118"/></svg><span class="inter"><i></i></span>${marche===null?'':`<b class="pos">${marche?_t`ALLUMÉ`:_t`ÉTEINT`}</b>`}</div>`;
async function assistant(cible=null){
 const D=$('assist'),n=++essai,vivant=()=>n===essai&&D.open;let nom=cible?.nom||'',lieu=cible?.lieu||'Maison',lent=false,fin=['eclairage','uv'].includes(typePicto(nom)),temps=[],points=[],bas=null,decal=0,compte=0;
 const cadre=(etape,corps)=>{const trace=etape>0;
  if(!D.querySelector('.tracevue')||!trace)D.innerHTML=`<div id="acorps"></div>${trace?`<figure class="tracevue"><figcaption><span>${_t`Puissance de la maison, en direct`}</span><b id="tval"></b></figcaption><svg viewBox="0 0 480 150" role="img" aria-label="${_t`Puissance de la maison, en direct`}"></svg></figure>`:''}<div id="abas"></div>`;
  $('acorps').innerHTML=(trace?`<ol class="etapes" style="grid-template-columns:repeat(${fin?8:4},1fr)">${(fin?Array(8).fill(''):[_t`Éteindre`,_t`Allumer`,_t`Éteindre`,_t`Résultat`]).map((t,i)=>`<li class="${i+1<etape?'faite':i+1===etape?'ici':''}" ${i+1===etape?'aria-current="step"':''}>${t}</li>`).join('')}</ol>`:'')+corps};
 const bas_=h=>{$('abas').innerHTML=inter()+`<div class="actions">${h}<button type="button" class="fermer">${_t`Annuler`}</button></div>`;brancher()};
 const inter=()=>etat.interrupteurs.length?`<p class="n">${_t`Maison fictive, actionne ici :`}</p><div class="actions" style="margin-top:4px">${etat.interrupteurs.map(x=>`<button type="button" data-int="${esc(x.nom)}">${esc(x.nom)}${DP}${x.marche?_t`allumé`:_t`éteint`}</button>`).join('')}</div>`:'';
 const brancher=()=>{const f=D.querySelector('.fermer');if(f)f.onclick=()=>D.close();
  D.querySelectorAll('[data-int]').forEach(b=>b.onclick=async()=>{const x=etat.interrupteurs.find(x=>x.nom===b.dataset.int);etat.interrupteurs=(await envoyer('api/interrupteur',{nom:x.nom,marche:!x.marche})).interrupteurs;
   D.querySelectorAll('[data-int]').forEach(b=>{b.textContent=b.dataset.int+DP+(etat.interrupteurs.find(x=>x.nom===b.dataset.int).marche?_t`allumé`:_t`éteint`)})})};
 const simple=(titre,corps,h)=>{D.innerHTML=`<h2>${titre}</h2>${corps}<div class="actions">${h}<button type="button" class="fermer">${_t`Fermer`}</button></div>`;brancher();if($('re'))$('re').onclick=debut};
 const erreur=e=>vivant()&&simple(_t`Identification interrompue`,`<p>${esc(e.message)}</p>`,`<button class="fort" id="re">${_t`Recommencer`}</button>`);
 const lire=async()=>{const d=await api('api/direct?trace=1');if(!d.ts||d.heure-d.ts>90)throw new Error(_t`Le compteur ne transmet plus de mesures.`);decal=d.heure-Date.now()/1000;
  const vus=new Map(points.map(p=>[p[0],p]));d.trace.forEach(p=>vus.set(p[0],p));points=[...vus.values()].sort((a,b)=>a[0]-b[0]).slice(-400);return d};
 const ensuite=ms=>new Promise(r=>setTimeout(r,ms));
 // La lecture et le dessin tournent tant que la fenêtre est ouverte ; le tracé glisse entre deux mesures.
 const suivre=async()=>{while(vivant()){try{await lire()}catch(e){}await ensuite(1500)}};
 const calme=matchMedia('(prefers-reduced-motion:reduce)').matches;let image=0;
 const animer=t=>{if(!vivant())return;if(t-image>(calme?1500:60)){image=t;const E=D.querySelector('.tracevue svg');if(E&&points.length){dessinTrace(E,points,bas,Date.now()/1000+decal);$('tval').textContent=va(points.at(-1)[1])}}requestAnimationFrame(animer)};
 function debut(){temps=[];bas=null;D.innerHTML='';
  cadre(0,`${cible?`<div class="tetea">${picto(nom,true,'geant')}<div><h2>${_t`Identifier « ${esc(nom)} »`}</h2><p class="n">${_t`À chaque geste, tu attends que le compte à rebours finisse.`}</p></div></div>`:`<h2>${_t`Identifier un appareil`}</h2><p>${_t`À chaque geste, tu attends que le compte à rebours finisse.`}</p>`}<ol class="plan3"><li>${_t`Tu éteins, tu attends`}</li><li>${_t`Tu allumes, tu attends`}</li><li>${_t`Tu éteins, tu attends`}</li></ol><form id="f1" style="display:block">${cible?'':`<label>${_t`Nom`}<input name="nom" maxlength="40" required value="${esc(nom)}" placeholder="${_t`Clim chambre`}"></label>${menu('lieu',_t`Tableau, si tu le connais`,lieuxConnus(),nomT(lieu))}`}<label><input type="checkbox" name="lent" ${lent?'checked':''}>${_t` Met du temps à démarrer (clim, pompe à chaleur, lave-linge)`}</label><label><input type="checkbox" name="fin" ${fin?'checked':''}>${_t` Lumière ou petit appareil : trois allumages, plus précis`}</label><p class="n">${_t`N'allume et n'éteins rien d'autre pendant l'essai.`} <span id="dureee"></span></p></form>`);
  const F1=$('f1'),duree=()=>{$('dureee').textContent=F1.fin.checked?_t`Compte environ trois minutes.`:F1.lent.checked?_t`Compte environ sept minutes.`:_t`Compte environ deux minutes.`};
  F1.fin.onchange=()=>{if(F1.fin.checked)F1.lent.checked=false;duree()};F1.lent.onchange=()=>{if(F1.lent.checked)F1.fin.checked=false;duree()};if(F1.nom&&!cible)F1.nom.oninput=()=>{if(['eclairage','uv'].includes(typePicto(F1.nom.value))){F1.fin.checked=true;F1.lent.checked=false;duree()}};duree();
  $('abas').innerHTML=`<div class="actions"><button class="fort" form="f1">${_t`Commencer`}</button><button type="button" class="fermer">${_t`Annuler`}</button></div>`;brancher();
  $('f1').onsubmit=async e=>{e.preventDefault();const f=e.target;if(!cible){nom=f.nom.value.trim();lieu=brut(f.lieu.value.trim())||'Maison'}lent=f.lent.checked;fin=f.fin.checked;if(!nom)return;
   try{await lire();demander(1)}catch(err){erreur(err)}}}
 const dernier_=()=>fin?7:3,etapeN=k=>{const marche=k%2===0;return {marche,s:fin?20:marche?(lent?240:25):lent?60:25,bouton:marche?_t`C'est allumé`:_t`C'est éteint`,
  titre:marche?_t`Allume « ${esc(nom)} »`:k===dernier_()?_t`Éteins « ${esc(nom)} » une dernière fois`:_t`Éteins « ${esc(nom)} »`,
  aide:marche?_t`À pleine puissance si tu peux : la courbe doit monter.`:k===1?_t`Coupe-le pour de bon, pas seulement en veille.`:_t`On vérifie que la courbe redescend d'autant.`}};
 const compteur=k=>fin?` <small>${_t`${k} sur ${dernier_()}`}</small>`:'';
 // Deux écrans par étape, bien distincts : « À toi » (un geste, un bouton), puis « Attends » (un compte à rebours, aucun geste).
 function demander(k){const E=etapeN(k);if(k>1)navigator.vibrate?.([120,80,120]);
  cadre(k,`<p class="role toi">${_t`À toi`}${compteur(k)}</p>${geste(nom,E.marche,true)}<h2>${E.titre}</h2><p class="n">${E.aide}</p>`);bas_(`<button class="fort" id="fait">${E.bouton}</button>`);
  $('fait').onclick=async()=>{try{if(await mesurer(k,E)){temps.push((await lire()).heure);if(k===1)bas=moyen(points,Date.now()/1000+decal,20);k<dernier_()?demander(k+1):await resultat()}}catch(err){erreur(err)}}}
 async function mesurer(k,E){const total=E.s;cadre(k,`<p class="role attends">${_t`Attends`}${compteur(k)}</p><div class="attente2">${geste(nom,E.marche)}<div class="rebours" role="timer"><svg viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="44"/><circle class="fil" cx="50" cy="50" r="44" pathLength="100" style="animation-duration:${total}s"/></svg><b id="reste">${total}</b></div></div><h2>${E.marche?_t`Laisse-le allumé`:_t`Laisse-le éteint`}</h2><p class="n" id="vu">${_t`Ne touche à rien, je mesure. Je te dirai quand agir.`}</p>`);bas_('');
  for(let s=total;s>0;s--){if(!vivant())return false;$('reste').textContent=s;const d=bas===null?0:moyen(points,Date.now()/1000+decal,10)-bas;
   if(total-s>8&&E.marche&&d>=SAUTMIN)$('vu').innerHTML=`<b class="bien">✓ ${_t`On le voit : +${va(d)}`}</b>`;else if(total-s>12&&k>1&&!E.marche&&Math.abs(d)<SAUTMIN)$('vu').innerHTML=`<b class="bien">✓ ${_t`La courbe est redescendue`}</b>`;await ensuite(1000)}
  return vivant()}
 async function resultat(){
  const r=await envoyer('api/identifier',{temps,eteint:true});if(!vivant())return;
  const pb={rien:_t`Il consomme sans doute moins de ${va(r.limite)} : ta maison varie toute seule d'autant en ce moment, on ne peut pas le distinguer. Pour des lumières, refais l'essai avec toutes celles de la pièce en même temps.`+(fin?' '+_t`Rien d'inquiétant : il reste compté dans le total.`:'<br><br>'+_t`Tu peux aussi essayer avec trois allumages : on voit alors deux fois plus petit.`),instable:_t`La mise en marche et l'arrêt ne se ressemblent pas : un autre appareil a sans doute changé en même temps, ou celui-ci démarre doucement.`,plusieurs:_t`Deux tableaux ont bougé en même temps : impossible de trancher.`}[r.etat];
  if(pb){simple(_t`Pas de résultat sûr`,`<p>${pb}</p>`,r.etat==='rien'&&!fin?`<button class="fort" id="re3">${_t`Essayer avec trois allumages`}</button><button id="re">${_t`Recommencer`}</button>`:`<button class="fort" id="re">${_t`Recommencer`}</button>`);if($('re3'))$('re3').onclick=()=>{fin=true;lent=false;debut()};return}
  const ph=!r.phases?'':', '+(r.phases.length>1?_t`phases ${r.phases.replaceAll('+',', ')}`:_t`phase ${r.phases}`),ou=r.tableau||lieu,L=[];
  if(r.tableau)L.push(r.tableau===lieu?_t`Le capteur confirme qu'il est sur le tableau ${esc(r.tableau)}.`:_t`Le capteur montre qu'il est sur le tableau <b>${esc(r.tableau)}</b>, pas sur ${esc(lieu)}. Ce sera corrigé.`);
  else if(etat.tableaux.includes(lieu)){L.push(_t`Il n'est pas sur le tableau ${esc(lieu)} : son capteur n'a rien vu. Il sera rattaché à Maison.`)}
  const fiche=[...etat.groupes.filter(g=>g.connu),...etat.absents].find(g=>g.nom===nom);
  if(fiche)L.push(r.deja?.connu&&r.deja.nom===nom?`<b class="bien">✓ ${_t`C'est bien lui : même signal que sur sa fiche.`}</b>`:_t`Ce n'est pas ce que dit sa fiche : elle indique ${va(fiche.v.reduce((a,b)=>a+b,0))}, ${phasesU(fiche.v.map((p,i)=>p>=.25*Math.max(...fiche.v)?i+1:0).filter(Boolean).join('+'))}. Enregistre pour la corriger.`);
  if(!r.suivi)L.push((prixkwh()?_t`Allumé 5 h par jour, il coûte environ ${eur(r.va/1000*5*365*prixkwh(),0)} par an.`+' ':'')+_t`Sous 300 VA, le Linky ne peut pas le suivre seul au quotidien. C'est normal : sa consommation reste comptée dans le total de la maison.`);
  else if(r.deja&&r.deja.connu&&r.deja.nom!==nom)L.push(_t`Attention : ce signal ressemble à « ${esc(r.deja.nom)} ». Les deux seront confondus.`);
  else if(r.deja&&!r.deja.connu)L.push(_t`Il correspond à « ${X(r.deja.nom)} », déjà vu ${r.deja.nb} fois : son historique sera repris.`);
  cadre(dernier_()+1,`${geste(nom,null)}<h2>${_t`« ${esc(nom)} » : ${va(r.va)}`+ph}</h2>${L.map(l=>`<p>${l}</p>`).join('')}${r.suivi?`<p class="n">${_t`Cela correspond-il à l'appareil ?`}</p>`:''}`);
  $('abas').innerHTML=`<div class="actions">${r.suivi?`<button class="fort" id="ok">${_t`Oui, enregistrer`}</button>`:cible?.id?`<button class="fort" id="noterva">${_t`Garder cette puissance`}</button>`:''}<button id="re">${_t`Recommencer`}</button><button class="fermer">${_t`Fermer`}</button></div>`;brancher();
  $('re').onclick=debut;
  if($('noterva'))$('noterva').onclick=async()=>{$('noterva').disabled=true;try{await garder(foyer.noeuds.map(o=>o.id===cible.id?{...o,va:Math.round(r.va)}:o));D.close()}catch(err){erreur(err)}};
  if(r.suivi)$('ok').onclick=async()=>{$('ok').disabled=true;$('ok').textContent=_t`Calcul…`;const connu=[...etat.groupes.filter(g=>g.connu),...etat.absents].some(g=>g.nom===nom);
   const place=r.tableau||(etat.tableaux.includes(ou)?'Maison':ou);
   try{await envoyer('api/nommer',{nom,ancien:connu?nom:null,v:r.deja&&!r.deja.connu?r.deja.v:r.v,tableau:place});D.close();await apresF(nom)}catch(err){erreur(err)}}}
 D.innerHTML=`<p class="n">${_t`Calcul…`}</p>`;D.showModal();
 try{if(!etat)etat=await api('api/etat?'+qp());if(!vivant())return;debut();suivre();requestAnimationFrame(animer)}catch(e){erreur(e)}}
$('ident').onclick=()=>etat&&assistant();

function choisir(v){vue=v;presse('vue',v);if(dernier)courbe(dernier)}
$('vue').onclick=e=>e.target.dataset.v&&choisir(e.target.dataset.v);choisir('tableaux');
const pas=n=>()=>{const js=etat.jours.map(j=>j.jour);jour=js[js.indexOf(jour)+n]||jour;chargerJour()};
$('avant').onclick=pas(-1);$('apres').onclick=pas(1);
// Période : des raccourcis en un geste, ou deux dates.
let periode={nom:_t`30 derniers jours`,q:'jours=30'};const qp=()=>periode.q;
const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
function raccourcis(){const d=new Date(),a=d.getFullYear(),m=d.getMonth(),mois=x=>x.toLocaleDateString(LOC,{month:'long'}),e=(nom,sous,du,au)=>({nom,sous,q:`du=${iso(du)}&au=${iso(au)}`}),h=new Date(a,m,d.getDate()-1);
 return [e(_t`Hier`,h.toLocaleDateString(LOC,{weekday:'long',day:'numeric'}),h,h),{nom:_t`7 derniers jours`,sous:_t`une semaine`,q:'jours=7'},{nom:_t`30 derniers jours`,sous:_t`un mois glissant`,q:'jours=30'},{nom:_t`90 derniers jours`,sous:_t`un trimestre`,q:'jours=90'},
  e(_t`Ce mois-ci`,mois(d),new Date(a,m,1),d),e(_t`Mois dernier`,mois(new Date(a,m-1,1)),new Date(a,m-1,1),new Date(a,m,0))]}
function choisirPeriode(p){periode=p;$('nomperiode').textContent=p.nom;$('dperiode').close();jour=null;$('coutmois').textContent='…';charger()}
$('choixperiode').onclick=()=>{const D=$('dperiode'),R=raccourcis(),auj=iso(new Date()),min=etat?.premier||'';
 D.innerHTML=`<h2>${_t`Période`}</h2><div class="choix">${R.map((r,i)=>`<button data-i="${i}" aria-pressed="${r.q===periode.q}"><b>${r.nom}</b><span>${r.sous}</span></button>`).join('')}</div><form class="dates"><label>${_t`Du`}<input type="date" name="du" required min="${min}" max="${auj}" value="${etat?.du||''}"></label><label>${_t`Au`}<input type="date" name="au" required min="${min}" max="${auj}" value="${etat?.au||auj}"></label><p class="n" role="alert">${min?_t`Mesures disponibles depuis le `+dl(min)+'.':''}</p><div class="actions"><button class="fort">${_t`Voir ces dates`}</button><button type="button" class="fermer">${_t`Annuler`}</button></div></form>`;
 tous('.choix button',D).forEach(b=>b.onclick=()=>choisirPeriode(R[b.dataset.i]));D.querySelector('.fermer').onclick=()=>D.close();
 D.querySelector('form').onsubmit=e=>{e.preventDefault();const u=e.target.du.value,v=e.target.au.value;if(u>v){D.querySelector('[role=alert]').textContent=_t`La date de début doit précéder la date de fin.`;return}
  const c=x=>new Date(x+'T12:00').toLocaleDateString(LOC,{day:'numeric',month:'short'});choisirPeriode({nom:u===v?c(u):`${c(u)} – ${c(v)}`,q:`du=${u}&au=${v}`})};
 D.showModal()};
// Clés d'accès de Claude : montrées une seule fois, jamais relues.
async function cles(nouvelle){const E=$('cles');if(histo?.demo){E.innerHTML='';return}const c=await api('api/cles'),T={lecture:[_t`Consulter`,_t`Lire les bilans, l'historique et l'état du WifiTIC`],ecriture:[_t`Consulter et modifier`,_t`En plus : relevés, montants, noms, sauvegarde`]};
 E.innerHTML=(nouvelle?`<div class="neuve"><p>${_t`<b>Ta nouvelle clé, affichée une seule fois.</b> Copie cette commande et lance-la dans ton terminal. Ne colle jamais la clé dans une conversation.`}</p><textarea readonly rows="4" aria-label="${_t`Commande à copier`}"></textarea><button class="fort" id="copier">${_t`Copier la commande`}</button></div>`:'')+
  Object.entries(T).map(([d,[a,b]])=>`<div class="cle"><span><b>${a}</b><span class="n">${b}. ${c[d]?_t`Clé active.`:_t`Aucune clé.`}</span></span><button data-d="${d}">${c[d]?_t`Remplacer`:_t`Créer la clé`}</button>${c[d]?`<button data-d="${d}" data-r="1">${_t`Révoquer`}</button>`:''}</div>`).join('');
 if(nouvelle){const t=E.querySelector('textarea');t.value=`claude mcp add --transport http conso ${new URL('mcp',location.href.split('#')[0].split('?')[0]).href} --header "Authorization: Bearer ${nouvelle}"`;$('copier').onclick=async()=>{try{await navigator.clipboard.writeText(t.value)}catch(e){t.select();document.execCommand('copy')}$('copier').textContent=_t`Copié`}}
 tous('[data-d]',E).forEach(b=>b.onclick=async()=>{const r=!!b.dataset.r;if((r||c[b.dataset.d])&&!confirm(r?_t`Révoquer cette clé ? Claude perdra cet accès.`:_t`Remplacer cette clé ? L'ancienne cessera de marcher.`))return;
  try{cles((await envoyer('api/cle',{droit:b.dataset.d,revoquer:r})).cle)}catch(e){alert(e.message)}})}

// Notifications : l'abonnement appartient à ce navigateur, le seuil est commun à tous les appareils.
async function notifs(){const E=$('alerte'),dit=t=>E.innerHTML=`<p>${t}</p>`,pas=histo?.demo;if(pas)return dit(_t`Indisponible dans la démo.`);
 const iphone=/iP(hone|ad|od)/.test(navigator.userAgent)||navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1;
 if(!isSecureContext||!('serviceWorker' in navigator)||!('PushManager' in window))return dit(iphone&&isSecureContext?_t`Installe d'abord « Ma conso » sur l'écran d'accueil (voir plus bas), ouvre-la depuis son icône, puis reviens ici.`:_t`Ce navigateur ne gère pas les notifications. Ouvre cette page en HTTPS, dans Chrome, Safari, Edge ou Firefox.`);
 let sw;try{await navigator.serviceWorker.register('sw.js');sw=await navigator.serviceWorker.ready}catch(e){return dit(_t`Ce navigateur ne gère pas les notifications. Ouvre cette page en HTTPS, dans Chrome, Safari, Edge ou Firefox.`)}
 const abo=await sw.pushManager.getSubscription(),c=await envoyer('api/alertes',{action:'etat',adresse:abo?.endpoint});
 if(!c.possible)return dit(_t`Disponible seulement quand « Ma conso » est installée sur un serveur.`);
 const actif=!!abo&&c.actif&&Notification.permission==='granted';
 E.innerHTML=`<label class="n">${_t`Me prévenir à partir de`} <select>${c.seuils.map(s=>`<option value="${s}" ${s===c.seuil?'selected':''}>${nb(s/1000,s%1000?1:0)} kVA</option>`).join('')}</select></label><p class="n">${_t`Un appareil qui se rallume sans cesse, comme un four, ne prévient qu'une fois, puis à nouveau après 30 minutes sans démarrage.`}</p><div class="actions">${actif?`<button class="fort" data-n="essai">${_t`Envoyer un essai`}</button><button data-n="retirer">${_t`Désactiver sur cet appareil`}</button>`:`<button class="fort" data-n="abonner">${_t`Activer sur cet appareil`}</button>`}</div>`;
 const m=$('etatalerte'),faire=f=>async e=>{const b=e.currentTarget;b.disabled=true;m.textContent='';try{m.textContent=await f(b)||''}catch(x){m.textContent=x.message}b.disabled=false},suite=async t=>{await notifs();return t};
 const F={essai:async()=>{await envoyer('api/alertes',{action:'essai',adresse:abo.endpoint});return _t`Essai envoyé.`},
  retirer:async()=>{await envoyer('api/alertes',{action:'retirer',adresse:abo.endpoint});await abo.unsubscribe();return suite(_t`Notifications arrêtées sur cet appareil.`)},
  abonner:async()=>{if(await Notification.requestPermission()!=='granted')return _t`Les notifications sont bloquées pour cette application. Autorise-les dans les réglages de l'appareil, puis reviens ici.`;
   await abo?.unsubscribe();const n=await sw.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:c.cle}),k=n.toJSON().keys;
   try{await envoyer('api/alertes',{action:'abonner',adresse:n.endpoint,p256dh:k.p256dh,auth:k.auth,langue:LANGUE})}catch(x){await n.unsubscribe();throw x}
   return suite(_t`Notifications activées sur cet appareil.`)}};
 tous('[data-n]',E).forEach(b=>b.onclick=faire(()=>F[b.dataset.n]()));
 E.querySelector('select').onchange=faire(async s=>{await envoyer('api/alertes',{action:'regler',seuil:+s.value});return _t`Réglage enregistré.`})}

// ---------------- Historique
let histo=null,unite='kwh';
const dl=j=>new Date(j+'T12:00').toLocaleDateString(LOC,{day:'numeric',month:'short',year:'numeric'}),mm=j=>new Date(j+'T12:00').toLocaleDateString(LOC,{month:'short',year:'2-digit'});
// Vert : on consomme moins. Rouge : on consomme plus. La teinte suit l'écart et devient maximale à 60 %.
const teinte=(a,b)=>{const e=b?a/b-1:0;return Math.abs(e)<.005?'':`data-ecart="${e>0?'plus':'moins'}" style="--f:${Math.round(6+69*Math.min(1,Math.abs(e)/.6))}%"`};
const pc=(a,b)=>{const d=100*(a/b-1);return (d>=0?'+':'−')+nb(Math.abs(d),0)+' %'},env=x=>x?'≈ ':'';
async function chargerH(){try{histo=await api('api/historique');$('demo').hidden=!histo.demo;tous('.dansdemo').forEach(e=>e.hidden=!histo.demo);tous('#transfert button').forEach(b=>b.disabled=histo.demo);afficherH();meteo();if(ici==='R'){chargerK().catch(e=>$('listek').textContent=e.message);notifs().catch(e=>$('etatalerte').textContent=e.message);if(!$('cles').querySelector('textarea'))cles()}}catch(e){$('hbilan').innerHTML='<p class="bilan"></p>';$('hbilan').firstChild.textContent=_t`Historique illisible : `+e.message}}
const barre=(nom,sous,part,val,droite,c)=>poste(nom,sous,part,val,droite,c);
const vide=t=>`<p class="n">${t}</p>`;
function afficherH(){
 const h=histo,L=[],C=[],cours=h.annees.find(a=>a.en_cours),d=h.douze;
 const cp=cours&&cours.compare;if(cp){L.push(_t`Du ${dl(cp.debut)} au ${dl(cp.fin)}, tu as consommé ${env(cp.approx)}${en(cp.kwh,0)} : ${pc(cp.kwh,cp.avant)} par rapport à la même période un an plus tôt.`)}
 const pleine=h.civiles.filter(a=>!a.en_cours).pop();if(pleine)L.push(_t`Année ${pleine.an} : ${env(pleine.approx)}${en(pleine.kwh,0)}${pleine.croissance==null?'':_t`, ${pc(1+pleine.croissance,1)} par rapport à ${pleine.an-1}`}.`);
 for(const x of h.hausses.slice(-1))if(x.part>.5)L.push(_t`La hausse de ${en(x.kwh,0)} entre ${mm(x.debut)} et ${mm(x.fin)} s'est faite à ${nb(100*Math.min(1,x.part),0)} % du ${dl(x.de)} au ${dl(x.a)}.`);
 const entiers=h.mois.filter(m=>m.jours>=25);if(entiers.length){const m=entiers.slice(-12).sort((a,b)=>b.kwh/b.jours-a.kwh/a.jours)[0];L.push(_t`Mois le plus chargé sur un an : du ${dl(m.debut)} au ${dl(m.fin)}, ${en(m.kwh/m.jours)} par jour.`)}
 const suspect=h.mois.filter(m=>m.cause&&!m.en_cours).slice(-1)[0];if(suspect)L.push(_t`Du ${dl(suspect.debut)} au ${dl(suspect.fin)} : ${nb(suspect.temp)} °C en moyenne, contre ${nb(suspect.temp_avant)} un an plus tôt, et ${pc(suspect.kwh,suspect.avant)} de consommation. ${suspect.cause==='autre'?_t`La météo n'explique pas cette hausse.`:_t`La météo peut expliquer une partie de la hausse.`}`);
 $('hbilan').innerHTML=(L.length?L:[_t`Ajoute au moins deux relevés du compteur, ou branche le WifiTIC.`]).map(t=>`<p class="bilan">${esc(t)}</p>`).join('');
 if(d){C.push([en(d.kwh,0),_t`sur 12 mois, au `+dl(d.fin)]);if(d.cout)C.push([eur(d.cout),_t`au tarif actuel, abonnement compris`])}
 if(cp&&h.prix_moyen)C.push([(cp.kwh>=cp.avant?'+':'−')+eur(Math.abs(cp.kwh-cp.avant)*h.prix_moyen),_t`d'écart avec l'an passé depuis le `+dl(cp.debut)]);
 if(h.prix_moyen)C.push([eur(h.prix_moyen,3),_t`par kWh en moyenne`]);
 $('hchiffres').innerHTML=C.map(([a,b])=>`<div><b>${a}</b>${b}</div>`).join('');
 mois();
 // Une colonne par année civile. Deux relevés tombés le même mois s'additionnent, et le total est celui des lignes affichées.
 const G={},plus=(x,y,...K)=>x&&y?Object.fromEntries(K.map(k=>[k,x[k]+y[k]])):null;for(const m of h.mois.filter(m=>!m.en_cours)){const c=(G[m.fin.slice(0,4)]??={}),k=+m.fin.slice(5,7),x=c[k];
  c[k]=x?{...m,debut:x.debut<m.debut?x.debut:m.debut,fin:x.fin>m.fin?x.fin:m.fin,...plus(x,m,'kwh','jours'),avant:x.avant&&m.avant?x.avant+m.avant:null,approx:x.approx||m.approx,cout:x.cout!=null&&m.cout!=null?x.cout+m.cout:null,reel:x.reel&&m.reel,detail:plus(x.detail,m.detail,'energie','abonnement','taxes')}:m}
 const ans=Object.keys(G).sort(),tot=ans.map(a=>Object.values(G[a]).reduce((t,m)=>t+m.kwh,0)),court=innerWidth<640?'short':'long';
 // Même montant que le graphique quand il couvre les mêmes relevés, sinon la somme des mois affichés.
 const prix=ans.map((a,i)=>{const c=h.civiles.find(c=>c.an==a&&Math.abs(c.kwh-tot[i])<1),L=Object.values(G[a]);return c?.cout?c:L.every(m=>m.cout!=null)?{cout:L.reduce((t,m)=>t+m.cout,0),facture:L.every(m=>m.reel)?1:0}:null});
 const pleine12=a=>Object.keys(G[a]).length===12;
 $('hmatrice').innerHTML=ans.length?`<tr><th>${_t`Mois`}`+ans.map(a=>`<th class=r>${a}`).join('')+'</tr>'+Array.from({length:12},(_,i)=>i+1).map(k=>`<tr><td>${new Date(2026,k-1,15).toLocaleDateString(LOC,{month:court})}`+ans.map(a=>{const m=G[a][k];if(!m)return '<td class=r>–';return `<td class="r" data-mois="${a}-${k}" ${teinte(m.kwh,m.avant)}>${env(m.approx)}${nb(m.kwh,0)}${m.avant?` <span class="n">${pc(m.kwh,m.avant)}</span>`:''}`}).join('')+'</tr>').join('')+`<tr><th>${_t`Total`} <span class="n">${ech(Math.max(...tot))[1]}</span>`+tot.map((k,i)=>{const v=i&&pleine12(ans[i])&&pleine12(ans[i-1])&&ans[i]-ans[i-1]==1?tot[i-1]:0;return `<th class=r ${teinte(k,v)}>${enN(k,0,Math.max(...tot))}${v?` <span class="n">${pc(k,v)}</span>`:''}`}).join('')+'</tr>'+(prix.some(p=>p)?`<tr class="payer"><th>${_t`Total TTC`} <span class="n">€</span>`+prix.map(p=>`<th class=r>${p?(p.facture>=1?'':'≈ ')+nb(p.cout,0):'–'}`).join('')+'</tr>':''):'';
 tous('[data-mois]',$('hmatrice')).forEach(c=>{const [a,k]=c.dataset.mois.split('-'),m=G[a][k],d=m.detail;survol(c,_t`${dl(m.debut)} – ${dl(m.fin)}\n${env(m.approx)}${en(m.kwh,0)}, ${en(m.kwh/m.jours)} par jour`+(d?`\n${_t`Énergie HT`}${DP}${eur(d.energie,2)}\n${_t`Abonnement HT`}${DP}${eur(d.abonnement,2)}\n${_t`Taxes`}${DP}${eur(d.taxes,2)}`:'')+(m.cout!=null?`\n${_t`Total TTC`}${DP}${eur(m.cout,2)} ${m.reel?_t`(montant réel)`:_t`au tarif actuel`}`:'')+(m.avant?_t`\nun an plus tôt : ${en(m.avant,0)} (${pc(m.kwh,m.avant)})`:''))});
 annuel();structure();profil();
 const R=h.repartition;$('hrep').innerHTML=R?[[_t`Base, toute l'année`,_t`${en(R.par_jour)} par jour, comme le mois le plus sobre`,R.base,'--s5'],[_t`Supplément de novembre à mars`,_t`surtout le chauffage`,R.hiver,'--s1'],[_t`Supplément de mai à septembre`,_t`piscine, clim`,R.ete,'--s2'],[_t`Avril et octobre`,_t`entre deux saisons`,R.autre,'--g']].map(([a,b,k,c])=>barre(a,b,k/R.total,en(k,0,Math.max(R.base,R.hiver,R.ete,R.autre)),nb(100*k/R.total,0)+' %',c)).join(''):vide(_t`Il faut 12 relevés mensuels qui se suivent.`);
 $('hpics').innerHTML=h.pics.length?`<table class="fiches"><tr><th>${_t`Date`}<th class=r>${_t`Puissance`}<th>${_t`Ce qui tournait à ce moment`}</tr>`+h.pics.map(p=>`<tr><td>${new Date(p.ts*1000).toLocaleString(LOC,{...TZ,weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})}<td class=r>${va(p.va)}<td>${esc(p.appareils.map(a=>`${nomT(a.nom)} (${va(a.va)})`).join(', ')||'–')}</tr>`).join('')+`</table><p class="n">${_t`Le plus fort de chaque jour, pour les six jours les plus élevés.`}</p>`:vide(_t`Les pics viendront avec les mesures du WifiTIC : un relevé mensuel ne les contient pas.`);
 const ref=h.tarifs.find(t=>t.actuel);
 offres(h);
 const fk=Math.max(1,...h.factures.map(f=>f.kwh||0));$('hfactures').innerHTML=h.factures.length?`<table class="fiches"><tr><th>${_t`Période`}<th class=r>${_t`Énergie HT`}<th class=r>${_t`Abonnement HT`}<th class=r>${_t`Taxes`}<th class=r>${_t`Total TTC`}<th class=r>${ech(fk)[1]}<th class=r>${_t`Prix moyen`}<th></tr>`+h.factures.map(f=>`<tr><td>${dl(f.debut)} – ${dl(f.fin)}${f.energie!=null&&f.abonnement!=null?`<td class=r>${eur(f.energie,2)}<td class=r>${eur(f.abonnement,2)}<td class=r>${eur(f.montant-f.energie-f.abonnement,2)}`:'<td class=r>–<td class=r>–<td class=r>–'}<td class=r>${eur(f.montant,2)}<td class=r>${f.kwh==null?'–':enN(f.kwh,0,fk)}<td class=r>${f.kwh?eur(f.montant/f.kwh,3):'–'}<td class="gestes">${f.energie!=null&&f.abonnement!=null&&f.kwh&&ref&&typeof ref.prix!=='object'?`<button data-caler="${f.debut}/${f.fin}">${_t`Utiliser comme tarif`}</button>`:''}<button data-sup="facture" data-cle="${f.debut}/${f.fin}" aria-label="${_t`Supprimer cette facture`}">✕</button></tr>`).join('')+'</table>':vide(_t`Aucune facture saisie.`);
 const Q=h.quotidien;$('nquotidien').innerHTML=Q.nb?`${_t`${nb(Q.nb,0)} jours importés, du ${dl(Q.du)} au ${dl(Q.au)}. `}<button class="lien" id="supq">${_t`Retirer`}</button>`:'';if(Q.nb)$('supq').onclick=async()=>{if(confirm(_t`Retirer toutes les consommations quotidiennes importées ?`)){await envoyer('api/saisir',{genre:'quotidien',supprimer:true,cle:''});chargerH()}};
 $('nreleves').textContent=h.releves.length?_t`${h.releves.length} relevés, le dernier du ${dl(h.releves[0].jour)}`:_t`Aucun relevé`;
 $('hreleves').innerHTML=`<tr><th>${_t`Date`}<th class=r>${_t`Index`}<th></tr>`+h.releves.map(x=>`<tr><td>${dl(x.jour)}<td class=r>${env(x.approx)}${nb(x.idx,0)} kWh<td class="gestes"><button data-sup="releve" data-cle="${x.jour}" aria-label="${_t`Supprimer ce relevé`}">✕</button></tr>`).join('');
 tous('table.fiches').forEach(fiches);
 document.querySelectorAll('[data-caler]').forEach(b=>b.onclick=async()=>{try{await envoyer('api/saisir',{genre:'tarifs',cle:b.dataset.caler});chargerH();if(etat)charger()}catch(e){alert(e.message)}});
 document.querySelectorAll('[data-sup]').forEach(b=>b.onclick=async()=>{if(!confirm(_t`Supprimer cette ligne ?`))return;try{await envoyer('api/saisir',{genre:b.dataset.sup,supprimer:true,cle:b.dataset.cle});chargerH()}catch(e){alert(e.message)}})}

function annuel(){
 const P=histo.projection,A=[...(P?[{...P,projete:true}]:[]),...histo.civiles];if(!histo.civiles.length){$('hannees').innerHTML=`<p class="n">${_t`Il faut un relevé fin décembre et un autre plus récent.`}</p>`;return}
 const W=$('hannees').clientWidth;if(!W)return;const petit=W<600,prix=A.some(a=>a.cout),H=(petit?270:310)+(prix?20:0),mx=Math.max(...A.map(a=>a.haut||a.kwh))||1,y=v=>H-42-(H-(prix?116:96))*v/mx,w=W/A.length,b=Math.min(130,w*.66),lab=w<72?enN:en;$('uannee').textContent=w<72?ech(mx)[1]:'';
 let s=`<line x1="0" x2="${W}" y1="${H-42}" y2="${H-42}" stroke="var(--l)"/>`;const ecrit=(c,Y,t,taille,cl='')=>`<text x="${c}" y="${Y}" text-anchor="middle" class="${cl}" style="font-size:${taille}px">${t}</text>`;
 // « ≈ » : au moins une partie de l'année est calculée au tarif actuel, faute de facture.
 const somme=a=>(a.facture>=1?'':'≈ ')+eur(a.projete?Math.round(a.cout/50)*50:a.cout),sousprix=(c,Y,a)=>a.cout?ecrit(c,Y,somme(a),petit?12.5:16,'fortt'):'';
 A.forEach((a,i)=>{const c=w*i+w/2,g=a.croissance,ha=H-42-y(a.kwh);s+=`<g class="pa" data-i="${i}">`;
  if(a.projete)s+=`<rect x="${c-b/2}" y="${y(a.kwh)}" width="${b}" height="${ha}" rx="8" fill="var(--s1)" fill-opacity=".14" stroke="var(--s1)" stroke-width="2" stroke-dasharray="6 5"/><path d="M${c} ${y(a.haut)}V${y(a.bas)}M${c-8} ${y(a.haut)}h16M${c-8} ${y(a.bas)}h16" stroke="var(--t)" stroke-width="2" fill="none"/>`+ecrit(c,y(a.haut)-9,'≈ '+lab(Math.round(a.kwh/100)*100,0,mx),petit?12:14)+sousprix(c,y(a.haut)-(petit?25:28),a)+ecrit(c,H-22,a.an,petit?14:16,'fortt')+ecrit(c,H-6,_t`estimation`,petit?11:12);
  else s+=barreV(c-b/2,y(a.kwh),b,ha,a.en_cours?'--g':'--s1')+(g==null?'':ecrit(c,y(a.kwh)-(a.cout?petit?42:50:27),pc(1+g,1),petit?15:20,'fortt'))+sousprix(c,y(a.kwh)-(petit?25:28),a)+ecrit(c,y(a.kwh)-9,env(a.approx)+lab(a.kwh,0,mx),petit?12:14)+ecrit(c,H-22,a.an,petit?14:16,'fortt')+(a.en_cours?ecrit(c,H-6,_t`en cours`,petit?11:12):'');
  s+=`<rect x="${w*i}" y="0" width="${w}" height="${H}" fill="transparent"/></g>`});
 const cent=v=>en(Math.round(v/100)*100,0,mx),p=A[0],suiv=histo.civiles[0],avant=P?_t` ${P.an} est une estimation : les ${en(P.connu,0)} relevés du ${dl(P.debut)} au ${dl(P.fin)} sont étendus à l'année d'après la part de ces mêmes dates sur ${P.annees} années pleines. Trait vertical : de ${cent(P.bas)} à ${cent(P.haut)} selon l'année prise comme modèle. `+(suiv&&!suiv.en_cours?(suiv.kwh>P.haut?_t`${suiv.an} est au-dessus de cette fourchette : la consommation a augmenté.`:suiv.kwh<P.bas?_t`${suiv.an} est en dessous de cette fourchette : la consommation a baissé.`:_t`${suiv.an} est dans cette fourchette : on ne peut pas dire si la consommation a augmenté ou baissé.`):''):histo.releves.length&&+histo.releves[histo.releves.length-1].jour.slice(0,4)<p.an?_t` ${p.an-1} n'est pas affichée : les relevés ne commencent que le ${dl(histo.releves[histo.releves.length-1].jour)}.`:'';
 $('prixannees').hidden=!A.some(a=>a.cout&&!(a.facture>=1));
 $('hannees').innerHTML=graphe(W,H,_t`Consommation en ${ech(mx)[1]} et croissance par année civile`,s);$('noteannees').textContent=_t`En ${ech(mx)[1]}. Croissance par rapport à l'année précédente${A.some(a=>a.en_cours)?_t` ; pour l'année en cours, par rapport aux mêmes dates`:''}. Chaque année va du dernier relevé de décembre au suivant.${avant}`;
 $('hannees').querySelectorAll('.pa').forEach(g=>{const a=A[g.dataset.i];survol(g,a.projete?_t`${a.an}, estimation\nentre ${cent(a.bas)} et ${cent(a.haut)}`:_t`${dl(a.debut)} – ${dl(a.fin)}\n${env(a.approx)}${en(a.kwh,0,mx)}, ${en(a.kwh/a.jours)} par jour`+(a.cout?a.facture>=1?_t`\n${eur(a.cout)} d'après tes factures`:a.facture?_t`\n${eur(a.cout)}, dont ${nb(100*a.facture,0)} % de l'année d'après tes factures`:_t`\n${eur(a.cout)} au tarif actuel`:''))})}

function structure(){
 const S=$('moisprix'),M=histo.mois.filter(m=>m.cout!=null).reverse(),garde=S.value;S.parentElement.hidden=!M.length;
 if(!M.length){$('hprix').innerHTML=`<p class="n">${_t`Il faut des relevés et un tarif.`}</p>`;return}
 S.innerHTML=M.map(m=>`<option value="${m.fin}">${dl(m.debut)} – ${dl(m.fin)}${m.reel?_t` (réel)`:''}</option>`).join('');if(M.some(m=>m.fin===garde))S.value=garde;
 const m=M.find(x=>x.fin===S.value),D=m.detail,l=(n,s,v,c)=>barre(n,s,v/m.cout,eur(v,2),nb(100*v/m.cout,0)+' %',c);
 $('hprix').innerHTML=(D?l(_t`Énergie hors taxes`,_t`${en(m.kwh,0)} à ${eur(D.energie/m.kwh,4)}`,D.energie,'--s1')+l(_t`Abonnement hors taxes`,_t`le même chaque mois`,D.abonnement,'--s5')+l(_t`Taxes et contributions`,_t`sur le kWh, l'abonnement, puis TVA`,D.taxes,'--s2'):`<p class="n">${_t`Détail inconnu : saisis un montant avec son énergie et son abonnement hors taxes.`}</p>`)+
 `<div class="poste nu total"><span class="nom">${_t`Total TTC`}</span><span class="val"><b>${eur(m.cout,2)}</b></span></div><p class="n">${_t`${m.reel?_t`Montant réel de TotalEnergies`:_t`Calculé au tarif actuel`} : ${eur(m.cout/m.kwh,3)} par kWh tout compris.`}</p>`}
$('moisprix').onchange=()=>structure();

// Une année civile à la fois, douze cases fixes et la même échelle partout : les barres se comparent d'une année à l'autre.
let anmois=null;
function mois(){
 const W=$('hmois').clientWidth,tousM=histo.mois,pm=histo.prix_moyen,an=m=>+m.fin.slice(0,4);presse('unite',unite);if(!W)return;$('pasmois').hidden=!tousM.length;
 if(!tousM.length){$('hmois').innerHTML=`<p class="n">${_t`Il faut au moins deux relevés mensuels.`}</p>`;$('tmois').innerHTML='';return}
 const a0=Math.min(...tousM.map(an)),a1=Math.max(...tousM.map(an));anmois=Math.min(a1,Math.max(a0,anmois??a1));$('anmois').textContent=anmois;$('moisavant').disabled=anmois<=a0;$('moisapres').disabled=anmois>=a1;
 const M=tousM.filter(m=>an(m)===anmois),cases=Array.from({length:12},(_,k)=>M.filter(m=>+m.fin.slice(5,7)===k+1));
 const abo=m=>m.cout==null?0:m.cout-m.kwh*pm,val=(m,k)=>k==null?null:unite==='kwh'?k:unite==='jour'?k/m.jours:pm?k*pm+abo(m):null,paire=m=>[val(m,m.kwh)||0,val(m,m.avant)];
 const mx=Math.max(...tousM.flatMap(paire).filter(x=>x!=null))||1,tt=tousM.filter(m=>m.temp!=null&&!m.en_cours),TT=tt.length>1,H=W<600?270:340,X=W<600?42:46,D=TT?34:0,y=v=>H-28-(H-(TT?66:46))*v/mx,w=(W-X-D)/12;
 let s=grille(mx,y,X,W-D,v=>nb(v,0));if(TT)s+=courbeTemp(tt,X,w,W,H);
 cases.forEach((L,k)=>{s+=`<text x="${X+w*k+w/2}" y="${H-8}" text-anchor="middle">${new Date(2026,k,15).toLocaleDateString(LOC,{month:w<38?'narrow':'short'})}</text>`;
  L.forEach((m,n)=>{const l=w/L.length,b=Math.min(TT?32:44,l*(TT?.5:.7)),x=X+w*k+l*n+(l-b)/2,[v,a]=paire(m);s+=`<g class="pm" data-i="${M.indexOf(m)}">${barreV(x,y(v),b,H-28-y(v),m.en_cours?'--g':'--s1')}`+(a!=null?`<line x1="${x-2}" x2="${x+b+2}" y1="${y(a)}" y2="${y(a)}" stroke="var(--t)" stroke-width="2.500" stroke-linecap="round"/>`:'')+`<rect x="${X+w*k+l*n}" y="0" width="${l}" height="${H}" fill="transparent"/></g>`})});
 $('hmois').innerHTML=graphe(W,H,_t`Consommation par mois`+' '+anmois,s);
 $('hmois').querySelectorAll('.pm').forEach(g=>{const m=M[g.dataset.i];survol(g,_t`${dl(m.debut)} – ${dl(m.fin)}\n${env(m.approx)}${en(m.kwh,0)}, ${en(m.kwh/m.jours)} par jour`+(m.cout?`\n${eur(m.cout)} ${m.reel?_t`(montant réel)`:_t`au tarif actuel`}`:'')+(m.avant?_t`\nun an plus tôt : ${en(m.avant,0)} (${pc(m.kwh,m.avant)})`:'')+(m.temp!=null?_t`\n${nb(m.temp)} °C en moyenne`+(m.temp_avant!=null?_t`, ${nb(m.temp_avant)} un an plus tôt`:''):'')+(m.cause==='autre'?_t`\nla météo n'explique pas la hausse`:m.cause==='meteo'?_t`\nla météo peut expliquer la hausse`:'')+(m.en_cours?_t`\nen cours`:''))});
 $('notemeteo').textContent=TT?'':histo.meteo?'':_t`Indique ta commune dans Réglages pour comparer chaque mois à la température.`;
 const mk=Math.max(...histo.mois.map(m=>m.kwh));$('tmois').innerHTML=`<tr><th>${_t`Période`}<th class=r>${ech(mk)[1]}<th class=r>${_t`Par jour`}<th class=r>${_t`Montant`}<th class=r>${_t`Un an plus tôt`}<th class=r>${_t`Température`}</tr>`+[...histo.mois].reverse().map(m=>`<tr><td>${dl(m.debut)} – ${dl(m.fin)}<td class=r>${env(m.approx)}${enN(m.kwh,0,mk)}<td class=r>${en(m.kwh/m.jours)}<td class=r>${m.cout?eur(m.cout):'–'}<td class=r>${m.avant?`${enN(m.avant,0,mk)} (${pc(m.kwh,m.avant)})`:'–'}<td class=r>${m.temp==null?'–':nb(m.temp)+' °C'}</tr>`).join('');fiches($('tmois'))}
// Température derrière les barres, sur toute la hauteur et la même échelle chaque année. Courbe monotone : elle ne dépasse jamais les vraies valeurs.
function courbeTemp(tt,X,w,W,H){const V=tt.map(m=>m.temp),bas=Math.floor((Math.min(...V)-1)/5)*5,haut=Math.ceil(Math.max(...V)/5)*5,B=H-28,y=t=>B-(B-38)*(t-bas)/(haut-bas),fin=X+12*w;
 // Le mois d'avant et celui d'après, quand ils sont connus, prolongent la courbe jusqu'aux bords.
 const L=[];for(let k=-1;k<13;k++){const m=tt.find(m=>+m.fin.slice(0,4)*12+ +m.fin.slice(5,7)-1===anmois*12+k);if(m)(L.at(-1)?.at(-1)?.k===k-1?L.at(-1):(L.push([]),L.at(-1))).push({k,x:X+w*k+w/2,y:y(m.temp)})}
 const trace=P=>{const n=P.length,p=P.slice(1).map((b,i)=>(b.y-P[i].y)/w),m=P.map((_,i)=>i===0?p[0]||0:i===n-1?p[n-2]:p[i-1]*p[i]<=0?0:2*p[i-1]*p[i]/(p[i-1]+p[i]));let d=`M${P[0].x.toFixed(1)} ${P[0].y.toFixed(1)}`;
  for(let i=1;i<n;i++)d+=`C${(P[i-1].x+w/3).toFixed(1)} ${(P[i-1].y+m[i-1]*w/3).toFixed(1)} ${(P[i].x-w/3).toFixed(1)} ${(P[i].y-m[i]*w/3).toFixed(1)} ${P[i].x.toFixed(1)} ${P[i].y.toFixed(1)}`;return d};
 const pas=haut-bas>25?10:5,T=[];for(let t=bas;t<=haut;t+=pas)T.push(t);
 return `<defs><linearGradient id="soleilg" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${y(Math.max(...V))}" y2="${B}"><stop offset="0" stop-color="var(--jaune)" stop-opacity=".85"/><stop offset=".55" stop-color="var(--jaune)" stop-opacity=".28"/><stop offset="1" stop-color="var(--jaune)" stop-opacity="0"/></linearGradient><clipPath id="soleilc"><rect x="${X}" y="0" width="${fin-X}" height="${H}"/></clipPath></defs><g clip-path="url(#soleilc)">`+
  L.map(P=>{const d=trace(P);return `<path d="${d}L${P.at(-1).x} ${B}L${P[0].x} ${B}z" fill="url(#soleilg)"/><path d="${d}" fill="none" stroke="var(--jaune)" stroke-width="3" stroke-linecap="round"/>`+P.map(p=>`<circle cx="${p.x}" cy="${p.y}" r="${w<30?3:5}" fill="var(--jaune)"/>`).join('')}).join('')+
  `</g>`+T.map(t=>`<text x="${W}" y="${y(t)+4}" text-anchor="end">${nb(t,0)}°</text>`).join('')+`<circle cx="6" cy="8" r="5" fill="var(--jaune)"/><text x="17" y="12">${_t`Température moyenne`}</text>`}
function meteo(){const h=histo;$('etatmeteo').textContent=h.demo?_t`Températures fictives dans la démo.`:h.meteo?_t`Lieu : ${h.meteo}.`:_t`Aucun lieu choisi : rien n'est envoyé.`;$('fmeteo').hidden=h.demo;}
$('fmeteo').onsubmit=async e=>{e.preventDefault();const E=$('communes');E.innerHTML=`<p class="n">${_t`Recherche…`}</p>`;
 try{const L=await envoyer('api/lieux',{nom:e.target.nom.value});E.innerHTML=L.length?L.map((l,i)=>`<button data-i="${i}"><b>${esc(l.lieu.split(',')[0])}</b><span>${esc(l.lieu.split(',').slice(1).join(','))}</span></button>`).join(''):`<p class="n">${_t`Aucune commune trouvée.`}</p>`;
  tous('button',E).forEach(b=>b.onclick=async()=>{tous('button',E).forEach(x=>x.disabled=true);$('etatmeteo').textContent=_t`Récupération des températures…`;let t='';try{const r=await envoyer('api/meteo',L[b.dataset.i]);t=_t` ${nb(r.jours,0)} jours récupérés.`}catch(x){t=' '+x.message}E.innerHTML='';await chargerH();$('etatmeteo').textContent+=t})}catch(x){E.innerHTML='';$('etatmeteo').textContent=x.message}};
function profil(){const h=histo,E=$('hprofil');if(!h.profil){E.innerHTML=`<p class="n">${_t`Il faut au moins 7 jours de mesures du WifiTIC.`}</p>`;return}
 const W=E.clientWidth;if(!W)return;const H=210,m=Math.max(...h.profil)||1,y=v=>H-26-(H-44)*v/m,w=(W-34)/24;
 E.innerHTML=graphe(W,H,_t`Consommation moyenne en ${ech(m)[1]} par heure`,grille(m,y,34,W,v=>enN(v,1,m))+h.profil.map((v,i)=>`<g data-t="${i} h : ${en(v,2,m)}">${barreV(34+w*i+w*.14,y(v),w*.72,H-26-y(v),h.creuses.includes(i)?'--s3':'--s1')}${i%(W<600?6:3)?'':`<text x="${34+w*i+w/2}" y="${H-7}" text-anchor="middle">${i} h</text>`}<rect x="${34+w*i}" y="0" width="${w}" height="${H}" fill="transparent"/></g>`).join(''))+`${h.creuses.length?`<p class="n lg"><span><i style="background:var(--s3)"></i>${X('Heures creuses')}</span><span><i style="background:var(--s1)"></i>${_t`Heures pleines`}</span></p>`:''}<p class="n">${_t`En ${ech(m)[1]}, moyenne des 60 derniers jours mesurés au plus.`}</p>`;
 tous('g',E).forEach(g=>survol(g,g.dataset.t))}
$('moisavant').onclick=()=>{anmois--;mois()};$('moisapres').onclick=()=>{anmois++;mois()};
$('unite').onclick=e=>{if(e.target.dataset.v&&histo){unite=e.target.dataset.v;mois()}};

function saisie(titre,champs,envoi){const D=$('saisie');
 D.innerHTML=`<h2>${titre}</h2><form style="display:block">${champs}<p class="n" role="alert"></p><div class="actions"><button class="fort">${_t`Enregistrer`}</button><button type="button" class="fermer">${_t`Annuler`}</button></div></form>`;
 D.querySelector('.fermer').onclick=()=>D.close();D.querySelector('form').onsubmit=async e=>{e.preventDefault();try{await envoyer('api/saisir',envoi(e.target));D.close();relire=true;chargerH();if(etat)charger()}catch(err){D.querySelector('[role=alert]').textContent=_t`Non enregistré : `+err.message}};D.showModal()}
const ch=(n,t,plus='')=>`<label>${t}<input name="${n}" ${plus}></label>`;
document.querySelectorAll('[data-ajout]').forEach(b=>b.onclick=()=>b.dataset.ajout==='releve'?saisie(_t`Ajouter un relevé`,ch('jour',_t`Date`,'type="date" required')+ch('index',_t`Index du compteur, en kWh`,'inputmode="decimal" required'),f=>({genre:'releve',jour:f.jour.value,index:f.index.value})):
 saisie(_t`Ajouter un montant ou une facture`,ch('debut',_t`Du`,'type="date" required')+ch('fin',_t`Au`,'type="date" required')+ch('energie',_t`Énergie consommée hors taxes, en € (facultatif)`,'inputmode="decimal"')+ch('abo',_t`Abonnement hors taxes, en € (facultatif)`,'inputmode="decimal"')+ch('montant',_t`Total TTC, en €`,'inputmode="decimal" required')+ch('kwh',_t`Consommation en kWh (vide : calculée d'après les relevés)`,'inputmode="decimal"'),f=>({genre:'facture',debut:f.debut.value,fin:f.fin.value,montant:f.montant.value,kwh:f.kwh.value,energie:f.energie.value,abonnement:f.abo.value})));
$('telbase').onclick=()=>{location.href='api/base'};
$('envbase').onclick=()=>$('fbase').click();
$('fbase').onchange=async e=>{const f=e.target.files[0],E=$('etatbase');e.target.value='';if(!f||!confirm(_t`Remplacer les données de ce serveur par « ${f.name} » ?\n\nLes données actuelles seront mises de côté sur le serveur, et les mesures plus récentes que le fichier seront conservées.`))return;
 $('envbase').disabled=true;E.textContent=_t`Envoi et vérification…`;
 try{const d=await api('api/base',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f}),n=d.nb;etat=null;relire=true;await chargerH();direct();
  E.textContent=_t`Base remplacée : ${nb(n.mesures,0)} mesures, ${n.releves} relevés, ${n.factures} montants, ${n.appareils} appareils nommés.`+(d.avant?_t` Les données précédentes sont gardées sur le serveur (${d.avant}).`:'')}catch(x){E.textContent=_t`Non remplacée : `+x.message}
 $('envbase').disabled=false};
$('imprel').onclick=()=>$('frel').click();
// Import : chaque fichier est reconnu à son contenu ; sinon on demande quelles colonnes lire.
const poster=(f,q='')=>api('api/importer'+q,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f});
$('frel').onchange=async e=>{const F=[...e.target.files].sort((a,b)=>a.name<b.name?-1:1),E=$('etatimport'),L=[];e.target.value='';$('imprel').disabled=true;
 const dire=()=>E.innerHTML=L.map(([f,m,ko])=>`<li><span class="pt ${ko?'panne':'ok'}"></span> <b>${esc(f)}</b>${DP}${esc(m)}</li>`).join('');
 for(const [i,f] of F.entries()){E.innerHTML=`<li>${_t`Lecture de ${esc(f.name)}, ${i+1} sur ${F.length}…`}</li>`;try{let r=await poster(f);if(!r.ok)r=await colonnes(f,r);L.push([f.name,r?r.message:_t`ignoré`,!r])}catch(x){L.push([f.name,x.message,1])}}
 dire();$('imprel').disabled=false;relire=true;chargerH()};
function colonnes(f,r){return new Promise(fin=>{const D=$('saisie'),o=r.colonnes.map((c,i)=>`<option value="${i}">${esc(c)}</option>`).join('');let res=null;
 D.innerHTML=`<h2>${_t`Quelles colonnes lire ?`}</h2><p class="n">${_t`Le format de « ${esc(f.name)} » n'est pas connu. Voici ses premières lignes.`}</p><div class="defile"><table><tr>${r.colonnes.map(c=>`<th>${esc(c)}</th>`).join('')}</tr>${r.exemple.map(l=>`<tr>${r.colonnes.map((_,i)=>`<td>${esc(l[i]??'')}</td>`).join('')}</tr>`).join('')}</table></div>
 <form style="display:block"><label>${_t`Date`}<select name="date">${o}</select></label><label>${_t`Valeur`}<select name="valeur">${o}</select></label><label>${_t`Cette valeur est`}<select name="nature"><option value="index">${_t`l'index du compteur, en kWh`}</option><option value="kwh">${_t`une consommation, en kWh`}</option><option value="wh">${_t`une consommation, en Wh`}</option><option value="w">${_t`une puissance, en W`}</option></select></label><p class="n" role="alert"></p><div class="actions"><button class="fort">${_t`Importer`}</button><button type="button" class="fermer">${_t`Ignorer ce fichier`}</button></div></form>`;
 const F=D.querySelector('form'),N=r.exemple[0]||[];F.date.selectedIndex=Math.max(0,N.findIndex(x=>/^(\d{4}-\d\d-\d\d|\d\d\/\d\d\/\d{4})/.test(x)));F.valeur.selectedIndex=Math.max(0,N.findLastIndex(x=>/^\d[\d\s]*([.,]\d+)?$/.test(x)));
 D.querySelector('.fermer').onclick=()=>D.close();D.addEventListener('close',()=>fin(res),{once:true});
 F.onsubmit=async e=>{e.preventDefault();try{res=await poster(f,'?'+new URLSearchParams({date:F.date.value,valeur:F.valeur.value,nature:F.nature.value}));D.close()}catch(x){D.querySelector('[role=alert]').textContent=x.message}};D.showModal()})}
// Forfaits : trois questions simples (l'heure, le week-end, le jour) couvrent les offres du marché.
const FORFAITS={base:[_t`Prix unique`,_t`Le même prix toute la journée.`],creuses:[_t`Heures creuses`,_t`Moins cher à certaines heures, souvent la nuit.`],semaine:[_t`Week-end`,_t`Moins cher le samedi et le dimanche.`],tempo:['Tempo',_t`Trois couleurs de jours. 22 jours rouges très chers, le reste bon marché.`],flex:[_t`Jours de pointe`,_t`Une vingtaine de jours très chers par an, comme Zen Flex.`]};
const genreForfait=p=>typeof p!=='object'?'base':p.jours?(p.jours.bleu?'tempo':'flex'):p.week_end?'semaine':'creuses';
const NJOUR={bleu:_t`Jours bleus`,blanc:_t`Jours blancs`,rouge:_t`Jours rouges`,normal:_t`Jours normaux`,pointe:_t`Jours de pointe`},UNJOUR={bleu:_t`Jour bleu`,blanc:_t`Jour blanc`,rouge:_t`Jour rouge`,normal:_t`Jour normal`,pointe:_t`Jour de pointe`},NHEURE={hp:_t`heures pleines`,hc:_t`heures creuses`,hsc:_t`heures super creuses`},CJOUR={bleu:'--s1',blanc:'--g',rouge:'--al',normal:'--s3',pointe:'--al'},CHEURE={hp:'--s2',hc:'--s3',hsc:'--s6'};
const maj=x=>x.charAt(0).toLocaleUpperCase(LANGUE)+x.slice(1),periodeF=(x,N=NJOUR)=>x.jour?`${N[x.jour]}, ${NHEURE[x.niveau]}`:x.jour===null?`${_t`Couleur du jour inconnue`}, ${NHEURE[x.niveau]}`:maj(NHEURE[x.niveau]);
const ruban=h=>`<div class="ruban" role="img" aria-label="${_t`Heures les moins chères`}${DP}${h.map((n,i)=>n==='hp'?'':i+' h').filter(Boolean).join(', ')||'–'}">${h.map(n=>`<i style="background:var(${CHEURE[n]})"></i>`).join('')}</div><p class="heuresr" aria-hidden="true"><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>24 h</span></p>`;
const prixF=p=>typeof p!=='object'?[[_t`Toute la journée`,p]]:p.jours?Object.entries(p.jours).map(([j,v])=>[NJOUR[j],v.hp,v.hc]):[[_t`Heures pleines`,p.hp],[p.week_end&&!p.heures_creuses.length?_t`Week-end`:p.week_end?_t`Heures creuses et week-end`:_t`Heures creuses`,p.hc],...p.hsc!=null?[[_t`Heures super creuses`,p.hsc]]:[]];
function offres(h){const ref=h.tarifs.find(t=>t.actuel),L=[...h.tarifs.keys()].sort((a,b)=>h.tarifs[b].actuel-h.tarifs[a].actuel||(h.tarifs[a].an??1e9)-(h.tarifs[b].an??1e9)),T=h.tarifs,C=T.filter(t=>t.an!=null),gagne=ref?.an!=null&&C.length>1?C.reduce((a,b)=>b.an<a.an?b:a):null;
 const V=!gagne?(T.length===1?_t`Tu penses changer ? Ajoute l'offre qui t'intéresse : on calcule ce que tu paierais avec tes propres heures.`:''):gagne===ref?_t`Garde ton forfait : c'est le moins cher de ta liste.`:_t`Avec « ${nomT(gagne.nom)} », tu paierais environ ${eur(ref.an-gagne.an)} de moins par an.`;
 $('htarifs').innerHTML=T.length?(V?`<p class="bilan">${V}</p>`:'')+`<div class="offres">${L.map(i=>{const t=T[i],P=prixF(t.prix),d=t.an!=null&&ref?.an!=null?t.an-ref.an:null;
  return `<article class="offre ${t.actuel?'actuelle':''}"><div class="oh"><h3>${X(t.nom)}</h3>${t.actuel?`<span class="badge">${_t`Ton forfait`}</span>`:d!=null&&Math.abs(d)>=1?`<span class="badge ${d<0?'gain':'perte'}">${d<0?_t`${eur(-d)} de moins par an`:_t`${eur(d)} de plus par an`}</span>`:''}</div>
   <p class="oan">${t.an!=null?_t`<b>${eur(t.an)}</b> par an`:`<span class="n">${h.kwh_an&&(h.saison||!t.prix.jours)?_t`Coût connu après 7 jours de mesures : il dépend de tes heures.`:_t`Coût connu avec un an de relevés.`}</span>`}</p>
   <table class="oprix">${P.some(p=>p.length>2)?`<tr><td><th>${_t`Pleines`}<th>${_t`Creuses`}</tr>`:''}${P.map(([n,...v])=>`<tr><td>${n}${v.map(x=>`<td>${eur(x,4)}`).join('')}</tr>`).join('')}<tr><td>${_t`Abonnement par mois`}<td ${P.some(p=>p.length>2)?'colspan="2"':''}>${t.abonnement==null?'–':eur(t.abonnement,2)}</tr></table>
   ${t.heures?.some(x=>x!=='hp')?ruban(t.heures):''}${t.part_hc!=null?`<p class="n">${_t`${nb(100*t.part_hc,0)} % de ta conso tombe au prix bas.`}</p>`:''}${t.estime?`<p class="n">${_t`prix estimé, à confirmer`}</p>`:''}
   <div class="actions"><button data-offre="${i}">${_t`Modifier`}</button>${t.actuel?'':`<button data-choisir="${i}">${_t`C'est mon forfait`}</button><button data-retirer="${i}" aria-label="${_t`Retirer cette offre`}">✕</button>`}</div></article>`}).join('')}</div>`:vide(_t`Ajoute ton tarif pour voir les montants.`);
 $('htarifs').innerHTML+=T.length?`<details class="n"><summary>${_t`Comment c'est calculé`}</summary><p>${_t`Coût annuel : consommation des 12 derniers mois, avec tes horaires mesurés et sans rien décaler.`} ${T.some(t=>t.prix.jours)?_t`Les jours chers tombent en hiver : leur poids suit ta consommation de chaque mois. Compte un peu plus si tu te chauffes à l'électricité, car ils sont souvent les plus froids.`:''}</p></details>`:'';
 $('revente').textContent=h.revente?_t`Surplus solaire vendu ${eur(h.revente,4)} le kWh.`:_t`Tu vends ton surplus solaire ? Indique son prix pour voir ce qu'il rapporte.`}
const envoiTarifs=(T,plus={})=>({genre:'tarifs',tarifs:T.map(({nom,prix,abonnement,energie_ht,abonnement_ht,actuel,estime})=>({nom,prix,abonnement,energie_ht,abonnement_ht,actuel,estime})),...plus});
function champsForfait(g,t){const p=t.prix,meme=t.prix!=null&&genreForfait(p)===g,o=meme&&typeof p==='object'?p:{},n='inputmode="decimal" required ',v=x=>x==null?'':`value="${esc(x)}"`,pl=(nom,txt,L,d='')=>ch(nom,txt,`${v(L?L.join(', '):d)} placeholder="22:00-06:00"`);
 if(g==='base')return ch('base',_t`Prix du kWh, en €`,n+v(meme?p:null));
 if(g==='tempo'||g==='flex'){const J=g==='tempo'?['bleu','blanc','rouge']:['normal','pointe'];
  return `<div class="gprix"><span></span><b>${_t`Pleines`}</b><b>${_t`Creuses`}</b>${J.map(j=>`<span><i style="background:var(${CJOUR[j]})"></i>${NJOUR[j]}</span>${['hp','hc'].map(k=>`<input name="${j}_${k}" ${n+v(o.jours?.[j][k])} aria-label="${NJOUR[j]}, ${NHEURE[k]}, €">`).join('')}`).join('')}</div>`+pl('plages',_t`Heures creuses`,o.heures_creuses,g==='tempo'?'22:00-06:00':'20:00-08:00, 13:00-18:00')+`<p class="n">${_t`La couleur du jour est lue sur ton Linky, tu n'as rien à saisir.`}</p>`}
 return `<div class="deux">${ch('hp',g==='semaine'?_t`Prix en semaine, en €`:_t`Prix en heures pleines, en €`,n+v(o.hp))}${ch('hc',g==='semaine'?_t`Prix du week-end, en €`:_t`Prix en heures creuses, en €`,n+v(o.hc))}</div>`+(g==='semaine'?`<details ${o.heures_creuses?.length?'open':''}><summary>${_t`J'ai aussi des heures creuses en semaine`}</summary>${pl('plages',_t`Heures creuses`,o.heures_creuses)}</details>`:pl('plages',_t`Heures creuses, séparées par des virgules`,o.heures_creuses)+`<details ${o.hsc!=null?'open':''}><summary>${_t`J'ai aussi des heures super creuses`}</summary>${ch('hsc',_t`Prix en heures super creuses, en €`,'inputmode="decimal" '+v(o.hsc))}${pl('plages2',_t`Heures super creuses`,o.heures_super_creuses)}</details>`)}
const coupe=x=>(x||'').split(',').map(y=>y.trim()).filter(Boolean);
function prixSaisi(g,f){const x=n=>f[n]?.value.trim()||null;if(g==='base')return x('base');
 if(g==='tempo'||g==='flex')return {jours:Object.fromEntries((g==='tempo'?['bleu','blanc','rouge']:['normal','pointe']).map(j=>[j,{hp:x(j+'_hp'),hc:x(j+'_hc')}])),heures_creuses:coupe(x('plages'))};
 return {hp:x('hp'),hc:x('hc'),heures_creuses:coupe(x('plages')),...g==='semaine'?{week_end:true}:x('hsc')?{hsc:x('hsc'),heures_super_creuses:coupe(x('plages2'))}:{}}}
function editerOffre(i){const T=histo.tarifs,neuf=i==null,t=neuf?{actuel:!T.length}:T[i];let g=neuf?null:genreForfait(t.prix);const v=x=>x==null?'':`value="${esc(x)}"`;
 saisie(neuf?(T.length?_t`Ajouter une offre`:_t`Ton forfait`):_t`Modifier l'offre`,`<fieldset class="types"><legend>${_t`Comment change le prix ?`}</legend>${Object.entries(FORFAITS).map(([k,[a,b]])=>`<label><input type="radio" name="type" value="${k}" required ${k===g?'checked':''}><span><b>${a}</b><small>${b}</small></span></label>`).join('')}</fieldset><div id="suite"></div>`,f=>{
  const nom=f.nom.value.trim(),o={nom,prix:prixSaisi(g,f),abonnement:f.abo.value,energie_ht:g==='base'?f.eht?.value:null,abonnement_ht:g==='base'?f.aht?.value:null,actuel:t.actuel||f.actuel?.checked||false,estime:!!t.estime&&f.base?.value===String(t.prix)};
  const L=T.map(x=>({...x,actuel:x.actuel&&!(o.actuel&&!t.actuel)}));if(neuf)L.push(o);else L[i]=o;return envoiTarifs(L,o.actuel?{fournisseur:f.fourn?f.fourn.value:histo.fournisseur}:{})});
 const F=$('saisie').querySelector('form'),B=F.querySelector('.actions .fort'),monter=()=>{B.hidden=!g;if(!g)return;
  $('suite').innerHTML=champsForfait(g,t)+ch('abo',_t`Abonnement par mois, en €`,'inputmode="decimal" '+v(t.abonnement))+ch('nom',_t`Nom de l'offre`,`required maxlength="40" ${v(t.nom||FORFAITS[g][0])}`)+(t.actuel?menu('fourn',_t`Fournisseur d'électricité`,['TotalEnergies','EDF','Engie','Plenitude','Octopus Energy','Ekwateur','Ohm Énergie','Vattenfall','Alpiq','Ilek','Enercoop','Mint Énergie'],histo.fournisseur):`<label><input type="checkbox" name="actuel">${_t`C'est mon forfait actuel`}</label>`)+(g==='base'?`<details><summary>${_t`Prix hors taxes (facultatif)`}</summary><div class="deux">${ch('eht',_t`kWh hors taxes, en €`,'inputmode="decimal" '+v(t.energie_ht))}${ch('aht',_t`Abonnement hors taxes, en €`,'inputmode="decimal" '+v(t.abonnement_ht))}</div></details>`:'')+`<p class="n">${_t`Prix TTC, à recopier depuis la grille tarifaire du fournisseur.`}</p>`};
 F.querySelectorAll('[name=type]').forEach(r=>r.onchange=()=>{g=r.value;monter();$('suite').scrollIntoView({behavior:'smooth',block:'nearest'})});monter()}
const appliquer=async T=>{try{await envoyer('api/saisir',envoiTarifs(T));relire=true;chargerH();if(etat)charger()}catch(e){alert(e.message)}};
$('modtarifs').onclick=()=>histo&&editerOffre();
$('htarifs').onclick=e=>{const b=e.target.closest('button'),d=b?.dataset;if(!d||!histo)return;const T=histo.tarifs;
 if(d.offre)editerOffre(+d.offre);else if(d.choisir)appliquer(T.map((t,i)=>({...t,actuel:i===+d.choisir})));else if(d.retirer&&confirm(_t`Retirer « ${nomT(T[d.retirer].nom)} » de la liste ?`))appliquer(T.filter((_,i)=>i!==+d.retirer))};
$('modrevente').onclick=()=>histo&&saisie(_t`Revente du surplus`,ch('revente',_t`Prix de vente du kWh, en € (vide : pas de revente)`,`inputmode="decimal" ${histo.revente?`value="${histo.revente}"`:''}`),f=>envoiTarifs(histo.tarifs,{revente:f.revente.value}));
// Accueil : ce qui a été acheté dans chaque période du forfait.
function forfaitA(){const E=$('forfait'),L=(etat.periodes||[]).filter(x=>x.kwh>.05).sort((a,b)=>b.cout-a.cout),k=L.reduce((s,x)=>s+x.kwh,0);E.hidden=L.length<2;if(E.hidden)return;
 const m=Math.max(...L.map(x=>x.cout)),q=Math.max(...L.map(x=>x.kwh)),bas=L.filter(x=>x.niveau!=='hp').reduce((s,x)=>s+x.kwh,0)/k,cher=L.filter(x=>['rouge','pointe'].includes(x.jour)&&x.niveau==='hp'),ce=cher.reduce((s,x)=>s+x.cout,0),c=L.reduce((s,x)=>s+x.cout,0);
 E.innerHTML=`<div class="tete"><h2>${_t`Quand tu consommes`}</h2></div><p class="bilan">${ce>.01?_t`Les jours chers pèsent ${nb(100*ce/c,0)} % de ta facture, pour ${nb(100*cher.reduce((s,x)=>s+x.kwh,0)/k,0)} % de ta conso.`:_t`${nb(100*bas,0)} % de ta conso tombe au prix bas.`}</p>${L.map(x=>barre(periodeF(x),_t`${eur(x.cout/x.kwh,2)} le kWh`,x.cout/m,eur(x.cout),en(x.kwh,0,q),x.jour?CJOUR[x.jour]:CHEURE[x.niveau])).join('')}`}

let relire=false;                                  // des relevés ont changé : l'accueil sans mesures est à refaire
const PAGES={A:_t`Accueil`,G:_t`Diagnostic`,D:_t`Appareils`,M:_t`Ma maison`,H:_t`Historique`,R:_t`Réglages`};let ici='A';
function redessiner(){if(etat&&ici==='A')barres();if(etat&&'AD'.includes(ici)&&dernier)courbe(dernier);if(histo&&ici==='H'){mois();annuel();profil()}}
function page(v){if((!v||v==='A')&&vierge&&relire){location.hash='A';location.reload();return}ici=PAGES[v]?v:'A';for(const k in PAGES)$('page'+k).hidden=k!==ici;$('h1').textContent=PAGES[ici];
 // Un seul graphique de la journée, montré sur l'accueil comme dans les appareils.
 if(ici==='A')$('placejournee').after($('journee'));else if(ici==='D')$('pageD').append($('journee'));
 $('choixperiode').hidden=vierge||!'AGDM'.includes(ici);bulle();
 tous('#nav button').forEach(b=>b.dataset.v===ici?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current'));if(ici==='R')$('reglages').setAttribute('aria-current','page');else $('reglages').removeAttribute('aria-current');if(location.hash.slice(1)!==ici)history.replaceState(null,'','#'+ici);scrollTo(0,0);
 if('GR'.includes(ici))chargerN();if(ici==='G')chargerE();if('HR'.includes(ici))chargerH();else if(ici==='M')chargerM();else if(!etat||etat!==rendu)charger();else redessiner()}
addEventListener('hashchange',()=>{const v=location.hash.slice(1);if(PAGES[v]&&v!==ici)page(v)});
// Les réglages sont une action secondaire, hors du menu ; un second appui ramène à la page d'où l'on vient.
let avantR='A';$('reglages').onclick=()=>{if(ici==='R')return page(avantR);avantR=ici;page('R')};
$('nav').onclick=e=>{const b=e.target.closest('button');if(b)page(b.dataset.v)};
let largeur=innerWidth,attente;addEventListener('resize',()=>{if(innerWidth===largeur)return;largeur=innerWidth;clearTimeout(attente);attente=setTimeout(()=>{redessiner();if($('ucourbe'))courbeU();if(histo&&ici==='H')afficherH()},120)});
$('theme').onclick=e=>{const v=e.target.dataset.v;if(v){try{localStorage.setItem('theme',v)}catch(x){}presse('theme',appliquerTheme())}};presse('theme',appliquerTheme());
$('langue').innerHTML=Object.entries(LANGUES).map(([k,[n]])=>`<option value="${k}" lang="${k}" ${k===LANGUE?'selected':''}>${n}</option>`).join('');$('langue').onchange=e=>{try{localStorage.setItem('langue',e.target.value)}catch(x){}location.reload()};
dessiner();
{const v=location.hash.slice(1);if(v==='H'||v==='R'){page(v);direct()}else direct().finally(()=>page(v))}setInterval(direct,3000);
setInterval(()=>{if('AGD'.includes(ici)&&!vierge&&!document.querySelector('dialog[open]'))charger()},300000);
// Installation protégée : changer le mot de passe et se déconnecter.
api('api/acces').then(d=>{$('acces').hidden=!d.protege}).catch(()=>{});
$('quitter').onclick=async()=>{try{await envoyer('api/deconnexion',{})}catch(e){}location.href='connexion'};
$('chmot').onsubmit=async e=>{e.preventDefault();const F=e.target,m=$('etatmot');m.textContent='';try{await envoyer('api/mot-de-passe',{ancien:F.ancien.value,nouveau:F.nouveau.value});F.reset();m.textContent=_t`Mot de passe changé.`}catch(x){m.textContent=x.message}};
if('serviceWorker' in navigator&&isSecureContext)navigator.serviceWorker.register('sw.js').catch(()=>{});
