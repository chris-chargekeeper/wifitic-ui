const $=i=>document.getElementById(i), tous=(q,e=document)=>e.querySelectorAll(q), presse=(id,v)=>tous('button',$(id)).forEach(b=>b.setAttribute('aria-pressed',b.dataset.v===v)), S=['--s1','--s2','--s3'];
const FOND='Consommation permanente',RESTE='Non identifié',VOITURE='Voiture',APP='Appareils de la maison';
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const nb=(x,n=1)=>x.toLocaleString('fr-FR',{minimumFractionDigits:n,maximumFractionDigits:n});
const va=x=>x>=1000?nb(x/1000)+' kVA':Math.round(x)+' VA';
const duree=s=>s<5400?Math.round(s/60)+' min':nb(s/3600)+' h';
const TZ={timeZone:'Europe/Paris'}, hm=t=>new Date(t*1000).toLocaleTimeString('fr-FR',{...TZ,hour:'2-digit',minute:'2-digit'});
const jj=j=>j.slice(8)+'/'+j.slice(5,7);
const eur=(x,n=0)=>nb(x,n)+' €';
let etat=null, couches=[], vue='tableaux', dernier=null, jour=null, demandeJour=0, demandeEtat=0;
async function api(u,o){const r=await fetch(u,o);if(!r.ok)throw new Error((await r.text())||r.status);return r.json()}
function bulle(e,txt){const b=$('bulle');if(!txt){b.style.display='none';return}b.textContent=txt;b.style.display='block';
 b.style.left=Math.max(8,Math.min(e.clientX+14,innerWidth-b.offsetWidth-8))+'px';b.style.top=Math.max(8,e.clientY-b.offsetHeight-18)+'px'}
