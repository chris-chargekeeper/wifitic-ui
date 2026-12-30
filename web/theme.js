// Clair par défaut ; posé avant l'affichage pour éviter un flash.
const appliquerTheme=()=>{let v='clair';try{v=localStorage.getItem('theme')||v}catch(e){}
 const sombre=v==='sombre'||v==='auto'&&matchMedia('(prefers-color-scheme:dark)').matches;
 document.documentElement.dataset.theme=sombre?'sombre':'clair';document.querySelector('meta[name=theme-color]').content=sombre?'#0d1424':'#f3f6fc';return v};
appliquerTheme();matchMedia('(prefers-color-scheme:dark)').addEventListener('change',appliquerTheme);
