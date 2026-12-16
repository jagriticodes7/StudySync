/* StudySync extras: weekly chart, streak + target, café level, balance score,
   mood check-in, weekly postcard, CSV export, task filters, confetti. */
(function(){
  const $=id=>document.getElementById(id);
  const ls={get:(k,d)=>{try{const v=localStorage.getItem(k);return v===null?d:v}catch(e){return d}},
            set:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}};
  const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  let stats={week:[],streak:0,today:0,total:0}, rate=0;

  /* ---------- Café levels ---------- */
  const LEVELS=[["Tiny corner stall",0,"A single cup and a wooden stool"],
    ["Cozy counter",60,"Warm lights and a plant"],["Sakura window",180,"Cherry blossoms by the window"],
    ["Reading nook",360,"Shelves of books and a cat"],["Garden terrace",600,"Outdoor seats and wind chimes"],
    ["Starlight café",1000,"Lanterns, stars and regulars"]];
  function cafeLevel(min){let i=0;LEVELS.forEach((l,n)=>{if(min>=l[1])i=n});return i}

  /* ---------- Balance score ---------- */
  function balance(){
    const target=+ls.get("ss-target","60");
    const study=Math.min(1,stats.today/target)*50;
    const tasks=Math.min(1,rate/100)*30;
    const mood=ls.get("ss-mood-"+new Date().toDateString(),"")?20:0;
    return Math.round(study+tasks+mood);
  }

  /* ---------- Progress page panels ---------- */
  function ensurePanels(){
    const page=$("progress"); if(!page||$("sx-panels")) return;
    const wrap=document.createElement("div"); wrap.id="sx-panels";
    wrap.innerHTML=`
      <div class="sx-grid">
        <article class="panel"><h3>This week</h3><div id="sx-chart" class="sx-chart"></div></article>
        <article class="panel"><h3>Streak and daily target</h3>
          <div class="sx-big" id="sx-streak">0 days</div>
          <p class="muted" id="sx-today">0 of 60 min today</p>
          <div class="progress-track"><div id="sx-target-bar" class="progress-fill"></div></div>
          <label class="sx-label">Daily target (minutes)
            <input id="sx-target" type="number" min="10" max="600" step="5"></label>
        </article>
        <article class="panel"><h3>Today's balance</h3>
          <div class="sx-big" id="sx-balance">0</div>
          <p class="muted">Study time, finished tasks and a mood check-in all count. Rest days are allowed.</p>
        </article>
        <article class="panel"><h3>Your café</h3>
          <div class="sx-big" id="sx-cafe-name"></div>
          <p class="muted" id="sx-cafe-desc"></p>
          <div class="progress-track"><div id="sx-cafe-bar" class="progress-fill"></div></div>
          <small class="muted" id="sx-cafe-next"></small>
        </article>
      </div>
      <article class="panel"><h3>Study time by subject</h3><div id="sx-subjects"></div></article>
      <article class="panel"><h3>Weekly postcard for family</h3>
        <p class="muted">A short summary you can send to family. You decide what to include.</p>
        <textarea id="sx-postcard" rows="6" readonly></textarea>
        <div class="sx-row"><button class="secondary-button" id="sx-copy">Copy postcard</button>
        <button class="secondary-button" id="sx-csv">Export tasks (CSV)</button></div>
      </article>`;
    page.appendChild(wrap);
    $("sx-target").value=ls.get("ss-target","60");
    $("sx-target").addEventListener("change",e=>{ls.set("ss-target",Math.max(10,+e.target.value||60));paint()});
    $("sx-copy").addEventListener("click",()=>{const t=$("sx-postcard");t.select();
      (navigator.clipboard?navigator.clipboard.writeText(t.value):Promise.reject()).catch(()=>document.execCommand("copy"));
      $("sx-copy").textContent="Copied!";setTimeout(()=>$("sx-copy").textContent="Copy postcard",1500)});
    $("sx-csv").addEventListener("click",exportCSV);
  }

  function paint(){
    ensurePanels(); if(!$("sx-chart")) return;
    const target=+ls.get("ss-target","60"), max=Math.max(target,...stats.week.map(d=>d.minutes),1);
    $("sx-chart").innerHTML=stats.week.map(d=>{
      const day=new Date(d.date+"T00:00").toLocaleDateString(undefined,{weekday:"short"});
      return `<div class="sx-col" title="${d.minutes} min"><span>${d.minutes||""}</span>
        <i class="${d.minutes>=target?"hit":""}" style="height:${Math.round(d.minutes/max*100)}%"></i><b>${day}</b></div>`}).join("");
    $("sx-streak").textContent=stats.streak+(stats.streak===1?" day":" days");
    $("sx-today").textContent=`${stats.today} of ${target} min today`;
    $("sx-target-bar").style.width=Math.min(100,stats.today/target*100)+"%";
    $("sx-balance").textContent=balance()+" / 100";
    const L=cafeLevel(stats.total), nxt=LEVELS[L+1];
    $("sx-cafe-name").textContent=`Level ${L+1}: ${LEVELS[L][0]}`;
    $("sx-cafe-desc").textContent=LEVELS[L][2];
    $("sx-cafe-bar").style.width=nxt?Math.min(100,(stats.total-LEVELS[L][1])/(nxt[1]-LEVELS[L][1])*100)+"%":"100%";
    $("sx-cafe-next").textContent=nxt?`${nxt[1]-stats.total} more minutes to unlock "${nxt[0]}"`:"Your café is fully decorated!";
    const subs=(stats.subjects||[]).slice().sort((a,b)=>b.minutes-a.minutes), top=Math.max(1,...subs.map(x=>x.minutes));
    $("sx-subjects").innerHTML=subs.length?subs.map(x=>`<div class="sx-sub"><span>${esc(x.subject)}</span><div class="progress-track"><div class="progress-fill" style="width:${x.minutes/top*100}%"></div></div><b>${Math.floor(x.minutes/60)}h ${x.minutes%60}m</b></div>`).join("")
      :'<p class="muted">Add your subjects on the Timetable page to see where your time goes.</p>';
    const wk=stats.week.reduce((a,d)=>a+d.minutes,0), days=stats.week.filter(d=>d.minutes>0).length;
    $("sx-postcard").value=`Hi family!\nThis week I studied for ${Math.floor(wk/60)}h ${wk%60}m across ${days} day${days===1?"":"s"}.\nMy current streak is ${stats.streak} day${stats.streak===1?"":"s"} and my task completion is ${rate}%.\nI'm taking care of rest too. Talk soon!\n- sent from StudySync`;
    const bs=$("sx-dash-balance"); if(bs) bs.textContent=balance()+" / 100";
    const sk=$("sx-dash-streak"); if(sk) sk.textContent=stats.streak+(stats.streak===1?" day":" days");
  }

  async function refresh(){
    try{
      stats=await (await fetch("/api/stats")).json();
      const b=await (await fetch("/api/bootstrap")).json(); rate=b.progress.completion_rate;
    }catch(e){}
    paint();
  }

  function exportCSV(){
    fetch("/api/bootstrap").then(r=>r.json()).then(d=>{
      const rows=[["Title","Subject","Category","Priority","Due","Status"]]
        .concat(d.tasks.map(t=>[t.title,t.subject,t.category,t.priority,t.due_at||"",t.status]));
      const csv=rows.map(r=>r.map(v=>'"'+String(v).replace(/"/g,'""')+'"').join(",")).join("\n");
      const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));
      a.download="studysync-tasks.csv";document.body.appendChild(a);a.click();a.remove();
    });
  }

  /* ---------- Dashboard: mood + quick stats ---------- */
  function dashboardExtras(){
    const dash=$("dashboard"), grid=dash&&dash.querySelector(".stats-grid"); if(!grid||$("sx-mood")) return;
    const box=document.createElement("article"); box.className="panel"; box.id="sx-mood";
    box.innerHTML=`<div class="sx-row between"><div><h3>How are you feeling today?</h3>
      <p class="muted" id="sx-mood-msg"></p></div>
      <div class="sx-moods"><button data-m="low" title="Tired">😴</button><button data-m="ok" title="Okay">🙂</button><button data-m="great" title="Great">😄</button></div></div>
      <div class="sx-row"><span class="tag low">Streak: <span id="sx-dash-streak">0 days</span></span>
      <span class="tag medium">Balance: <span id="sx-dash-balance">0 / 100</span></span></div>`;
    grid.insertAdjacentElement("afterend",box);
    const MSG={low:"Take it light today. One small task and a short focus session is a win.",
      ok:"A steady day. Pick your top two tasks and begin.",great:"Great energy! A good day for your hardest subject."};
    const key="ss-mood-"+new Date().toDateString();
    const show=m=>{$("sx-mood-msg").textContent=m?MSG[m]:"Tap one. Your plan can match your energy.";
      box.querySelectorAll("button").forEach(b=>b.classList.toggle("on",b.dataset.m===m))};
    show(ls.get(key,""));
    box.querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{ls.set(key,b.dataset.m);show(b.dataset.m);paint()}));
  }

  /* ---------- Task search / filter / sort ---------- */
  function taskTools(){
    const list=$("all-tasks"); if(!list||$("sx-tools")) return;
    const bar=document.createElement("div"); bar.id="sx-tools"; bar.className="sx-tools";
    bar.innerHTML=`<input id="sx-q" placeholder="Search tasks..." aria-label="Search tasks">
      <select id="sx-pri" aria-label="Filter by priority"><option value="">All priorities</option><option>high</option><option>medium</option><option>low</option></select>
      <select id="sx-sort" aria-label="Sort"><option value="">Newest first</option><option value="pri">Priority</option><option value="az">A to Z</option></select>`;
    list.parentNode.insertBefore(bar,list);
    const rank={high:0,medium:1,low:2}, pri=n=>{const t=n.querySelector(".tag");return t?(rank[t.textContent.trim().toLowerCase()]??3):3};
    let original=[], busy=false;
    function apply(){
      if(busy) return; busy=true;
      const items=[...list.querySelectorAll(":scope > .list-item")];
      const q=$("sx-q").value.toLowerCase(), p=$("sx-pri").value, s=$("sx-sort").value;
      items.forEach(n=>{const t=n.querySelector(".tag");
        n.hidden=!((!q||n.textContent.toLowerCase().includes(q))&&(!p||(t&&t.textContent.trim().toLowerCase()===p)))});
      if(s){items.sort((a,b)=>s==="pri"?pri(a)-pri(b):a.querySelector("strong").textContent.localeCompare(b.querySelector("strong").textContent)).forEach(n=>list.appendChild(n))}
      busy=false;
    }
    ["input","change"].forEach(ev=>bar.addEventListener(ev,apply));
    new MutationObserver(()=>{if(!busy)apply()}).observe(list,{childList:true});
  }

  /* ---------- Confetti on completion ---------- */
  function confetti(){
    const c=document.createElement("canvas");c.className="sx-confetti";document.body.appendChild(c);
    c.width=innerWidth;c.height=innerHeight;const x=c.getContext("2d"),cols=["#4f7d5f","#ffb7c5","#f6c667","#9bc2a4","#fff"];
    const ps=Array.from({length:70},()=>({x:innerWidth/2,y:innerHeight*.6,vx:(Math.random()-.5)*12,vy:-Math.random()*13-4,r:Math.random()*5+3,c:cols[Math.random()*cols.length|0]}));
    let f=0;(function tick(){x.clearRect(0,0,c.width,c.height);ps.forEach(p=>{p.vy+=.35;p.x+=p.vx;p.y+=p.vy;x.fillStyle=p.c;x.fillRect(p.x,p.y,p.r,p.r*1.6)});
      if(++f<90)requestAnimationFrame(tick);else c.remove()})();
  }
  window.ssConfetti=()=>{if(!matchMedia("(prefers-reduced-motion: reduce)").matches)confetti()};
  document.addEventListener("click",e=>{
    const b=e.target.closest("button"), a=b&&b.getAttribute("onclick")||"";
    if(/completeTask|completeReminder|updateGoal/.test(a)&&!matchMedia("(prefers-reduced-motion: reduce)").matches){confetti();setTimeout(refresh,700)}
  });

  /* ---------- boot ---------- */
  function boot(){dashboardExtras();taskTools();ensurePanels();refresh();
    const sp=$("study-total"); if(sp) new MutationObserver(refresh).observe(sp,{childList:true,characterData:true,subtree:true});
    document.querySelectorAll("[data-go],.nav-item").forEach(n=>n.addEventListener("click",()=>setTimeout(refresh,300)));}
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",boot); else boot();
})();