const survol=(el,txt)=>{el.onpointermove=el.onpointerdown=e=>bulle(e,typeof txt==='function'?txt(e):txt);el.onpointerleave=e=>{if(e.pointerType==='mouse')bulle()}};
addEventListener('scroll',()=>bulle(),{passive:true});document.addEventListener('pointerdown',e=>{if(!e.target.closest('svg.graphe'))bulle()});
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
function detailWifi(){const l=liaison,h=t=>new Date(t*1000).toLocaleString('fr-FR',{...TZ,day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',second:'2-digit'}),D=$('etatwifi'),R=[];
 if(l.vu)R.push(['Dernier contact',h(l.vu)]);if(l.recu!=null)R.push(['Mesures reçues sur 24 h',nb(100*l.recu,l.recu<1&&l.recu>.99?1:0)+' %']);if(l.mode)R.push(['Mode du Linky',l.mode]);
 if(l.copies){const c=l.copies,j=c.date?Math.round((new Date(l.aujourdhui)-new Date(c.date))/864e5):null,ko=j==null||j>1;R.push(['Dernière sauvegarde',`<span class="pt ${ko?'panne':c.meme_disque?'attention':'ok'}"></span> `+(j==null?'aucune':dl(c.date))+(!ko&&c.meme_disque?'<br><span class="n">sur le même disque que la base</span>':''),1])}
 for(const c of l.capteurs||[])R.push([`Capteur ${c.nom}`,`<span class="pt ${c.ok?'ok':'panne'}"></span> `+(c.ok?'connecté':c.vu?'muet depuis le '+h(c.vu):'jamais vu'),1]);
 D.innerHTML=`<h2><span class="pt ${l.niveau}"></span> ${esc(l.titre)}</h2><p>${esc(l.detail)}</p>${l.conseil?`<p><b>À faire :</b> ${esc(l.conseil)}</p>`:''}<table>${R.map(([a,b,html])=>`<tr><td>${esc(a)}<td class=r>${html?b:esc(b)}</tr>`).join('')}</table>${l.arret?'<ol class="suite"><li>Va sur l\'ordinateur où « Ma conso » est installée.</li><li>Ouvre son dossier et double-clique sur <b>Ma conso.command</b>.</li><li>Reviens ici : la page se reconnecte toute seule.</li></ol>':''}<div class="actions">${l.arret?'<button class="fort" data-a="essai">Réessayer</button>':`<button class="${l.niveau==='ok'?'':'fort'}" data-a="guide">${l.niveau==='ok'?'Aide et adresse du boîtier':l.niveau==='absent'?'Connecter pas à pas':'Reconnecter pas à pas'}</button>`}<button data-a="fermer">Fermer</button></div>`;
 tous('[data-a]',D).forEach(b=>b.onclick=()=>b.dataset.a==='guide'?ouvrirGuide():b.dataset.a==='essai'?direct():D.close())}
// Sans WifiTIC, l'accueil montre ce que l'on sait déjà grâce aux relevés.
let vierge=false;
// Équipements à dessiner : ceux que la maison possède vraiment, une fois connus.
let dessin='';
function dessiner(d){const N=etat?[...etat.postes,...etat.groupes].map(x=>typePicto(x.nom)):[],F=(d?.flux||[]).map(f=>f.genre),a=(...t)=>!etat||t.some(x=>N.includes(x)),
  o={pac:a('pac','clim'),auto:a('voiture','borne'),piscine:a('piscine','filtration'),solaire:F.includes('production'),batterie:F.includes('batterie')},k=JSON.stringify(o);
 if(k!==dessin){dessin=k;$('scene').innerHTML=scene(o)}}
async function sansMesure(){if(vierge)return;vierge=true;document.body.classList.add('vierge');tous('.mes').forEach(e=>e.hidden=true);$('choixperiode').hidden=true;
 $('videD').hidden=false;$('videD').innerHTML=picto('prise')+'<h2>Tes appareils apparaîtront ici</h2><p class="n">Dès que le WifiTIC sera branché, chaque appareil assez puissant sera reconnu avec son coût, ses horaires et son picto.</p>';
 if(!histo)await chargerH();const d=histo?.douze;$('surtitre').textContent=d?.cout?'Sur 12 mois, ta maison coûte':d?'Sur 12 mois':'Bienvenue';$('coutmois').textContent=d?.cout?eur(d.cout):d?nb(d.kwh,0)+' kWh':'Prêt';
 $('souscout').textContent=d?`${d.cout?nb(d.kwh,0)+' kWh, au tarif actuel, abonnement compris. ':''}Relevés jusqu'au ${dl(d.fin)}.`:'Ajoute tes relevés dans Réglages, ou branche le WifiTIC.';$('quand').textContent='';$('jauges').innerHTML='';accueilReleves();
 $('bilan').innerHTML=$('hbilan').innerHTML;$('chiffres').innerHTML=$('hchiffres').innerHTML;const b=document.createElement('button');b.className='fort';b.textContent=d?"Voir l'historique":'Ajouter mes relevés';b.style.marginTop='16px';b.onclick=()=>page(d?'H':'R');$('chiffres').after(b)}
$('etatwifi').addEventListener('close',()=>{guide=null});
$('voyant').onclick=()=>{guide=null;if(liaison){detailWifi();$('etatwifi').showModal()}};
async function direct(){
 try{const d=await api('api/direct');if(liaison?.arret){location.reload();return}voyant(d.liaison);if(!d.ts){sansMesure();return}
  const age=Date.now()/1000-d.ts;$('quand').textContent=age>180?'Dernière mesure le '+new Date(d.ts*1000).toLocaleString('fr-FR',TZ):'Mesuré à '+new Date(d.ts*1000).toLocaleTimeString('fr-FR',TZ);
  if(vierge){location.reload();return}$('live').hidden=false;$('total').textContent=va(d.total);
  const L=Object.entries(d.tableaux).map(([n,v])=>[n,v,etat?couleur(n):'--s1']);
  if(L.length)L.push(['Reste de la maison',Math.max(0,d.total-L.reduce((s,x)=>s+x[1],0)),'--g']);else d.phases.slice(0,etat?.jours.length?etat.nb:3).forEach((p,i)=>L.push(['Phase '+(i+1),p,S[i]]));
  dessiner(d);const G={production:['Solaire','produit',''],batterie:['Batterie','se décharge','se charge'],reseau:['Réseau','achat','injection']},FL=(d.flux||[]).map(f=>[G[f.genre][0],Math.abs(f.w),Math.abs(f.w)<20?'au repos':G[f.genre][f.w>=0?1:2]]);
  $('jauges').innerHTML=FL.map(([n,w,s])=>`<div class="puce">${picto(n,true,'petit')}<span>${n}, ${s}<b>${va(w).replace('VA','W')}</b></span></div>`).join('')+L.map(([n,p])=>`<div class="puce">${/^Phase/.test(n)?'':picto(n,true,'petit')}<span>${esc(n)}<b>${va(p)}</b></span></div>`).join('');
  const actif=(c,q)=>document.querySelector(c)?.classList.toggle('marche',L.some(([n,p])=>q.test(n)&&p>300));actif('.s-pac',/pac(?!.*piscine)/i);actif('.s-piscine',/piscine/i);actif('.s-auto',/voiture|borne/i)
 }catch(e){$('quand').textContent='Programme injoignable';voyant({niveau:'panne',titre:'Ma conso est arrêtée',detail:"L'application ne répond plus sur l'ordinateur qui la fait tourner. Le WifiTIC n'est pas en cause, et tes données sont conservées.",arret:true,capteurs:[]})}}

async function charger(){
 if(vierge)return;
 const n=++demandeEtat;document.querySelector('main').classList.add('charge');
 try{const e=await api('api/etat?'+qp());if(n!==demandeEtat)return;etat=e;afficher();direct();
  const js=etat.jours.map(j=>j.jour);if(!js.includes(jour))jour=js.at(-1);if(jour)await chargerJour()
 }catch(e){$('attente').hidden=false;$('attente').textContent='Analyse impossible : '+e.message}
 finally{if(n===demandeEtat)document.querySelector('main').classList.remove('charge')}}

function afficher(){
 $('demo').hidden=!etat.demo;$('vue').hidden=!etat.tableaux.length;
 $('bilan').innerHTML=(etat.bilan.length?etat.bilan:['Pas encore de mesures.']).map(b=>`<p class="bilan">${esc(b)}</p>`).join('');
 const p=etat.jours.filter(j=>!j.partiel),moy=k=>p.reduce((s,j)=>s+j[k],0)/p.length,C=[];
 if(p.length){if(etat.prix)C.push([eur(moy('cout')*30),'par mois à ce rythme, hors abonnement'],[eur(moy('cout'),2),'par jour en moyenne']);C.push([nb(moy('kwh'))+' kWh','par jour en moyenne'])}
 const r=etat.postes.find(p=>p.nom===RESTE);if(etat.postes.length)C.push([nb(100*(1-(r?r.part:0)),0)+' %',etat.prix?'du coût expliqué':'de la consommation expliquée']);
 $('chiffres').innerHTML=C.map(([a,b])=>`<div><b>${a}</b>${b}</div>`).join('');
 gourmands();agir(etat.constats)
 classement();barres();variations();tableau()}

const SOURCES={'mesuré':'mesuré par capteur','sessions':'mesuré par la borne','permanent':'estimé la nuit','reste':'solde','reconnu':'reconnu dans le signal','à nommer':'reconnu, à nommer'};
// L'essentiel d'un coup d'œil : les trois premiers en grand, puis toute la facture en une bande.
function tuiles(L,total,fin){$('attente').hidden=true;
 $('podium').innerHTML=L.slice(0,3).map((p,i)=>`<article class="tuile"><span class="rang">${i+1}</span>${picto(p.sujet||p.nom,!p.flou,'geant')}<div><h3>${esc(p.nom)}</h3><p class="prixt">${p.prix}</p><p class="n">${p.sous}</p></div></article>`).join('');
 $('bande').innerHTML=L.length>1?`<p class="n">${fin}</p><div class="segments" role="img" aria-label="${esc(L.map(p=>p.nom+' '+nb(100*p.part,0)+' %').join(', '))}">${L.map((p,i)=>`<span data-i="${i}" style="flex-grow:${Math.max(.004,p.part)};--c:var(${p.c})">${p.part>.09?picto(p.sujet||p.nom,!p.flou,'petit'):''}</span>`).join('')}</div>`:'';
 tous('.segments>span').forEach(e=>{const p=L[e.dataset.i];survol(e,`${p.nom}\n${p.prix.replace(/<[^>]+>/g,'')}, ${nb(100*p.part,0)} %`)})}
function gourmands(){const px=etat.prix,n=Math.max(1,etat.jours.length),L=etat.postes.map(p=>{const m=30/n,d=p.avant!=null&&p.jour!=null?p.jour-p.avant:null;
  return {nom:p.nom,flou:p.genre==='à nommer'||p.genre==='reste',part:p.part,c:couleur(p.nom),prix:px?`${eur(p.cout*m)} <small>par mois</small>`:`${nb(p.kwh*m,0)} kWh <small>par mois</small>`,sous:`${nb(100*p.part,0)} % ${px?'de la facture':'de la conso'}${d==null||Math.abs(d)<.1?'':d>0?', en hausse':', en baisse'}`}});
 const p=etat.jours.filter(j=>!j.partiel),moy=k=>p.reduce((s,j)=>s+j[k],0)/p.length;
 if(p.length){const passe=!/^jours/.test(periode.q),tot=etat.jours.reduce((s,j)=>s+j[px?'cout':'kwh'],0),v=x=>px?eur(x):nb(x,0)+' kWh',mois=v(moy(px?'cout':'kwh')*30),court=etat.premier>etat.du?` Mesures depuis le ${dl(etat.premier)}.`:'';
  $('surtitre').textContent=passe?periode.nom:px?'À ce rythme, un mois te coûte':'À ce rythme, un mois consomme';$('coutmois').textContent=passe?v(tot):mois;
  $('souscout').textContent=`${nb(moy('kwh'),0)} kWh par jour${px?', hors abonnement':''}. ${passe?'À ce rythme, un mois : '+mois:periode.nom+' : '+v(tot)}.${court}`}else{const debut=/^jours/.test(periode.q);$('surtitre').textContent=debut?'Les mesures arrivent':periode.nom;$('coutmois').textContent=debut?"C'est parti":'–';$('souscout').textContent=debut?"Le coût d'un mois s'affichera après une première journée complète.":'Aucune journée complète sur cette période.'}
 production();$('attente').hidden=!!L.length;if(!L.length)$('attente').textContent=/^jours/.test(periode.q)?'Tes appareils apparaîtront ici au fil de leurs démarrages. Un classement fiable demande environ une semaine.':'Aucune mesure sur cette période.'
 tuiles(L,1,'Toute ta consommation, du plus gros poste au plus petit')}
// Panneaux et batterie : visible seulement s'ils existent.
function production(){const e=etat.energie,E=$('energie');E.hidden=!e;if(!e)return;const C=[],k=x=>nb(x,x<10?1:0)+' kWh';
 if(e.production)C.push([k(e.produit),'produits sur la période']);if(e.complet){if(e.production&&e.produit)C.push([nb(100*e.garde/e.produit,0)+' %','de ta production utilisée chez toi'],[k(e.injecte),'injectés dans le réseau']);C.push([nb(100*e.autonomie,0)+' %','de ta conso couverte sans achat']);if(e.evite)C.push([eur(e.evite),"d'achat évité, estimation"])}
 if(e.batterie)C.push([k(e.decharge),'rendus par la batterie']);
 E.innerHTML=`<div class="tete"><h2>Ta production</h2></div><div class="duo">${e.production?picto('solaire',true,'geant'):''}${e.batterie?picto('batterie',true,'geant'):''}<div class="chiffres">${C.map(([a,b])=>`<div><b>${a}</b>${b}</div>`).join('')}</div></div>${e.complet?'<p class="n">Le coût des appareils tient compte du soleil : chaque kWh de la journée porte la même part achetée.</p>':'<p class="n">Ajoute un capteur sur l\'arrivée du réseau (« genre » : « reseau ») pour connaître la part injectée et la vraie consommation de la maison. En attendant, seule l\'énergie achetée est analysée.</p>'}`}
// Où agir : du plus gros montant en jeu au plus petit. Les problèmes de collecte passent en dernier.
function agir(C){const E=$('constats');E.hidden=!C.length;const L=[...C].sort((a,b)=>(b.mois||0)-(a.mois||0));
 E.innerHTML=`<div class="tete"><h2>Où agir pour baisser la facture</h2></div><div class="actionsc">${L.map((c,i)=>`<article class="agir ${i||!c.mois?'':'premier'}">${picto(c.sujet||'inconnu',!!c.sujet)}<div><h3>${esc(c.action)}</h3>${c.mois?`<p class="enjeu"><b>${eur(c.mois)}</b> par ${c.an?'an à gagner':'mois en jeu'}</p>`:''}<details class="n"><summary>${c.urgent?'À regarder vite : pourquoi':'Pourquoi'}</summary><p>${esc(c.texte)}</p></details></div></article>`).join('')}</div>${L.some(c=>c.an)?'<p class="n">Ordres de grandeur, calculés sur tes relevés. Ils se recoupent, ne les additionne pas.</p>':L.some(c=>c.mois)?'<p class="n">« En jeu » : ce que coûte le point signalé, au maximum. Ces montants peuvent se recouper, ne les additionne pas.</p>':''}`}
// Sans WifiTIC, les relevés mensuels disent déjà quelle saison coûte et combien rapporterait un retour en arrière.
function accueilReleves(){const h=histo,R=h?.repartition,px=h?.prix_moyen,A=(h?.civiles||[]).filter(a=>!a.en_cours),C=[];
 if(R){const f=(nom,sujet,k,c,sous)=>({nom,sujet,part:k/R.total,k,c,prix:px?`${eur(k*px)} <small>par an</small>`:`${nb(k,0)} kWh <small>par an</small>`,sous:`${nb(100*k/R.total,0)} % du total. ${sous}`});
  $('titregourmands').textContent="Ce qui pèse dans l'année";
  tuiles([f("Toute l'année",'maison',R.base,'--s5','Cuisson, eau chaude, veilles…'),f("L'hiver en plus",'chauffage',R.hiver,'--s1','Surtout le chauffage'),f("L'été en plus",'piscine',R.ete,'--s2','Piscine, clim'),f('Avril et octobre','inconnu',R.autre,'--g','')].sort((a,b)=>b.k-a.k),1,"Les 12 derniers mois. Le détail par appareil viendra avec le WifiTIC.")}
 else $('attente').textContent='Ajoute 12 relevés mensuels dans Réglages, ou branche le WifiTIC, pour voir ce qui pèse.';
 const der=A.at(-1),min=A.reduce((a,b)=>!a||b.kwh<a.kwh?b:a,null);
 if(px&&der&&min&&min!==der&&der.kwh>1.05*min.kwh)C.push({action:`Retrouve ta conso de ${min.an}`,sujet:'maison',mois:(der.kwh-min.kwh)*px,an:true,texte:`${der.an} : ${nb(der.kwh,0)} kWh, contre ${nb(min.kwh,0)} en ${min.an}. Le montant est l'écart entre ces deux années, au tarif actuel.`});
 if(px&&R)C.push({action:"Allège ce qui consomme toute l'année",sujet:FOND,mois:R.base*.1*px,an:true,texte:`Même le mois le plus sobre consomme ${nb(R.par_jour)} kWh par jour. Le montant correspond à 10 % de moins sur cette base.`});
 if(px&&R&&R.hiver>.1*R.total)C.push({action:'Surveille le chauffage',sujet:'pompe à chaleur',mois:R.hiver*.1*px,an:true,texte:`De novembre à mars, tu consommes ${nb(R.hiver,0)} kWh de plus que ta base. Le montant correspond à 10 % de moins.`});
 if(px&&R&&R.ete>.1*R.total)C.push({action:'Raccourcis la filtration de la piscine',sujet:'piscine',mois:R.ete*.1*px,an:true,texte:`De mai à septembre, tu consommes ${nb(R.ete,0)} kWh de plus que ta base. Le montant correspond à 10 % de moins ; à vérifier si c'est bien la piscine.`});
 agir(C)}
let vuec='postes';
const poste=(nom,sous,part,val,droite,c,p='')=>`<div class="poste ${p?'':'nu'}">${p}<span class="nom">${nom}<span class="n">${sous}</span></span><span class="val"><b>${val}</b><span class="n">${droite}</span></span><span class="piste"><i style="width:${Math.max(0,100*part)}%;background:var(${c||'--s1'})"></i></span></div>`;
function classement(){
 const px=etat.prix,k=px?'cout':'kwh',T=vuec==='lieux',L=T?etat.lieux:etat.postes,m=Math.max(...L.map(p=>p[k]))||1;
 presse('vuec',vuec);
 $('titrepostes').textContent=!T&&L.some(p=>p.avant!=null)?'Évolution en kWh par jour, par rapport à la période précédente':'';
 $('postes').innerHTML=L.map(p=>{const d=!T&&p.avant!=null&&p.jour!=null?p.jour-p.avant:null;
  const sous=T?(p.mesure?'mesuré':'estimé')+(p.appareils.length?' : '+p.appareils.join(', '):''):p.piste?p.piste+' ?':SOURCES[p.genre];
  return poste(esc(p.nom),esc(sous),p[k]/m,px?eur(p.cout,p.cout<10?2:0):nb(p.kwh,0)+' kWh',nb(p.part*100,0)+' %'+(d==null?'':' · '+(Math.abs(d)<.1?'stable':(d>0?'▲ +':'▼ −')+nb(Math.abs(d)))),couleur(p.nom),picto(p.nom,p.genre!=='à nommer'))}).join('');
 $('notepostes').textContent=!L.length?'':T?'Un tableau sans capteur ne compte que les appareils que tu y as rattachés ; le reste est dans Maison.':'La somme des postes est le total du compteur Linky.'}
$('vuec').onclick=e=>{if(e.target.dataset.v){vuec=e.target.dataset.v;if(etat)classement()}};

function preparer(){
 const seuls=new Set([...etat.tableaux,VOITURE,FOND,RESTE]),z=()=>etat.jours.map(()=>0),app=z();
 for(const [n,v] of Object.entries(etat.par_jour))if(!seuls.has(n))v.forEach((x,i)=>app[i]+=x);
 couches=[...etat.tableaux,VOITURE].map(n=>[n,etat.par_jour[n]||z()]);couches.push([APP,app],[FOND,etat.par_jour[FOND]||z()],[RESTE,etat.par_jour[RESTE]||z()]);
 couches=couches.filter(c=>c[1].some(x=>x>.05))}

function barres(){
 const js=etat.jours;preparer();if(!js.length){$('barres').innerHTML='';return}
 $('legjours').innerHTML=couches.map(([n])=>`<span><i style="background:var(${couleur(n)})"></i>${esc(n)}</span>`).join('');
 const W=$('barres').clientWidth;if(!W)return;const H=W<600?230:270,m=Math.max(...js.map(j=>j.kwh))||1,y=v=>H-26-(H-44)*v/m,w=(W-36)/js.length,b=Math.min(34,w*.74),pasj=Math.ceil(js.length*44/(W-36));
 let s=grille(m,y,36,W,v=>nb(v,0));
 js.forEach((j,i)=>{const x=36+w*i+(w-b)/2;let bas=0;const haut=couches.reduce((a,[,v],k)=>v[i]/m>.004?k:a,-1);
  s+=`<g class="jour ${j.jour===jour?'sel':''}" data-i="${i}" data-j="${j.jour}" tabindex="0" role="button" aria-label="${jj(j.jour)}, ${nb(j.kwh)} kWh">`;
  couches.forEach(([n,v],k)=>{const h=(H-44)*v[i]/m;if(h>.5)s+=k===haut?barreV(x,y(bas+v[i]),b,Math.max(.5,h-(bas?1.5:0)),couleur(n),`opacity="${j.partiel?.45:1}"`):`<rect x="${x}" y="${y(bas+v[i])}" width="${b}" height="${Math.max(.5,h-(bas?1.5:0))}" fill="var(${couleur(n)})" opacity="${j.partiel?.45:1}"/>`;bas+=v[i]});
  s+=(i%pasj?'':`<text x="${x+b/2}" y="${H-7}" text-anchor="middle">${jj(j.jour)}</text>`)+`<rect class="z" x="${36+w*i}" y="8" width="${w}" height="${H-8}" rx="8" fill="transparent"/></g>`});
 $('barres').innerHTML=graphe(W,H,'Consommation en kWh par jour et par poste',s,'group');
 $('barres').querySelectorAll('.jour').forEach(g=>{const i=+g.dataset.i,j=js[i];
  const t=`${jj(j.jour)} : ${nb(j.kwh)} kWh`+(etat.prix?`, ${eur(j.cout,2)}`:'')+(j.temp!=null?`, ${nb(j.temp)} °C`:'')+[...couches].reverse().filter(c=>c[1][i]>.05).map(([n,v])=>`\n${n} : ${nb(v[i])} kWh`).join('')+(j.refait>=.05?`\nreconstitués : ${nb(j.refait)} kWh`:'')+(j.partiel?'\njournée incomplète':'');
  survol(g,t);let doigt=false;g.addEventListener('pointerdown',e=>doigt=e.pointerType!=='mouse');
  g.onclick=()=>{const deja=jour===j.jour;jour=j.jour;chargerJour();if(doigt&&!deja)return;bulle();page('D');$('titre').scrollIntoView({block:'start'})};g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();g.onclick()}}});
 const r=js.reduce((s,j)=>s+j.refait,0);
 $('note').textContent='En kWh. Touche ou clique sur un jour pour ouvrir son détail. Barres pâles : journées incomplètes.'+(r>=.05?` ${nb(r)} kWh ont été reconstitués après une interruption.`:'')}

