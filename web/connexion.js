document.getElementById('porte').onsubmit=async e=>{e.preventDefault();const F=e.target,b=F.querySelector('button'),m=document.getElementById('refus');b.disabled=true;m.textContent='';
 try{const r=await fetch('api/connexion',{method:'POST',headers:{'Content-Type':'application/json','X-Langue':LANGUE},body:JSON.stringify({mot:F.mot.value})});
  if(r.ok)return location.replace('./');m.textContent=await r.text();F.mot.select()}catch(x){m.textContent=_t`Le serveur ne répond pas. Réessaie dans un instant.`}
 b.disabled=false};
