// Capteurs facultatifs : la liste dans Réglages, et le guide qui en ajoute un. Les modèles sont décrits dans connecteurs.py.
let capteurs=null;
const TYPESC={shelly:['Shelly',_t`Prise, pince ou compteur Shelly récent (Plus, Pro, Gen3, Gen4)`],shelly1:[_t`Shelly première génération`,_t`Plug S d'origine, 1PM, 2.5, EM ou 3EM`],tasmota:['Tasmota',_t`Prise ou module livré avec Tasmota`],
 zigbee2mqtt:[_t`Prise Zigbee`,_t`Ikea, Aqara, Sonoff… reliée à Zigbee2MQTT`],homeassistant:['Home Assistant',_t`Toute prise qu'il sait déjà lire, quelle que soit sa marque`],json:[_t`Autre appareil`,_t`Il envoie ses mesures en JSON, par MQTT`]};
const wattsK=w=>nb(w,0)+' W';
const phaseC=c=>!c.phases?'':c.phases.length>1?_t`triphasé`:capteurs.nb>1?nomT('Phase '+c.phases[0]):'';
async function chargerK(){capteurs=await api('api/capteurs');peindreK()}
function peindreK(){const L=capteurs.liste,B=$('ajoutk');B.disabled=capteurs.demo;B.onclick=choisirK;
 $('listek').innerHTML=L.map((c,i)=>`<div class="usage"><span><b>${esc(c.nom)}</b><span class="n">${[(TYPESC[c.type]||[c.type])[0],phaseC(c)].filter(Boolean).map(esc).join(' · ')}<br><span class="pt ${c.ok?'ok':'panne'}"></span> ${c.ok?_t`${wattsK(c.w)} en ce moment`:c.vu?_t`muet depuis le ${jourU(c.vu)}, ${hm(c.vu)}`:_t`aucune mesure reçue`}</span></span>${c.simple&&!capteurs.demo?`<button type="button" class="discret" data-k="${i}">${c.vu?_t`Retirer`:_t`Terminer ou retirer`}</button>`:''}</div>`).join('');
 tous('[data-k]',$('listek')).forEach(b=>b.onclick=()=>{const c=L[b.dataset.k];c.vu||!capteurs.serveur?retirerK(c):brancherK(c)})}
const fenetreK=(titre,corps,boutons)=>{const D=$('capteur');D.innerHTML=`<h2 tabindex="-1">${titre}</h2>${corps}<p class="n" role="alert"></p><div class="actions">${boutons}</div>`;D.scrollTop=0;if(!D.open)D.showModal();D.querySelector('h2').focus({preventScroll:true});
 tous('.fermer,.finir',D).forEach(b=>b.onclick=()=>D.close());tous('[data-copie]',D).forEach(b=>b.onclick=async()=>{try{await navigator.clipboard.writeText(b.dataset.copie);b.textContent=_t`Copié`}catch(e){getSelection().selectAllChildren(b.previousElementSibling)}});return D};