function variations(){
 const v=etat.variations;let h='';
 if(v){const L=v.postes.map(p=>({...p,d:p.fort-p.calme})).filter(p=>Math.abs(p.d)>=.3).sort((a,b)=>b.d-a.d).slice(0,6),m=Math.max(...L.map(p=>Math.abs(p.d)))||1;
  h=`<p>Les jours les plus chargés consomment <b>${nb(v.fort,0)} kWh</b>, contre <b>${nb(v.calme,0)} kWh</b> les jours calmes. L'écart vient de :</p>`+
  L.map(p=>poste(esc(p.nom),'',Math.abs(p.d)/m,(p.d>0?'+':'−')+nb(Math.abs(p.d))+' kWh','',couleur(p.nom),picto(p.nom,!/^G\d+$/.test(p.nom),'petit'))).join('')+
  `<p class="n">Comparaison du tiers de jours le plus élevé et du tiers le plus bas, sur ${v.jours} jours complets.</p>`}
 else h='<p class="n">Il faut au moins 7 jours complets et des écarts nets pour comparer.</p>';
 for(const c of etat.climat)h+=`<p>${esc(c.nom||'La maison')} : chaque degré de moins ajoute environ <b>${nb(c.degre)} kWh par jour</b>. Depuis une semaine : ${nb(c.constate,0)} kWh par jour, pour ${nb(c.attendu,0)} attendus à cette température.</p>`;
 $('variations').innerHTML=h}

async function chargerJour(){
 if(!etat||!jour)return;
 const n=++demandeJour,js=etat.jours.map(j=>j.jour),i=js.indexOf(jour);
 $('avant').disabled=i<=0;$('apres').disabled=i>=js.length-1;
 document.querySelectorAll('.jour').forEach(g=>g.classList.toggle('sel',g.dataset.j===jour));
 $('titre').textContent='Journée du '+new Date(jour+'T12:00').toLocaleDateString('fr-FR',{weekday:'long',day:'numeric',month:'long'});
 const d=await api(`api/jour?date=${jour}&${qp()}`);if(n===demandeJour){dernier=d;courbe(d)}}

function courbe(d){
 const W=$('courbe').clientWidth;if(!W)return;const etroit=W<640,PH=etroit?200:250,LH=etroit?36:28;
 const T=vue==='tableaux'&&etat.tableaux.length>0,noms_=T?[...etat.tableaux,'Reste de la maison']:S.slice(0,etat.nb).map((_,i)=>'Phase '+(i+1)),N=noms_.length,
  coul=i=>T?(i<N-1?couleur(noms_[i]):'--g'):S[i],
  P=d.points.map(p=>T?[p[0],...p[2],Math.max(0,p[1].reduce((a,b)=>a+b,0)-p[2].reduce((a,b)=>a+b,0))]:[p[0],...p[1]]),X0=etroit?34:158,X1=W-8,x=t=>X0+(X1-X0)*(t-d.debut)/(d.fin-d.debut),tot=p=>p.slice(1,N+1).reduce((a,b)=>a+b,0);
 const m=Math.max(1000,...P.map(tot)),y=v=>PH-(PH-25)*v/m;
 const noms=[...new Set(d.cycles.map(c=>c.nom))],H=PH+34+noms.length*LH;
 $('legende').innerHTML=noms_.map((n,i)=>`<span><i style="background:var(${coul(i)})"></i>${esc(n)}</span>`).join('');
 let s=d.trous.map(([a,b])=>`<rect x="${x(a)}" y="25" width="${x(b)-x(a)}" height="${PH-25}" fill="var(--trou)"/><text x="${(x(a)+x(b))/2}" y="40" text-anchor="middle">${x(b)-x(a)>70?'Interruption':''}</text>`).join('');
 s+=echelle(m).map(v=>`<line x1="${X0}" x2="${X1}" y1="${y(v)}" y2="${y(v)}" stroke="var(--l)"/><text x="${X0-8}" y="${y(v)+4}" text-anchor="end">${nb(v/1000)}</text>`).join('')+`<text x="${X0-8}" y="14" text-anchor="end">kVA</text>`;
 const blocs=[];let b=[];P.forEach((p,i)=>{if(i&&p[0]-P[i-1][0]>d.pas*1.5){blocs.push(b);b=[]}b.push(p)});if(b.length)blocs.push(b);
 for(const b of blocs){let bas=b.map(()=>0);for(let i=0;i<N;i++){const haut=b.map((p,k)=>bas[k]+p[i+1]);
  s+=`<path d="M${b.map((p,k)=>x(p[0]).toFixed(1)+' '+y(haut[k]).toFixed(1)).join('L')}L${b.map((p,k)=>x(p[0]).toFixed(1)+' '+y(bas[k]).toFixed(1)).reverse().join('L')}Z" fill="var(${coul(i)})" fill-opacity=".85"/>`;bas=haut}}
 for(let h=0;h<=24;h+=etroit?6:3)s+=`<text x="${X0+(X1-X0)*h/24}" y="${PH+17}" text-anchor="${h===24?'end':'middle'}">${h} h</text>`;
 noms.forEach((n,i)=>{const Y=PH+28+i*LH,by=etroit?Y+17:Y+5;s+=`<line x1="${etroit?0:X0}" x2="${X1}" y1="${Y+LH-2}" y2="${Y+LH-2}" stroke="var(--l)"/><text class="fortt" x="${etroit?0:X0-8}" y="${Y+(etroit?12:16)}" text-anchor="${etroit?'start':'end'}">${esc(n.length>20?n.slice(0,19)+'…':n)}</text>`;
  d.cycles.filter(c=>c.nom===n).forEach(c=>{const a=x(Math.max(c.debut,d.debut)),z=x(Math.min(c.fin,d.fin));s+=`<rect x="${a}" y="${by}" width="${Math.max(4,z-a)}" height="13" rx="5" fill="${c.alerte?'var(--al)':'var(--s1)'}"/>`})});
 s+=`<line id="curseur" y1="25" y2="${H-8}" stroke="var(--t)" stroke-dasharray="3 3" visibility="hidden"/>`;
 $('courbe').innerHTML=graphe(W,H,'Puissance au fil de la journée et appareils détectés',s)+(noms.length?'':'<p class="n">Aucun appareil détecté ce jour-là.</p>');
 const svg=$('courbe').firstChild,cur=$('curseur');
 const cacher=()=>{cur.setAttribute('visibility','hidden');bulle()};svg.onpointerleave=e=>{if(e.pointerType==='mouse')cacher()};
 svg.onpointerdown=svg.onpointermove=e=>{const X=e.clientX-svg.getBoundingClientRect().left;if(X<X0||X>X1){cacher();return}
  const t=d.debut+(X-X0)/(X1-X0)*(d.fin-d.debut);cur.setAttribute('x1',X);cur.setAttribute('x2',X);cur.setAttribute('visibility','visible');
  const p=P.reduce((a,b)=>Math.abs(b[0]-t)<Math.abs(a[0]-t)?b:a,P[0]);let txt=hm(t);
  if(p&&Math.abs(p[0]-t)<d.pas*1.5){txt+=' : '+va(tot(p));for(let i=0;i<N;i++)txt+=`\n${noms_[i]} : ${va(p[i+1])}`}else txt+=' : pas de mesure';
  const c=[...new Set(d.cycles.filter(c=>c.debut<=t&&t<c.fin).map(c=>c.nom))];if(c.length)txt+='\nEn marche : '+c.join(', ');bulle(e,txt)}}

