/* Study music player: floating pill, remembers volume + position across pages */
(function(){
  const SRC="/assets/study-music.mp3";
  const get=(k,d)=>{try{const v=localStorage.getItem(k);return v===null?d:v}catch(e){return d}};
  const set=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};
  const audio=new Audio(SRC); audio.loop=true; audio.preload="auto";
  audio.volume=parseFloat(get("ss-vol","0.4"));
  const t=parseFloat(get("ss-time","0")); if(t>0) audio.addEventListener("loadedmetadata",()=>{audio.currentTime=t},{once:true});
  const box=document.createElement("div"); box.className="music-pill";
  box.innerHTML='<button type="button" class="music-btn" aria-label="Play study music" title="Play / pause music">♪</button>'+
    '<div class="music-info"><strong>Study music</strong><small>Ocean View · lo-fi calm</small></div>'+
    '<input type="range" min="0" max="1" step="0.05" aria-label="Music volume">';
  document.body.appendChild(box);
  const btn=box.querySelector(".music-btn"), vol=box.querySelector("input");
  vol.value=audio.volume;
  const ui=p=>{box.classList.toggle("playing",p);btn.textContent=p?"❚❚":"♪";btn.setAttribute("aria-label",p?"Pause study music":"Play study music")};
  const play=()=>audio.play().then(()=>{set("ss-on","1");ui(true)}).catch(()=>ui(false));
  btn.addEventListener("click",()=>{ if(audio.paused) play(); else {audio.pause();set("ss-on","0");ui(false)} });
  vol.addEventListener("input",()=>{audio.volume=+vol.value;set("ss-vol",vol.value)});
  setInterval(()=>{ if(!audio.paused) set("ss-time",audio.currentTime) },1000);
  window.addEventListener("pagehide",()=>set("ss-time",audio.currentTime));
  if(get("ss-on","0")==="1") play();   // resumes if the browser allows it
})();