const direK=t=>{$('capteur').querySelector('[role=alert]').textContent=t};
const occupeK=o=>tous('button',$('capteur')).forEach(b=>b.disabled=o);
// 1. Quel modèle ?
function choisirK(){const T=Object.entries(TYPESC).filter(([k])=>capteurs.serveur||!['json','zigbee2mqtt','homeassistant'].includes(k));
 const D=fenetreK(_t`Quel capteur ajoutes-tu ?`,`<div class="choix voyants">${T.map(([k,[a,b]])=>`<button type="button" data-t="${k}"><span class="tx"><b>${a}</b><span>${b}</span></span></button>`).join('')}</div><details class="n"><summary>${_t`Je n'en ai pas encore`}</summary><p>${_t`Le Linky reconnaît déjà seul la plupart des gros appareils. Un capteur sert surtout à lever un doute, ou à suivre une machine dont la puissance varie, comme une pompe à chaleur.`}</p><p>${_t`Une prise se branche sans outil : vérifie qu'elle supporte la puissance écrite sur l'appareil. <b>Dans le tableau électrique, la pose revient à un électricien.</b>`}</p></details>`,`<button type="button" class="fermer">${_t`Annuler`}</button>`);
 tous('[data-t]',D).forEach(b=>b.onclick=()=>b.dataset.t==='shelly1'&&capteurs.serveur?detourK():decrireK(b.dataset.t))}
// Un ancien Shelly ne sait pas chiffrer : jamais relié directement à un serveur.
function detourK(){fenetreK(_t`Il passe par Home Assistant`,`<p>${_t`Ces modèles ne savent pas chiffrer ce qu'ils envoient : les relier directement à un serveur ne serait pas sûr.`}</p><p>${_t`<b>Home Assistant</b>, un logiciel domotique gratuit installé chez toi, sait les lire et transmet leurs mesures sous protection.`} <a href="https://www.home-assistant.io" target="_blank" rel="noopener">home-assistant.io</a></p>`,`<button type="button" class="fort" id="suitek">${_t`J'ai Home Assistant`}</button><button type="button" id="retourk">${_t`Retour`}</button>`);
 $('suitek').onclick=()=>decrireK('homeassistant');$('retourk').onclick=choisirK}
// 2. Que mesure-t-il ?
function decrireK(type){const S=capteurs.serveur,tri=capteurs.nb>1,voisins=[...new Map(capteurs.liste.filter(c=>S&&c.sujet&&c.type===type&&type==='shelly').map(c=>[c.sujet,c])).values()];
 const D=fenetreK(_t`Que mesure-t-il ?`,`<form id="fk" style="display:block"><label>${_t`Nom`}<input name="nom" maxlength="40" required autocomplete="off" placeholder="${_t`Prise lave-linge`}"></label>
  ${tri?`<label>${_t`Phase`}<select name="phase" required><option value="">${_t`Choisis…`}</option>${[1,2,3].map(p=>`<option value="${p}">${nomT('Phase '+p)}</option>`).join('')}${type==='zigbee2mqtt'||type==='homeassistant'?'':`<option value="toutes">${_t`Les trois (capteur triphasé)`}</option>`}</select></label><details class="n"><summary>${_t`Comment trouver la phase ?`}</summary><p>${_t`Si l'application reconnaît déjà l'appareil, sa phase est écrite sur sa carte, dans Appareils. Sinon, lance « Identifier un appareil » avec cet appareil : la réponse donne sa phase. Une erreur fausserait le reste de la maison.`}</p></details>`:'<input type="hidden" name="phase" value="1">'}
  ${S?'':`<label>${_t`Adresse du capteur`}<input name="hote" inputmode="decimal" autocomplete="off" placeholder="192.168.1.25" required></label><p class="n">${_t`Elle est dans la page de ta box, à la liste des appareils connectés. Réserve-la pour qu'elle ne change pas.`}</p>`}
  ${type==='json'?`<label>${_t`Où lire la puissance, en watts`}<input name="w" required autocomplete="off" autocapitalize="off" placeholder="power"></label><label>${_t`Où lire l'énergie totale, en kWh (facultatif)`}<input name="kwh" autocomplete="off" autocapitalize="off" placeholder="energy"></label><p class="n">${_t`Écris le nom du champ dans le message de l'appareil. Un point entre dans un objet : <b>mesure.puissance</b>.`}</p>`:''}
  ${type==='zigbee2mqtt'?`<label>${_t`Son nom dans Zigbee2MQTT`}<input name="origine" required maxlength="80" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="prise_four"></label><p class="n">${_t`Sans espace : s'il en contient, renomme d'abord la prise dans Zigbee2MQTT.`}</p>`:''}
  ${type==='homeassistant'?`<label>${_t`Entité de puissance`}<input name="origine" required maxlength="87" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="sensor.prise_four_power"></label><label>${_t`Entité d'énergie totale (facultatif)`}<input name="energie" maxlength="87" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="sensor.prise_four_energy"></label><p class="n">${_t`Dans Home Assistant, ouvre <b>Paramètres &gt; Appareils et services &gt; Entités</b>, puis cherche ta prise : la puissance est en W, l'énergie en kWh.`}</p>`:''}
  ${type==='shelly'||type==='shelly1'?`<details class="n"><summary>${_t`Il mesure plusieurs circuits`}</summary>${voisins.length?`<label>${_t`Même boîtier que`}<select name="avec"><option value="">${_t`Nouveau boîtier`}</option>${voisins.map(c=>`<option value="${esc(c.sujet)}">${esc(c.nom)}</option>`).join('')}</select></label>`:''}<label>${_t`Numéro du circuit sur le boîtier`}<input name="voie" type="number" min="1" max="8" value="1"></label></details>`:''}</form>
  ${capteurs.liste.length?`<p class="garde">${_t`Ne mesure pas deux fois la même chose : une prise alimentée par un tableau déjà mesuré serait comptée en double.`}</p>`:''}`,
  `<button class="fort" form="fk">${S?_t`Continuer`:_t`Tester et ajouter`}</button><button type="button" id="retourk">${_t`Retour`}</button>`);
 $('retourk').onclick=choisirK;const F=$('fk');F.nom.focus();
 F.onsubmit=async e=>{e.preventDefault();const x=Object.fromEntries(new FormData(F)),d={type,nom:x.nom,phase:x.phase,hote:x.hote,avec:x.avec,voie:+x.voie>1?+x.voie:null,origine:x.origine,energie:x.energie,sur_place:location.protocol!=='https:'};if(type==='json')d.champs={w:x.w,kwh:x.kwh};
  occupeK(true);direK(S?'':_t`Test en cours…`);try{const r=await envoyer('api/capteur',d);await chargerK();const c=capteurs.liste.find(c=>c.nom===r.nom);S?brancherK(c):finiK(c,r.w)}catch(x){occupeK(false);direK(x.message)}}}
// Ce que l'on colle chez soi : le pont d'un relais Mosquitto, qui porte tous les capteurs, et l'automatisation de Home Assistant.
const blocK=x=>`<div class="copiable blocage"><code>${esc(x)}</code><button type="button" data-copie="${esc(x)}">${_t`Copier`}</button></div>`;
const pontK=serveur=>['connection ma-conso',`address ${serveur}`,'remote_username shelly',`remote_password ${_t`MOT_DE_PASSE`}`,'bridge_cafile /etc/ssl/certs/ca-certificates.crt','notifications false',
 ...(capteurs.liste.some(c=>c.type==='homeassistant')?['topic tableaux/# out 0']:[]),
 ...capteurs.liste.filter(c=>c.type==='zigbee2mqtt'&&c.origine&&c.sujet?.startsWith('tableaux/')).flatMap(c=>['','/availability'].map(s=>`topic "" out 0 zigbee2mqtt/${c.origine}${s} ${c.sujet}${s}`))].join('\n');
const autoK=c=>{const v=e=>`{{ states('${e}') }} {{ state_attr('${e}', 'unit_of_measurement') }}`;
 return `alias: ${JSON.stringify('Ma conso : '+c.nom)}
mode: queued
triggers:
  - trigger: state
    entity_id: ${c.origine}
  - trigger: time_pattern
    seconds: "/30"
conditions:
  - condition: template
    value_template: "{{ is_number(states('${c.origine}')) }}"
actions:
  - action: mqtt.publish
    data:
      topic: ${c.sujet}
      payload: >-
        ${v(c.origine)}${c.energie?`;\n        ${v(c.energie)}`:''}`};
const poserPont=serveur=>liste(_t`Dans Home Assistant, ouvre les réglages de <b>Mosquitto broker</b>, et active <b>customize</b>. Ailleurs, ouvre le dossier <b>/etc/mosquitto/conf.d</b>.`,_t`Dans le dossier partagé <b>share/mosquitto</b>, ou dans celui que tu viens d'ouvrir, crée le fichier <b>ma-conso.conf</b>. S'il existe déjà, remplace son contenu en gardant ton mot de passe.`+blocK(pontK(serveur)),_t`Remplace <b>MOT_DE_PASSE</b> par celui des capteurs, puis redémarre Mosquitto.`);
// 3. Sur un serveur : les valeurs à recopier, puis on attend la première mesure.
function brancherK(c){const h=location.hostname,pub=location.protocol==='https:',port=pub?'8883':'1883',serveur=h+':'+port,mdp=pub?_t`voir plus bas`:_t`celui de ton relais MQTT`;
 const V={shelly:[['Enable MQTT',_t`oui`],...(pub?[['Connection type',_t`celui avec TLS et vérification du certificat`]]:[]),['MQTT prefix',copiable(c.sujet)],['Server',copiable(serveur)],['Username',copiable('shelly')],['Password',mdp],['Generic status update over MQTT',_t`oui`]],
  tasmota:[['Host',copiable(h)],['Port',copiable(port)],...(pub?[['MQTT TLS',_t`oui`]]:[]),['User',copiable('shelly')],['Password',mdp],['Topic',copiable(c.sujet.split('/').pop())],['Full Topic',copiable('tableaux/%topic%/%prefix%/')]],
  homeassistant:[[_t`Serveur`,copiable(h)],['Port',copiable(port)],[_t`Identifiant`,copiable('shelly')],[_t`Mot de passe`,mdp]]}[c.type]||
  [[_t`Serveur`,copiable(`mqtt${pub?'s':''}://${serveur}`)],[_t`Identifiant`,copiable('shelly')],[_t`Mot de passe`,mdp],[_t`Sujet`,copiable(c.sujet)]];
 const table=`<table class="valeurs" aria-label="${_t`Valeurs à recopier dans le capteur`}">${V.map(([a,b])=>`<tr><td>${a}<td>${b}</tr>`).join('')}</table>`;
 const ou={shelly:_t`Au même Wi-Fi que le capteur, ouvre sa page (son adresse est dans la liste des appareils de ta box), puis <b>Settings &gt; MQTT</b>. Recopie ces valeurs, enregistre et laisse-le redémarrer.`,tasmota:_t`Au même Wi-Fi que le capteur, ouvre sa page (son adresse est dans la liste des appareils de ta box), puis <b>Configuration &gt; MQTT</b>. Recopie ces valeurs et enregistre.`}[c.type]||_t`Recopie ces valeurs dans les réglages MQTT de l'appareil.`;
 const veille=`<p>${_t`Dans les réglages de Zigbee2MQTT, active aussi la <b>disponibilité</b> (availability) : sans elle, une prise qui ne change pas de puissance passe pour muette.`}</p>`;
 const corps=c.type==='zigbee2mqtt'?(pub?`<p>${_t`Zigbee2MQTT garde son relais Mosquitto : tu lui ajoutes seulement un passage protégé vers ton serveur.`}</p>${poserPont(serveur)}`:`<p>${_t`Zigbee2MQTT doit utiliser le même relais MQTT que Ma conso. Il n'y a alors rien à recopier.`}</p>`)+veille:
  c.type==='homeassistant'?`<h3>${_t`1. Relier Home Assistant, une seule fois`}</h3>${pub?`<details><summary>${_t`Il n'utilise pas encore MQTT`}</summary><p>${_t`Ouvre <b>Paramètres &gt; Appareils et services &gt; Ajouter une intégration</b>, choisis <b>MQTT</b>, puis recopie ces valeurs. Dans les autres réglages, mets la validation du certificat sur <b>Auto</b>.`}</p>${table}</details><details><summary>${_t`Il utilise déjà MQTT, avec Mosquitto`}</summary>${poserPont(serveur)}</details>`:`<p>${_t`Home Assistant doit utiliser le même relais MQTT que Ma conso.`}</p>`}<h3>${_t`2. Envoyer les mesures de cette prise`}</h3><p>${_t`Ouvre <b>Paramètres &gt; Automatisations</b> et crée une automatisation vide. Dans le menu ⋮, choisis <b>Modifier en YAML</b>, remplace tout par ce texte, puis enregistre.`}</p>${blocK(autoK(c))}`:
  `<p>${ou}</p>${table}`;
 const D=fenetreK(_t`Relie « ${esc(c.nom)} »`,`${corps}
  ${c.type==='tasmota'?`<p>${_t`Dans <b>Console</b>, tape ensuite cette commande, pour un envoi chaque minute :`} ${copiable('TelePeriod 60')}</p>${pub?`<p class="garde">${_t`Si sa page ne propose pas <b>MQTT TLS</b>, cette prise ne sait pas chiffrer ses envois : ne la relie pas à un serveur sur Internet.`}</p>`:''}`:''}
  ${pub?`<details class="secret"><summary>${_t`Obtenir le mot de passe des capteurs`}</summary><p>${_t`Tous les capteurs partagent le même. <b>Tu l'as déjà pour un autre capteur ? Reprends-le</b> : cette commande en crée un nouveau et déconnecte les autres.`}</p>${liste(_t`Sur ton ordinateur, ouvre <b>Terminal</b> (<b>PowerShell</b> sur Windows).`,_t`Colle cette commande. Chez OVHcloud, remplace <b>root</b> par <b>ubuntu</b>.`+copiable(`ssh root@${h} ma-conso shelly`),_t`Copie le mot de passe affiché là où ce guide le demande, puis range-le dans ton gestionnaire de mots de passe. Ne l'envoie à personne.`)}</details>`:''}
  <p class="reussi" id="attentek" role="status"><span class="led vert cli" aria-hidden="true"></span> <span>${_t`J'attends sa première mesure…`}</span></p>`,`<button type="button" class="fort finir">${_t`Finir plus tard`}</button><button type="button" class="discret" id="otek">${_t`Retirer`}</button>`);
 $('otek').onclick=()=>retirerK(c);const ici_=$('attentek');
 const guetter=async()=>{if(!D.open||!ici_.isConnected)return;try{await chargerK();const n=capteurs.liste.find(x=>x.nom===c.nom);if(ici_.isConnected&&n?.ok)return finiK(n,n.w)}catch(e){}setTimeout(guetter,3000)};setTimeout(guetter,3000)}
function finiK(c,w){fenetreK(_t`« ${esc(c.nom)} » est relié`,`<p class="reussi"><span class="led vert" aria-hidden="true"></span> <span>${_t`Il mesure <b>${wattsK(w)}</b> en ce moment.`}</span></p><p>${_t`Allume l'appareil : la puissance doit monter dans Réglages. Tu pourras ensuite le ranger dans ta maison, à la page Maison.`}</p><p class="garde">${_t`Laisse-le branché : tant qu'il figure ici, une coupure de ce capteur gêne la reconnaissance des autres appareils.`}</p>`,`<button type="button" class="fort finir">${_t`Terminer`}</button>`)}
// Retirer : garder ses mesures a un prix, autant le dire.
function retirerK(c){fenetreK(_t`Retirer « ${esc(c.nom)} » ?`,c.vu?`<p>${_t`<b>Effacer ses mesures</b> est le plus simple : sa consommation revient dans le reste de la maison, et le Linky reconnaît de nouveau tout seul. C'est définitif.`}</p><p>${_t`<b>Les garder</b> conserve l'historique de ce capteur, mais les autres appareils ne seront plus reconnus depuis son arrêt, tant que la période affichée contient ses mesures.`}</p>`:`<p>${_t`Il n'a encore envoyé aucune mesure : rien ne sera perdu.`}</p>`,
  `${c.vu?`<button type="button" class="fort" data-e="1">${_t`Retirer et effacer`}</button><button type="button" data-e="">${_t`Retirer et garder`}</button>`:`<button type="button" class="fort" data-e="1">${_t`Retirer`}</button>`}<button type="button" class="fermer">${_t`Annuler`}</button>`);
 tous('[data-e]',$('capteur')).forEach(b=>b.onclick=async()=>{occupeK(true);try{await envoyer('api/capteur',{retirer:c.nom,effacer:!!b.dataset.e});$('capteur').close();etat=null;await chargerK()}catch(e){occupeK(false);direK(e.message)}})}