const envoyer=(u,d)=>api(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
function tableau(){
 const lieux=[...new Set(['Maison',...etat.tableaux,...etat.groupes.map(g=>g.lieu),...etat.absents.map(g=>g.lieu)])];
 $('lieux').innerHTML=lieux.map(l=>`<option value="${esc(l)}">`).join('');
 const rangs=[...etat.groupes,...etat.absents.map(a=>({...a,connu:true,tableau:'',absent:true}))],bloc=(a,b)=>`<div><dt>${a}</dt><dd>${b}</dd></div>`;
 $('appareils').innerHTML=rangs.map((g,i)=>{const m=g.absent?1:Math.max(...g.heures)||1;return `<article class="appareil"><div class="haut">${picto(g.nom,g.connu)}<span>${g.connu?esc(g.nom):esc(g.nom)+', à nommer'}<span class="n">${g.connu?esc(g.lieu):'Peut-être : '+esc(g.piste)}</span></span></div>`+
  (g.absent?`<p class="n">Pas vu sur la période, ${va(g.v.reduce((a,b)=>a+b,0))}.</p>`:`<dl>${bloc('Conso',nb(g.kwh,g.kwh<10?1:0)+' kWh')}${bloc('Puissance',va(g.va))}${bloc('Durée',duree(g.duree))}</dl><svg class="heures" viewBox="0 0 240 36" preserveAspectRatio="none" role="img" aria-label="Répartition sur 24 heures">${g.heures.map((v,h)=>`<rect x="${h*10+1}" y="${35-33*v/m}" width="8" height="${Math.max(1.5,33*v/m)}" rx="2" fill="var(--s1)" opacity="${v?1:.25}"/>`).join('')}</svg><span class="n">De 0 h à minuit. ${g.nb} fois, phase${g.phases.length>1?'s':''} ${g.phases.replaceAll('+',', ')}.</span>`)+
  `<button data-i="${i}" ${g.connu?'':'class="fort"'}>${g.connu?'Modifier':'Donner un nom'}</button></article>`}).join('')||'<p class="n">Aucun appareil reconnu sur la période.</p>';
 tous('button',$('appareils')).forEach(b=>b.onclick=()=>modifier(rangs[b.dataset.i]))}

function modifier(g){const D=$('saisie');
 D.innerHTML=`<h2>${g.connu?esc(g.nom):'Nommer '+esc(g.nom)}</h2><form style="display:block"><span id="apercu">${picto(g.nom,g.connu)}</span> <span class="n">Le picto suit le nom : essaie « Four », « Clim salon » ou « Lave-linge ».</span><label>Nom<input name="nom" maxlength="40" required value="${g.connu?esc(g.nom):''}"></label><label>Tableau<input name="lieu" list="lieux" maxlength="40" value="${esc(g.tableau||g.lieu)}" ${g.tableau?'disabled':''}></label>${g.tableau?'<p class="n">Mesuré par le capteur de ce tableau.</p>':''}<p class="n" role="alert"></p><div class="actions"><button class="fort">Enregistrer</button><button type="button" class="fermer">Annuler</button>${g.connu?'<button type="button" class="oubli">Oublier</button>':''}</div></form>`;
 const F=D.querySelector('form'),dire=t=>D.querySelector('[role=alert]').textContent=t;F.nom.oninput=()=>$('apercu').innerHTML=picto(F.nom.value,!!F.nom.value.trim());D.querySelector('.fermer').onclick=()=>D.close();
 const agir=async(u,d)=>{tous('button',D).forEach(b=>b.disabled=true);dire('Calcul…');try{await envoyer(u,d);D.close();await charger()}catch(e){tous('button',D).forEach(b=>b.disabled=false);dire('Non enregistré : '+e.message)}};
 F.onsubmit=e=>{e.preventDefault();agir('api/nommer',{ancien:g.connu?g.nom:null,v:g.v,nom:F.nom.value,tableau:g.tableau||F.lieu.value})};
 const o=D.querySelector('.oubli');if(o)o.onclick=()=>confirm(`Oublier « ${g.nom} » ? Ses mesures sont conservées, il redeviendra un groupe à nommer.`)&&agir('api/oublier',{nom:g.nom});
 D.showModal()}

// Assistant : on éteint puis on rallume l'appareil, et le programme cherche ce qui a bougé.
let essai=0;
function assistant(){
 const D=$('assist'),n=++essai,vivant=()=>n===essai&&D.open;let nom='',lieu='Maison',lent=false,temps=[];
 const inter=()=>etat.interrupteurs.length?`<p class="n">Maison fictive, actionne ici :</p><div class="actions" style="margin-top:4px">${etat.interrupteurs.map(x=>`<button type="button" data-int="${esc(x.nom)}">${esc(x.nom)} : ${x.marche?'allumé':'éteint'}</button>`).join('')}</div>`:'';
 const montrer=h=>{D.innerHTML=h;const f=D.querySelector('.fermer');if(f)f.onclick=()=>D.close();
  D.querySelectorAll('[data-int]').forEach(b=>b.onclick=async()=>{const x=etat.interrupteurs.find(x=>x.nom===b.dataset.int);etat.interrupteurs=(await envoyer('api/interrupteur',{nom:x.nom,marche:!x.marche})).interrupteurs;
   D.querySelectorAll('[data-int]').forEach(b=>{b.textContent=b.dataset.int+' : '+(etat.interrupteurs.find(x=>x.nom===b.dataset.int).marche?'allumé':'éteint')})})};
 const erreur=e=>vivant()&&(montrer(`<h2>Identification interrompue</h2><p>${esc(e.message)}</p><div class="actions"><button class="fort" id="re">Recommencer</button><button class="fermer">Fermer</button></div>`),$('re').onclick=debut);
 const noter=async()=>{const d=await api('api/direct');if(!d.ts||d.heure-d.ts>90)throw new Error('Le compteur ne transmet plus de mesures.');temps.push(d.heure)};
 const attendre=async(s,t)=>{for(;s>0;s--){if(!vivant())return false;montrer(`<h2>${t}</h2><p class="compte" role="timer">${s} s</p><p class="n">N'allume et n'éteins rien d'autre.</p><div class="actions"><button class="fermer">Annuler</button></div>`);await new Promise(r=>setTimeout(r,1000))}return vivant()};
 function debut(){temps=[];
  montrer(`<h2>Identifier un appareil</h2><p>Allume l'appareil et laisse-le tourner normalement, une minute au moins. Évite de lancer autre chose pendant l'essai.</p><form id="f1" style="display:block"><label>Nom<input name="nom" maxlength="40" required value="${esc(nom)}" placeholder="Clim chambre"></label><label>Tableau, si tu le connais<input name="lieu" list="lieux" maxlength="40" value="${esc(lieu)}"></label><label><input type="checkbox" name="lent" ${lent?'checked':''} > Démarre doucement (clim, pompe à chaleur)</label>${inter()}<div class="actions"><button class="fort">Il tourne, commencer</button><button type="button" class="fermer">Annuler</button></div></form>`);
  $('f1').onsubmit=async e=>{e.preventDefault();const f=e.target;nom=f.nom.value.trim();lieu=f.lieu.value.trim()||'Maison';lent=f.lent.checked;if(!nom)return;
   try{await noter();etape('Éteins',"C'est éteint",20,()=>etape('Rallume',"C'est rallumé",lent?240:20,resultat))}catch(err){erreur(err)}}}
 function etape(verbe,bouton,s,suite){
  montrer(`<h2>${verbe} « ${esc(nom)} » maintenant</h2><p>Puis confirme aussitôt.</p>${inter()}<div class="actions"><button class="fort" id="fait">${bouton}</button><button class="fermer">Annuler</button></div>`);
  $('fait').onclick=async()=>{try{if(await attendre(s,'Mesure en cours')){await noter();await suite()}}catch(err){erreur(err)}}}
 async function resultat(){
  const r=await envoyer('api/identifier',{temps});if(!vivant())return;
  const pb={rien:"Aucun changement net n'a été vu. L'appareil consomme peut-être trop peu, ou il ne s'était pas vraiment arrêté.",instable:"L'arrêt et le redémarrage ne se ressemblent pas : un autre appareil a sans doute changé en même temps, ou celui-ci démarre doucement.",plusieurs:'Deux tableaux ont bougé en même temps : impossible de trancher.'}[r.etat];
  if(pb){montrer(`<h2>Pas de résultat sûr</h2><p>${pb}</p><div class="actions"><button class="fort" id="re">Recommencer</button><button class="fermer">Fermer</button></div>`);$('re').onclick=debut;return}
  const ph=r.phases.length>1?'phases '+r.phases.replaceAll('+',', '):'phase '+r.phases,ou=r.tableau||lieu,L=[];
  if(r.tableau)L.push(r.tableau===lieu?`Le capteur confirme qu'il est sur le tableau ${esc(r.tableau)}.`:`Le capteur montre qu'il est sur le tableau <b>${esc(r.tableau)}</b>, pas sur ${esc(lieu)}. Ce sera corrigé.`);
  else if(etat.tableaux.includes(lieu)){L.push(`Il n'est pas sur le tableau ${esc(lieu)} : son capteur n'a rien vu. Il sera rattaché à Maison.`)}
  if(!r.suivi)L.push("C'est trop faible pour être suivi automatiquement (il faut au moins 300 VA). Il restera dans la consommation permanente ou non identifiée.");
  else if(r.deja&&r.deja.connu&&r.deja.nom!==nom)L.push(`Attention : ce signal ressemble à « ${esc(r.deja.nom)} ». Les deux seront confondus.`);
  else if(r.deja&&!r.deja.connu)L.push(`Il correspond au groupe ${esc(r.deja.nom)}, déjà vu ${r.deja.nb} fois : son historique sera repris.`);
  montrer(`<h2>« ${esc(nom)} » : ${va(r.va)}, ${ph}</h2>${L.map(l=>`<p>${l}</p>`).join('')}<p class="n">Cela correspond-il à l'appareil ?</p><div class="actions">${r.suivi?'<button class="fort" id="ok">Oui, enregistrer</button>':''}<button id="re">Recommencer</button><button class="fermer">Fermer</button></div>`);
  $('re').onclick=debut;
  if(r.suivi)$('ok').onclick=async()=>{$('ok').disabled=true;$('ok').textContent='Calcul…';const connu=[...etat.groupes.filter(g=>g.connu),...etat.absents].some(g=>g.nom===nom);
   const place=r.tableau||(etat.tableaux.includes(ou)?'Maison':ou);
   try{await envoyer('api/nommer',{nom,ancien:connu?nom:null,v:r.deja&&!r.deja.connu?r.deja.v:r.v,tableau:place});D.close();await charger()}catch(err){erreur(err)}}}
 D.showModal();debut()}
$('ident').onclick=()=>etat&&assistant();

function choisir(v){vue=v;presse('vue',v);if(dernier)courbe(dernier)}
$('vue').onclick=e=>e.target.dataset.v&&choisir(e.target.dataset.v);choisir('tableaux');
const pas=n=>()=>{const js=etat.jours.map(j=>j.jour);jour=js[js.indexOf(jour)+n]||jour;chargerJour()};
$('avant').onclick=pas(-1);$('apres').onclick=pas(1);
// Période : des raccourcis en un geste, ou deux dates.
let periode={nom:'30 derniers jours',q:'jours=30'};const qp=()=>periode.q;
const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
function raccourcis(){const d=new Date(),a=d.getFullYear(),m=d.getMonth(),mois=x=>x.toLocaleDateString('fr-FR',{month:'long'}),e=(nom,sous,du,au)=>({nom,sous,q:`du=${iso(du)}&au=${iso(au)}`}),h=new Date(a,m,d.getDate()-1);
 return [e('Hier',h.toLocaleDateString('fr-FR',{weekday:'long',day:'numeric'}),h,h),{nom:'7 derniers jours',sous:'une semaine',q:'jours=7'},{nom:'30 derniers jours',sous:'un mois glissant',q:'jours=30'},{nom:'90 derniers jours',sous:'un trimestre',q:'jours=90'},
  e('Ce mois-ci',mois(d),new Date(a,m,1),d),e('Mois dernier',mois(new Date(a,m-1,1)),new Date(a,m-1,1),new Date(a,m,0))]}
function choisirPeriode(p){periode=p;$('nomperiode').textContent=p.nom;$('dperiode').close();jour=null;$('coutmois').textContent='…';charger()}
$('choixperiode').onclick=()=>{const D=$('dperiode'),R=raccourcis(),auj=iso(new Date()),min=etat?.premier||'';
 D.innerHTML=`<h2>Période</h2><div class="choix">${R.map((r,i)=>`<button data-i="${i}" aria-pressed="${r.q===periode.q}"><b>${r.nom}</b><span>${r.sous}</span></button>`).join('')}</div><form class="dates"><label>Du<input type="date" name="du" required min="${min}" max="${auj}" value="${etat?.du||''}"></label><label>Au<input type="date" name="au" required min="${min}" max="${auj}" value="${etat?.au||auj}"></label><p class="n" role="alert">${min?'Mesures disponibles depuis le '+dl(min)+'.':''}</p><div class="actions"><button class="fort">Voir ces dates</button><button type="button" class="fermer">Annuler</button></div></form>`;
 tous('.choix button',D).forEach(b=>b.onclick=()=>choisirPeriode(R[b.dataset.i]));D.querySelector('.fermer').onclick=()=>D.close();
 D.querySelector('form').onsubmit=e=>{e.preventDefault();const u=e.target.du.value,v=e.target.au.value;if(u>v){D.querySelector('[role=alert]').textContent='La date de début doit précéder la date de fin.';return}
  const c=x=>new Date(x+'T12:00').toLocaleDateString('fr-FR',{day:'numeric',month:'short'});choisirPeriode({nom:u===v?c(u):`${c(u)} – ${c(v)}`,q:`du=${u}&au=${v}`})};
 D.showModal()};
// Clés d'accès de Claude : montrées une seule fois, jamais relues.
async function cles(nouvelle){const E=$('cles');if(histo?.demo){E.innerHTML='';return}const c=await api('api/cles'),T={lecture:['Consulter','Lire les bilans, l\'historique et l\'état du WifiTIC'],ecriture:['Consulter et modifier','En plus : relevés, montants, noms, sauvegarde']};
 E.innerHTML=(nouvelle?`<div class="neuve"><p><b>Ta nouvelle clé, affichée une seule fois.</b> Copie cette commande et lance-la dans ton terminal. Ne colle jamais la clé dans une conversation.</p><textarea readonly rows="4" aria-label="Commande à copier"></textarea><button class="fort" id="copier">Copier la commande</button></div>`:'')+
  Object.entries(T).map(([d,[a,b]])=>`<div class="cle"><span><b>${a}</b><span class="n">${b}. ${c[d]?'Clé active.':'Aucune clé.'}</span></span><button data-d="${d}">${c[d]?'Remplacer':'Créer la clé'}</button>${c[d]?`<button data-d="${d}" data-r="1">Révoquer</button>`:''}</div>`).join('');
 if(nouvelle){const t=E.querySelector('textarea');t.value=`claude mcp add --transport http conso ${new URL('mcp',location.href.split('#')[0].split('?')[0]).href} --header "Authorization: Bearer ${nouvelle}"`;$('copier').onclick=async()=>{try{await navigator.clipboard.writeText(t.value)}catch(e){t.select();document.execCommand('copy')}$('copier').textContent='Copié'}}
 tous('[data-d]',E).forEach(b=>b.onclick=async()=>{const r=!!b.dataset.r;if(b.textContent!=='Créer la clé'&&!confirm(r?'Révoquer cette clé ? Claude perdra cet accès.':"Remplacer cette clé ? L'ancienne cessera de marcher."))return;
  try{cles((await envoyer('api/cle',{droit:b.dataset.d,revoquer:r})).cle)}catch(e){alert(e.message)}})}

// ---------------- Historique
let histo=null,unite='kwh';
const dl=j=>new Date(j+'T12:00').toLocaleDateString('fr-FR',{day:'numeric',month:'short',year:'numeric'}),mm=j=>new Date(j+'T12:00').toLocaleDateString('fr-FR',{month:'short',year:'2-digit'});
const pc=(a,b)=>{const d=100*(a/b-1);return (d>=0?'+':'−')+nb(Math.abs(d),0)+' %'},env=x=>x?'≈ ':'';
async function chargerH(){try{histo=await api('api/historique');$('demo').hidden=!histo.demo;tous('.dansdemo').forEach(e=>e.hidden=!histo.demo);tous('#transfert button').forEach(b=>b.disabled=histo.demo);afficherH();meteo();if(ici==='R'&&!$('cles').querySelector('textarea'))cles()}catch(e){$('hbilan').innerHTML='<p class="bilan"></p>';$('hbilan').firstChild.textContent='Historique illisible : '+e.message}}
const barre=(nom,sous,part,val,droite,c)=>poste(nom,sous,part,val,droite,c);
function afficherH(){
 const h=histo,L=[],C=[],cours=h.annees.find(a=>a.en_cours),d=h.douze,vide=t=>`<p class="n">${t}</p>`;
 const cp=cours&&cours.compare;if(cp){L.push(`Du ${dl(cp.debut)} au ${dl(cp.fin)}, tu as consommé ${env(cp.approx)}${nb(cp.kwh,0)} kWh : ${pc(cp.kwh,cp.avant)} par rapport à la même période un an plus tôt.`)}
 const pleine=h.civiles.filter(a=>!a.en_cours).pop();if(pleine)L.push(`Année ${pleine.an} : ${env(pleine.approx)}${nb(pleine.kwh,0)} kWh${pleine.croissance==null?'':`, ${pc(1+pleine.croissance,1)} par rapport à ${pleine.an-1}`}.`);
 for(const x of h.hausses.slice(-1))if(x.part>.5)L.push(`La hausse de ${nb(x.kwh,0)} kWh entre ${mm(x.debut)} et ${mm(x.fin)} s'est faite à ${nb(100*Math.min(1,x.part),0)} % du ${dl(x.de)} au ${dl(x.a)}.`);
 const entiers=h.mois.filter(m=>m.jours>=25);if(entiers.length){const m=entiers.slice(-12).sort((a,b)=>b.kwh/b.jours-a.kwh/a.jours)[0];L.push(`Mois le plus chargé sur un an : du ${dl(m.debut)} au ${dl(m.fin)}, ${nb(m.kwh/m.jours)} kWh par jour.`)}
 const suspect=h.mois.filter(m=>m.cause&&!m.en_cours).slice(-1)[0];if(suspect)L.push(`Du ${dl(suspect.debut)} au ${dl(suspect.fin)} : ${nb(suspect.temp)} °C en moyenne, contre ${nb(suspect.temp_avant)} un an plus tôt, et ${pc(suspect.kwh,suspect.avant)} de consommation. ${suspect.cause==='autre'?"La météo n'explique pas cette hausse.":'La météo peut expliquer une partie de la hausse.'}`);
 $('hbilan').innerHTML=(L.length?L:['Ajoute au moins deux relevés du compteur, ou branche le WifiTIC.']).map(t=>`<p class="bilan">${esc(t)}</p>`).join('');
 if(d){C.push([nb(d.kwh,0)+' kWh','sur 12 mois, au '+dl(d.fin)]);if(d.cout)C.push([eur(d.cout),'au tarif actuel, abonnement compris'])}
 if(cp&&h.prix_moyen)C.push([(cp.kwh>=cp.avant?'+':'−')+eur(Math.abs(cp.kwh-cp.avant)*h.prix_moyen),"d'écart avec l'an passé depuis le "+dl(cp.debut)]);
 if(h.prix_moyen)C.push([nb(h.prix_moyen,3)+' €','par kWh en moyenne']);
 $('hchiffres').innerHTML=C.map(([a,b])=>`<div><b>${a}</b>${b}</div>`).join('');
 mois();
 const cols=h.annees.map(a=>h.mois.filter(m=>m.debut>=a.debut&&m.fin<=a.fin&&!m.en_cours)),cle=m=>+m.fin.slice(5,7),ordre=[];cols.flat().forEach(m=>{if(!ordre.includes(cle(m)))ordre.push(cle(m))});
 if(h.annees.length){const a0=+h.annees[0].debut.slice(5,7);ordre.sort((a,b)=>((a-a0-1+24)%12)-((b-a0-1+24)%12))}
 const court=W=>W<640?'short':'long';$('hmatrice').innerHTML='<tr><th>Mois'+h.annees.map(a=>`<th class=r>${a.debut.slice(2,4)}-${(+a.debut.slice(2,4)+1)%100}`).join('')+'</tr>'+ordre.map(k=>`<tr><td>${new Date(2026,k-1,15).toLocaleDateString('fr-FR',{month:court(innerWidth)})}`+cols.map(c=>{const m=c.find(m=>cle(m)===k);if(!m)return '<td class=r>–';const q=m.avant?m.kwh/m.avant:1;return `<td class="r ${q>=1.2?'plus':q<=.8?'moins':''}">${env(m.approx)}${nb(m.kwh,0)}${m.avant?` <span class="n">${pc(m.kwh,m.avant)}</span>`:''}`}).join('')+'</tr>').join('')+'<tr><th>Total'+h.annees.map(a=>`<th class=r>${nb(a.kwh,0)}`).join('')+'</tr>';
 annuel();structure();profil();
 const R=h.repartition;$('hrep').innerHTML=R?[['Base, toute l\'année',`${nb(R.par_jour)} kWh par jour, comme le mois le plus sobre`,R.base,'--s5'],['Supplément de novembre à mars','surtout le chauffage',R.hiver,'--s1'],['Supplément de mai à septembre','piscine, clim',R.ete,'--s2'],['Avril et octobre','entre deux saisons',R.autre,'--g']].map(([a,b,k,c])=>barre(a,b,k/R.total,nb(k,0)+' kWh',nb(100*k/R.total,0)+' %',c)).join(''):vide('Il faut 12 relevés mensuels qui se suivent.');
 $('hpics').innerHTML=h.pics.length?'<table class="fiches"><tr><th>Date<th class=r>Puissance<th>Ce qui tournait à ce moment</tr>'+h.pics.map(p=>`<tr><td>${new Date(p.ts*1000).toLocaleString('fr-FR',{...TZ,weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})}<td class=r>${va(p.va)}<td>${esc(p.appareils.map(a=>`${a.nom} (${va(a.va)})`).join(', ')||'–')}</tr>`).join('')+'</table><p class="n">Le plus fort de chaque jour, pour les six jours les plus élevés.</p>':vide('Les pics viendront avec les mesures du WifiTIC : un relevé mensuel ne les contient pas.');
 const ref=h.tarifs.find(t=>t.actuel);
 $('htarifs').innerHTML=h.tarifs.length?`<table class="fiches"><tr><th>Option<th>Prix du kWh<th class=r>Abonnement<th class=r>Coût annuel<th>Verdict</tr>`+h.tarifs.map(t=>{const p=t.prix,o=typeof p==='object';let v='Ton option actuelle';
  if(!t.actuel)v=t.an!=null&&ref&&ref.an!=null?(t.an<ref.an?`${eur(ref.an-t.an)} de moins par an`:`${eur(t.an-ref.an)} de plus par an`):t.seuil==null?'–':t.seuil>1?'Jamais intéressant à ces prix':t.seuil<=0?'Toujours intéressant à ces prix':`Intéressant au-delà de ${nb(100*t.seuil,0)} % en heures creuses`;
  return `<tr><td>${esc(t.nom)}${t.estime?'<br><span class="n">prix estimé, à confirmer</span>':''}<td><span>${o?`${nb(p.hp,4)} € pleines, ${nb(p.hc,4)} € creuses<br><span class="n">${esc(p.heures_creuses.join(', '))}${t.part_hc!=null?` : ${nb(100*t.part_hc,0)} % de ta conso`:''}</span>`:nb(p,4)+' €'}</span><td class=r>${t.abonnement==null?'–':eur(t.abonnement,2)+' /mois'}<td class=r>${t.an==null?'–':eur(t.an)}<td>${v}</tr>`}).join('')+'</table><p class="n">Coût annuel : consommation des 12 derniers mois, avec tes horaires mesurés et sans rien décaler.</p>':vide('Ajoute ton tarif pour voir les montants.');
 $('hfactures').innerHTML=h.factures.length?'<table class="fiches"><tr><th>Période<th class=r>Énergie HT<th class=r>Abonnement HT<th class=r>Taxes<th class=r>Total TTC<th class=r>kWh<th class=r>Prix moyen<th></tr>'+h.factures.map(f=>`<tr><td>${dl(f.debut)} – ${dl(f.fin)}${f.energie!=null&&f.abonnement!=null?`<td class=r>${eur(f.energie,2)}<td class=r>${eur(f.abonnement,2)}<td class=r>${eur(f.montant-f.energie-f.abonnement,2)}`:'<td class=r>–<td class=r>–<td class=r>–'}<td class=r>${eur(f.montant,2)}<td class=r>${f.kwh==null?'–':nb(f.kwh,0)}<td class=r>${f.kwh?nb(f.montant/f.kwh,3)+' €':'–'}<td>${f.energie!=null&&f.abonnement!=null&&f.kwh&&ref&&typeof ref.prix!=='object'?`<button data-caler="${f.debut}/${f.fin}">Utiliser comme tarif</button> `:''}<button data-sup="facture" data-cle="${f.debut}/${f.fin}" aria-label="Supprimer cette facture">✕</button></tr>`).join('')+'</table>':vide('Aucune facture saisie.');
 const Q=h.quotidien;$('nquotidien').innerHTML=Q.nb?`${nb(Q.nb,0)} jours importés, du ${dl(Q.du)} au ${dl(Q.au)}. <button class="lien" id="supq">Retirer</button>`:'';if(Q.nb)$('supq').onclick=async()=>{if(confirm('Retirer toutes les consommations quotidiennes importées ?')){await envoyer('api/saisir',{genre:'quotidien',supprimer:true,cle:''});chargerH()}};
 $('nreleves').textContent=h.releves.length?`${h.releves.length} relevés, le dernier du ${dl(h.releves[0].jour)}`:'Aucun relevé';
 $('hreleves').innerHTML='<tr><th>Date<th class=r>Index<th></tr>'+h.releves.map(x=>`<tr><td>${dl(x.jour)}<td class=r>${env(x.approx)}${nb(x.idx,0)} kWh<td><button data-sup="releve" data-cle="${x.jour}" aria-label="Supprimer ce relevé">✕</button></tr>`).join('');
 tous('table.fiches').forEach(fiches);
 document.querySelectorAll('[data-caler]').forEach(b=>b.onclick=async()=>{try{await envoyer('api/saisir',{genre:'tarifs',cle:b.dataset.caler});chargerH();if(etat)charger()}catch(e){alert(e.message)}});
 document.querySelectorAll('[data-sup]').forEach(b=>b.onclick=async()=>{if(!confirm('Supprimer cette ligne ?'))return;try{await envoyer('api/saisir',{genre:b.dataset.sup,supprimer:true,cle:b.dataset.cle});chargerH()}catch(e){alert(e.message)}})}

function annuel(){
 const P=histo.projection,A=[...(P?[{...P,projete:true}]:[]),...histo.civiles];if(!histo.civiles.length){$('hannees').innerHTML='<p class="n">Il faut un relevé fin décembre et un autre plus récent.</p>';return}
 const W=$('hannees').clientWidth;if(!W)return;const petit=W<600,H=petit?270:310,mx=Math.max(...A.map(a=>a.haut||a.kwh))||1,y=v=>H-42-(H-96)*v/mx,w=W/A.length,b=Math.min(130,w*.66);
 let s=`<line x1="0" x2="${W}" y1="${H-42}" y2="${H-42}" stroke="var(--l)"/>`;const ecrit=(c,Y,t,taille,cl='')=>`<text x="${c}" y="${Y}" text-anchor="middle" class="${cl}" style="font-size:${taille}px">${t}</text>`;
 A.forEach((a,i)=>{const c=w*i+w/2,g=a.croissance,ha=H-42-y(a.kwh);s+=`<g class="pa" data-i="${i}">`;
  if(a.projete)s+=`<rect x="${c-b/2}" y="${y(a.kwh)}" width="${b}" height="${ha}" rx="8" fill="var(--s1)" fill-opacity=".14" stroke="var(--s1)" stroke-width="2" stroke-dasharray="6 5"/><path d="M${c} ${y(a.haut)}V${y(a.bas)}M${c-8} ${y(a.haut)}h16M${c-8} ${y(a.bas)}h16" stroke="var(--t)" stroke-width="2" fill="none"/>`+ecrit(c,y(a.haut)-9,'≈ '+nb(Math.round(a.kwh/100)*100,0),petit?12:14)+ecrit(c,H-22,a.an,petit?14:16,'fortt')+ecrit(c,H-6,'estimation',petit?11:12);
  else s+=barreV(c-b/2,y(a.kwh),b,ha,a.en_cours?'--g':'--s1')+(g==null?'':ecrit(c,y(a.kwh)-27,pc(1+g,1),petit?15:20,'fortt'))+ecrit(c,y(a.kwh)-9,env(a.approx)+nb(a.kwh,0),petit?12:14)+ecrit(c,H-22,a.an,petit?14:16,'fortt')+(a.en_cours?ecrit(c,H-6,'en cours',petit?11:12):'');
  s+=`<rect x="${w*i}" y="0" width="${w}" height="${H}" fill="transparent"/></g>`});
 const cent=v=>nb(Math.round(v/100)*100,0),p=A[0],suiv=histo.civiles[0],avant=P?` ${P.an} est une estimation : les ${nb(P.connu,0)} kWh relevés du ${dl(P.debut)} au ${dl(P.fin)} sont étendus à l'année d'après la part de ces mêmes dates sur ${P.annees} années pleines. Trait vertical : de ${cent(P.bas)} à ${cent(P.haut)} kWh selon l'année prise comme modèle. `+(suiv&&!suiv.en_cours?(suiv.kwh>P.haut?`${suiv.an} est au-dessus de cette fourchette : la consommation a augmenté.`:suiv.kwh<P.bas?`${suiv.an} est en dessous de cette fourchette : la consommation a baissé.`:`${suiv.an} est dans cette fourchette : on ne peut pas dire si la consommation a augmenté ou baissé.`):''):histo.releves.length&&+histo.releves[histo.releves.length-1].jour.slice(0,4)<p.an?` ${p.an-1} n'est pas affichée : les relevés ne commencent que le ${dl(histo.releves[histo.releves.length-1].jour)}.`:'';
 $('hannees').innerHTML=graphe(W,H,'Consommation en kWh et croissance par année civile',s);$('noteannees').textContent=`En kWh. Croissance par rapport à l'année précédente${A.some(a=>a.en_cours)?" ; pour l'année en cours, par rapport aux mêmes dates":''}. Chaque année va du dernier relevé de décembre au suivant.${avant}`;
 $('hannees').querySelectorAll('.pa').forEach(g=>{const a=A[g.dataset.i];survol(g,a.projete?`${a.an}, estimation\nentre ${cent(a.bas)} et ${cent(a.haut)} kWh`:`${dl(a.debut)} – ${dl(a.fin)}\n${env(a.approx)}${nb(a.kwh,0)} kWh, ${nb(a.kwh/a.jours)} par jour`+(a.cout?`\n${eur(a.cout)} au tarif actuel`:''))})}

function structure(){
 const S=$('moisprix'),M=histo.mois.filter(m=>m.cout!=null).reverse(),garde=S.value;S.parentElement.hidden=!M.length;
 if(!M.length){$('hprix').innerHTML='<p class="n">Il faut des relevés et un tarif.</p>';return}
 S.innerHTML=M.map(m=>`<option value="${m.fin}">${dl(m.debut)} – ${dl(m.fin)}${m.reel?' (réel)':''}</option>`).join('');if(M.some(m=>m.fin===garde))S.value=garde;
 const m=M.find(x=>x.fin===S.value),D=m.detail,l=(n,s,v,c)=>barre(n,s,v/m.cout,eur(v,2),nb(100*v/m.cout,0)+' %',c);
 $('hprix').innerHTML=(D?l('Énergie hors taxes',`${nb(m.kwh,0)} kWh à ${nb(D.energie/m.kwh,4)} €`,D.energie,'--s1')+l('Abonnement hors taxes','le même chaque mois',D.abonnement,'--s5')+l('Taxes et contributions','sur le kWh, l\'abonnement, puis TVA',D.taxes,'--s2'):'<p class="n">Détail inconnu : saisis un montant avec son énergie et son abonnement hors taxes.</p>')+
 `<div class="poste nu total"><span class="nom">Total TTC</span><span class="val"><b>${eur(m.cout,2)}</b></span></div><p class="n">${m.reel?'Montant réel de TotalEnergies':'Calculé au tarif actuel'} : ${nb(m.cout/m.kwh,3)} € par kWh tout compris.</p>`}
$('moisprix').onchange=()=>structure();

function mois(){
 const W=$('hmois').clientWidth,M=histo.mois.slice(W<600?-13:W<900?-25:-37),pm=histo.prix_moyen;presse('unite',unite);if(!W)return;
 if(!M.length){$('hmois').innerHTML='<p class="n">Il faut au moins deux relevés mensuels.</p>';$('tmois').innerHTML='';return}
 const abo=m=>m.cout==null?0:m.cout-m.kwh*pm,val=(m,k)=>k==null?null:unite==='kwh'?k:unite==='jour'?k/m.jours:pm?k*pm+abo(m):null;
 const V=M.map(m=>[val(m,m.kwh)||0,val(m,m.avant)]),mx=Math.max(...V.flat().filter(x=>x!=null))||1,TT=M.some(m=>m.temp!=null)?84:0,H=(W<600?230:270)+TT,X=W<600?42:46,y=v=>H-28-(H-TT-46)*v/mx,w=(W-X)/M.length,b=Math.min(44,w*.7),pasm=Math.ceil(M.length*52/(W-X));
 let s=grille(mx,y,X,W,v=>nb(v,0));if(TT)s+=courbeTemp(M,X,w);
 M.forEach((m,i)=>{const x=X+w*i+(w-b)/2,[v,a]=V[i];s+=`<g class="pm" data-i="${i}">${barreV(x,y(v),b,H-28-y(v),m.en_cours?'--g':'--s1')}`+(a!=null?`<line x1="${x-2}" x2="${x+b+2}" y1="${y(a)}" y2="${y(a)}" stroke="var(--t)" stroke-width="2.500" stroke-linecap="round"/>`:'')+((M.length-1-i)%pasm?'':`<text x="${i===M.length-1?W:x+b/2}" y="${H-8}" text-anchor="${i===M.length-1?'end':'middle'}">${mm(m.fin)}</text>`)+`<rect x="${X+w*i}" y="0" width="${w}" height="${H}" fill="transparent"/></g>`});
 $('hmois').innerHTML=graphe(W,H,'Consommation par mois',s);
 $('hmois').querySelectorAll('.pm').forEach(g=>{const m=M[g.dataset.i];survol(g,`${dl(m.debut)} – ${dl(m.fin)}\n${env(m.approx)}${nb(m.kwh,0)} kWh, ${nb(m.kwh/m.jours)} par jour`+(m.cout?`\n${eur(m.cout)} ${m.reel?'(montant réel)':'au tarif actuel'}`:'')+(m.avant?`\nun an plus tôt : ${nb(m.avant,0)} kWh (${pc(m.kwh,m.avant)})`:'')+(m.temp!=null?`\n${nb(m.temp)} °C en moyenne`+(m.temp_avant!=null?`, ${nb(m.temp_avant)} un an plus tôt`:''):'')+(m.cause==='autre'?"\nla météo n'explique pas la hausse":m.cause==='meteo'?'\nla météo peut expliquer la hausse':'')+(m.en_cours?'\nen cours':''))});
 $('notemeteo').textContent=TT?'':histo.meteo?'':'Indique ta commune dans Réglages pour comparer chaque mois à la température.';
 $('tmois').innerHTML='<tr><th>Période<th class=r>kWh<th class=r>Par jour<th class=r>Montant<th class=r>Un an plus tôt<th class=r>Température</tr>'+[...histo.mois].reverse().map(m=>`<tr><td>${dl(m.debut)} – ${dl(m.fin)}<td class=r>${env(m.approx)}${nb(m.kwh,0)}<td class=r>${nb(m.kwh/m.jours)}<td class=r>${m.cout?eur(m.cout):'–'}<td class=r>${m.avant?`${nb(m.avant,0)} (${pc(m.kwh,m.avant)})`:'–'}<td class=r>${m.temp==null?'–':nb(m.temp)+' °C'}</tr>`).join('');fiches($('tmois'))}
// La température a son propre panneau, aligné sur les mois : pas de double axe, donc pas de fausse impression.
function courbeTemp(M,X,w){const T=M.map(m=>m.temp),V=T.filter(t=>t!=null),a=Math.min(...V),b=Math.max(...V),y=t=>66-34*(t-a)/((b-a)||1),x=i=>X+w*i+w/2;let d='',prec=false;
 T.forEach((t,i)=>{if(t==null){prec=false;return}d+=(prec?'L':'M')+x(i).toFixed(1)+' '+y(t).toFixed(1);prec=true});
 const iMax=T.indexOf(b),iMin=T.indexOf(a),der=T.findLastIndex(t=>t!=null),noms=[...new Set([iMax,iMin,der])].filter((i,k,L)=>L.slice(0,k).every(j=>Math.abs(i-j)*w>42));
 return `<text x="0" y="12">Température moyenne</text><path d="${d}" fill="none" stroke="var(--s4)" stroke-width="2.500" stroke-linejoin="round" stroke-linecap="round"/>`+T.map((t,i)=>t==null?'':`<circle cx="${x(i)}" cy="${y(t)}" r="${w<14?2:3.5}" fill="var(--s4)" stroke="var(--carte)" stroke-width="1.500"/>`).join('')+noms.map(i=>`<text class="fortt" x="${Math.min(x(i),X+w*M.length-16)}" y="${y(T[i])+(i===iMin?16:-8)}" text-anchor="middle">${nb(T[i],0)} °C</text>`).join('')}
function meteo(){const h=histo;$('etatmeteo').textContent=h.demo?'Températures fictives dans la démo.':h.meteo?`Lieu : ${h.meteo}.`:"Aucun lieu choisi : rien n'est envoyé.";$('fmeteo').hidden=h.demo;}
$('fmeteo').onsubmit=async e=>{e.preventDefault();const E=$('communes');E.innerHTML='<p class="n">Recherche…</p>';
 try{const L=await envoyer('api/lieux',{nom:e.target.nom.value});E.innerHTML=L.length?L.map((l,i)=>`<button data-i="${i}"><b>${esc(l.lieu.split(',')[0])}</b><span>${esc(l.lieu.split(',').slice(1).join(','))}</span></button>`).join(''):'<p class="n">Aucune commune trouvée.</p>';
  tous('button',E).forEach(b=>b.onclick=async()=>{tous('button',E).forEach(x=>x.disabled=true);$('etatmeteo').textContent='Récupération des températures…';let t='';try{const r=await envoyer('api/meteo',L[b.dataset.i]);t=` ${nb(r.jours,0)} jours récupérés.`}catch(x){t=' '+x.message}E.innerHTML='';await chargerH();$('etatmeteo').textContent+=t})}catch(x){E.innerHTML='';$('etatmeteo').textContent=x.message}};
function profil(){const h=histo,E=$('hprofil');if(!h.profil){E.innerHTML='<p class="n">Il faut au moins 7 jours de mesures du WifiTIC.</p>';return}
 const W=E.clientWidth;if(!W)return;const H=210,m=Math.max(...h.profil)||1,y=v=>H-26-(H-44)*v/m,w=(W-34)/24;
 E.innerHTML=graphe(W,H,'Consommation moyenne en kWh par heure',grille(m,y,34,W,v=>nb(v,1))+h.profil.map((v,i)=>`<g data-t="${i} h : ${nb(v,2)} kWh">${barreV(34+w*i+w*.14,y(v),w*.72,H-26-y(v),h.creuses.includes(i)?'--s3':'--s1')}${i%(W<600?6:3)?'':`<text x="${34+w*i+w/2}" y="${H-7}" text-anchor="middle">${i} h</text>`}<rect x="${34+w*i}" y="0" width="${w}" height="${H}" fill="transparent"/></g>`).join(''))+`${h.creuses.length?'<p class="n lg"><span><i style="background:var(--s3)"></i>Heures creuses</span><span><i style="background:var(--s1)"></i>Heures pleines</span></p>':''}<p class="n">En kWh, moyenne des 60 derniers jours mesurés au plus.</p>`;
 tous('g',E).forEach(g=>survol(g,g.dataset.t))}
$('unite').onclick=e=>{if(e.target.dataset.v&&histo){unite=e.target.dataset.v;mois()}};

function saisie(titre,champs,envoi){const D=$('saisie');
 D.innerHTML=`<h2>${titre}</h2><form style="display:block">${champs}<p class="n" role="alert"></p><div class="actions"><button class="fort">Enregistrer</button><button type="button" class="fermer">Annuler</button></div></form>`;
 D.querySelector('.fermer').onclick=()=>D.close();D.querySelector('form').onsubmit=async e=>{e.preventDefault();try{await envoyer('api/saisir',envoi(e.target));D.close();relire=true;chargerH();if(etat)charger()}catch(err){D.querySelector('[role=alert]').textContent='Non enregistré : '+err.message}};D.showModal()}
const ch=(n,t,plus='')=>`<label>${t}<input name="${n}" ${plus}></label>`;
document.querySelectorAll('[data-ajout]').forEach(b=>b.onclick=()=>b.dataset.ajout==='releve'?saisie('Ajouter un relevé',ch('jour','Date','type="date" required')+ch('index','Index du compteur, en kWh','inputmode="decimal" required'),f=>({genre:'releve',jour:f.jour.value,index:f.index.value})):
 saisie('Ajouter un montant ou une facture',ch('debut','Du','type="date" required')+ch('fin','Au','type="date" required')+ch('energie','Énergie consommée hors taxes, en € (facultatif)','inputmode="decimal"')+ch('abo','Abonnement hors taxes, en € (facultatif)','inputmode="decimal"')+ch('montant','Total TTC, en €','inputmode="decimal" required')+ch('kwh','Consommation en kWh (vide : calculée d\'après les relevés)','inputmode="decimal"'),f=>({genre:'facture',debut:f.debut.value,fin:f.fin.value,montant:f.montant.value,kwh:f.kwh.value,energie:f.energie.value,abonnement:f.abo.value})));
$('telbase').onclick=()=>{location.href='api/base'};
$('envbase').onclick=()=>$('fbase').click();
$('fbase').onchange=async e=>{const f=e.target.files[0],E=$('etatbase');e.target.value='';if(!f||!confirm(`Remplacer les données de ce serveur par « ${f.name} » ?\n\nLes données actuelles seront mises de côté sur le serveur, et les mesures plus récentes que le fichier seront conservées.`))return;
 $('envbase').disabled=true;E.textContent='Envoi et vérification…';
 try{const d=await api('api/base',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f}),n=d.nb;etat=null;relire=true;await chargerH();direct();
  E.textContent=`Base remplacée : ${nb(n.mesures,0)} mesures, ${n.releves} relevés, ${n.factures} montants, ${n.appareils} appareils nommés.`+(d.avant?` Les données précédentes sont gardées sur le serveur (${d.avant}).`:'')}catch(x){E.textContent='Non remplacée : '+x.message}
 $('envbase').disabled=false};
$('imprel').onclick=()=>$('frel').click();
// Import : chaque fichier est reconnu à son contenu ; sinon on demande quelles colonnes lire.
const poster=(f,q='')=>api('api/importer'+q,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f});
$('frel').onchange=async e=>{const F=[...e.target.files].sort((a,b)=>a.name<b.name?-1:1),E=$('etatimport'),L=[];e.target.value='';$('imprel').disabled=true;
 const dire=()=>E.innerHTML=L.map(([f,m,ko])=>`<li><span class="pt ${ko?'panne':'ok'}"></span> <b>${esc(f)}</b> : ${esc(m)}</li>`).join('');
 for(const [i,f] of F.entries()){E.innerHTML=`<li>Lecture de ${esc(f.name)}, ${i+1} sur ${F.length}…</li>`;try{let r=await poster(f);if(!r.ok)r=await colonnes(f,r);L.push([f.name,r?r.message:'ignoré',!r])}catch(x){L.push([f.name,x.message,1])}}
 dire();$('imprel').disabled=false;relire=true;chargerH()};
function colonnes(f,r){return new Promise(fin=>{const D=$('saisie'),o=r.colonnes.map((c,i)=>`<option value="${i}">${esc(c)}</option>`).join('');let res=null;
 D.innerHTML=`<h2>Quelles colonnes lire ?</h2><p class="n">Le format de « ${esc(f.name)} » n'est pas connu. Voici ses premières lignes.</p><div class="defile"><table><tr>${r.colonnes.map(c=>`<th>${esc(c)}</th>`).join('')}</tr>${r.exemple.map(l=>`<tr>${r.colonnes.map((_,i)=>`<td>${esc(l[i]??'')}</td>`).join('')}</tr>`).join('')}</table></div>
 <form style="display:block"><label>Date<select name="date">${o}</select></label><label>Valeur<select name="valeur">${o}</select></label><label>Cette valeur est<select name="nature"><option value="index">l'index du compteur, en kWh</option><option value="kwh">une consommation, en kWh</option><option value="wh">une consommation, en Wh</option><option value="w">une puissance, en W</option></select></label><p class="n" role="alert"></p><div class="actions"><button class="fort">Importer</button><button type="button" class="fermer">Ignorer ce fichier</button></div></form>`;
 const F=D.querySelector('form'),N=r.exemple[0]||[];F.date.selectedIndex=Math.max(0,N.findIndex(x=>/^(\d{4}-\d\d-\d\d|\d\d\/\d\d\/\d{4})/.test(x)));F.valeur.selectedIndex=Math.max(0,N.findLastIndex(x=>/^\d[\d\s]*([.,]\d+)?$/.test(x)));
 D.querySelector('.fermer').onclick=()=>D.close();D.addEventListener('close',()=>fin(res),{once:true});
 F.onsubmit=async e=>{e.preventDefault();try{res=await poster(f,'?'+new URLSearchParams({date:F.date.value,valeur:F.valeur.value,nature:F.nature.value}));D.close()}catch(x){D.querySelector('[role=alert]').textContent=x.message}};D.showModal()})}
$('modtarifs').onclick=()=>{if(!histo)return;const B=histo.tarifs.find(t=>typeof t.prix!=='object')||{},H=histo.tarifs.find(t=>typeof t.prix==='object')||{},p=H.prix||{},v=x=>x==null?'':`value="${esc(x)}"`,n='inputmode="decimal" ';
 saisie('Tarifs de ton offre, TTC',ch('base','Base : prix du kWh, en €',n+v(B.prix))+ch('abob','Base : abonnement par mois, en €',n+v(B.abonnement))+ch('eht','Base : prix du kWh hors taxes (facultatif)',n+v(B.energie_ht))+ch('aht','Base : abonnement hors taxes par mois (facultatif)',n+v(B.abonnement_ht))+ch('hp','Heures pleines : prix du kWh, en €',n+v(p.hp))+ch('hc','Heures creuses : prix du kWh, en €',n+v(p.hc))+ch('aboh','Heures creuses : abonnement par mois, en €',n+v(H.abonnement))+ch('plages','Plages creuses, par exemple 22:00-06:00, séparées par des virgules',v((p.heures_creuses||[]).join(', ')))+`<label><input type="checkbox" name="hcact"  ${H.actuel?'checked':''}> Je suis en heures pleines / heures creuses</label>`,
 f=>{const T=[],a=f.hcact.checked;if(f.base.value)T.push({nom:'Base',prix:f.base.value,abonnement:f.abob.value,energie_ht:f.eht.value,abonnement_ht:f.aht.value,actuel:!a,estime:!!B.estime&&f.base.value===String(B.prix)});if(f.hp.value||f.hc.value)T.push({nom:'Heures creuses',prix:{hp:f.hp.value,hc:f.hc.value,heures_creuses:f.plages.value.split(',').map(x=>x.trim()).filter(Boolean)},abonnement:f.aboh.value,actuel:a});return {genre:'tarifs',tarifs:T}})};

let relire=false;                                  // des relevés ont changé : l'accueil sans mesures est à refaire
const PAGES={A:'Accueil',D:'Appareils',H:'Historique',R:'Réglages'};let ici='A';
function redessiner(){if(etat&&ici==='A')barres();if(etat&&ici==='D'&&dernier)courbe(dernier);if(histo&&ici==='H'){mois();annuel();profil()}}
function page(v){if((!v||v==='A')&&vierge&&relire){location.hash='A';location.reload();return}ici=PAGES[v]?v:'A';for(const k in PAGES)$('page'+k).hidden=k!==ici;$('h1').textContent=PAGES[ici];$('choixperiode').hidden=vierge||!'AD'.includes(ici);bulle();
 tous('#nav button').forEach(b=>b.dataset.v===ici?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current'));if(location.hash.slice(1)!==ici)history.replaceState(null,'','#'+ici);scrollTo(0,0);
 if('HR'.includes(ici))chargerH();else if(!etat)charger();else redessiner()}
addEventListener('hashchange',()=>{const v=location.hash.slice(1);if(PAGES[v]&&v!==ici)page(v)});
$('nav').onclick=e=>{const b=e.target.closest('button');if(b)page(b.dataset.v)};
let largeur=innerWidth,attente;addEventListener('resize',()=>{if(innerWidth===largeur)return;largeur=innerWidth;clearTimeout(attente);attente=setTimeout(()=>{redessiner();if(histo&&ici==='H')afficherH()},120)});
$('theme').onclick=e=>{const v=e.target.dataset.v;if(v){try{localStorage.setItem('theme',v)}catch(x){}presse('theme',appliquerTheme())}};presse('theme',appliquerTheme());
dessiner();
{const v=location.hash.slice(1);if(v==='H'||v==='R'){page(v);direct()}else direct().finally(()=>page(v))}setInterval(direct,3000);
setInterval(()=>{if('AD'.includes(ici)&&!vierge&&!document.querySelector('dialog[open]'))charger()},300000);
if('serviceWorker' in navigator&&isSecureContext)navigator.serviceWorker.register('sw.js').catch(()=>{});
