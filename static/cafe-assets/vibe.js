(function(){
  const hooks=document.createElement("div");hooks.className="hooks";
  const home=document.querySelector("#welcome .welcome-content");home.prepend(hooks);
  const scene=document.querySelector(".cafe-scene");
  [42,49,56].forEach((x,n)=>{const s=document.createElement("span");s.className="steam";s.style.cssText=`left:${x}%;animation-delay:${n}s`;scene.append(s)});
  const day=d=>new Date(d).toDateString();
  fetch("/api/history").then(r=>r.json()).then(list=>{
    const days=new Set(list.map(s=>day(s.completed_at))),d=new Date();
    if(!days.has(day(d)))d.setDate(d.getDate()-1);
    let streak=0;while(days.has(day(d))){streak++;d.setDate(d.getDate()-1)}
    const today=list.filter(s=>day(s.completed_at)===day(new Date())).length;
    [`🔥 ${streak}-day streak`,today?`✅ ${today} cup${today>1?"s":""} today`:"☕ First cup of today is waiting"].forEach(t=>{const b=document.createElement("b");b.textContent=t;hooks.append(b)});
  }).catch(()=>{});
})();
(function(){
  const DEF="eFo1PIjpD4g";
  const parse=v=>(v.match(/(?:v=|youtu\.be\/|embed\/|shorts\/|live\/)([\w-]{11})/)||[])[1];
  let id=DEF,on=false;try{id=localStorage.getItem("ss-yt")||DEF}catch(e){}
  const frame=document.createElement("iframe");frame.className="yt";frame.title="Café video";frame.allow="autoplay; encrypted-media";
  const load=()=>frame.src=`https://www.youtube.com/embed/${id}?autoplay=1&mute=1&loop=1&playlist=${id}&controls=0&playsinline=1&rel=0&enablejsapi=1`;
  const cmd=func=>frame.contentWindow.postMessage(JSON.stringify({event:"command",func,args:[]}),"*");
  const bar=document.createElement("div");bar.className="tv";
  const btn=(text,fn)=>{const b=document.createElement("button");b.textContent=text;b.onclick=()=>fn(b);bar.append(b)};
  btn("🔊 Video music on",b=>{
    on=!on;cmd(on?"unMute":"mute");cmd("playVideo");b.textContent=on?"🔇 Video music off":"🔊 Video music on";
    const pill=document.querySelector(".music-pill.playing .music-btn");if(on&&pill)pill.click();
  });
  btn("🎀 Change video",()=>{
    const v=prompt("YouTube video link paste karo");if(!v)return;
    const n=parse(v);if(!n){alert("Ye YouTube video link nahi lag raha");return}
    id=n;try{localStorage.setItem("ss-yt",n)}catch(e){}
    on=false;bar.firstChild.textContent="🔊 Video music on";load();
  });
  frame.hidden=true;
  const soundBtn=bar.firstChild,changeBtn=bar.lastChild;soundBtn.hidden=changeBtn.hidden=true;
  btn("📺 YouTube video",b=>{
    const video=frame.hidden;frame.hidden=!video;soundBtn.hidden=changeBtn.hidden=!video;
    if(video)load();else{frame.src="about:blank";on=false;soundBtn.textContent="🔊 Video music on"}
    b.textContent=video?"☕ Barista scene":"📺 YouTube video";
  });
  document.body.append(frame,bar);
})();

/* Barista café scene (canvas): background, welcome banner aur timer ke peeche */
(function(){
  const still=matchMedia("(prefers-reduced-motion:reduce)");
  let g;
  const R=(x,y,w,h,f)=>{g.fillStyle=f;g.fillRect(x,y,w,h)};
  const E=(x,y,a,b,f,r=0)=>{g.fillStyle=f;g.beginPath();g.ellipse(x,y,a,b,r,0,7);g.fill()};
  const P=(f,...p)=>{g.fillStyle=f;g.beginPath();g.moveTo(p[0],p[1]);for(let i=2;i<p.length;i+=2)g.lineTo(p[i],p[i+1]);g.fill()};
  const L=(col,w,...p)=>{g.strokeStyle=col;g.lineWidth=w;g.lineCap="round";g.lineJoin="round";g.beginPath();g.moveTo(p[0],p[1]);for(let i=2;i<p.length;i+=2)g.lineTo(p[i],p[i+1]);g.stroke()};
  const T=(s,x,y,size,col)=>{g.fillStyle=col;g.font=size+"px 'Comic Sans MS',cursive";g.textAlign="center";g.fillText(s,x,y)};
  const steam=(x,y,t,n)=>{for(let k=0;k<n;k++){const f=(t/2600+k/n)%1,pts=[];for(let j=0;j<=5;j++)pts.push(x+k*9+Math.sin(j+t/400+k)*5,y-f*35-j*6);L("rgba(255,245,230,"+.5*Math.sin(f*Math.PI)+")",3,...pts)}};

  function scene(t){
    R(0,0,800,450,"#4a2e27");
    for(let y=0;y<320;y+=20)for(let x=(y/20%2)*-25;x<800;x+=50)R(x+1,y+1,48,18,(x*7+y)%3?"#55362c":"#5e3b2f");
    /* khidki: shaam ki sadak */
    R(36,70,170,200,"#2f4468");
    for(let i=0;i<9;i++)E(52+(i*67)%145,170+(i*31)%60,5+i%3*3,5+i%3*3,"rgba(255,200,120,"+(.3+.2*Math.sin(t/800+i))+")");
    const walk=(t/45)%260-40;if(walk>36&&walk<196){E(walk+6,206,9,10,"#1c2a44");R(walk-4,214,20,56,"#1c2a44")}
    g.strokeStyle="#8b5a3c";g.lineWidth=10;g.strokeRect(36,70,170,200);R(118,70,6,200,"#8b5a3c");
    /* chalkboard */
    R(590,55,175,130,"#8b5a3c");R(598,63,159,114,"#22302b");
    T("today’s brew",677,88,18,"#ffe2a8");
    [["latte","25 min"],["mocha","45 min"],["matcha","60 min"]].forEach(([a,b],i)=>{T(a,640,118+i*23,14,"#eef0e6");T(b,718,118+i*23,14,"#eef0e6")});
    /* shelf aur jars */
    R(590,235,180,8,"#a8704a");
    for(let i=0;i<5;i++){const x=600+i*34;R(x,202,24,33,"rgba(235,220,200,.55)");R(x+2,214+i%3*4,20,21-i%3*4,["#6f4426","#8fa36b","#b9775a"][i%3]);R(x+2,197,20,6,"#3a2a25")}
    /* barista */
    const bob=Math.sin(t/600)*2,cycle=(t%7000)/7000,pour=cycle<.6;
    g.save();g.translate(0,bob);
    P("#f1e3cf",340,340,352,225,380,208,425,208,455,225,468,340);
    P("#3f5a4a",368,235,436,235,452,340,354,340);L("#3f5a4a",6,372,238,386,208);L("#3f5a4a",6,432,238,420,208);
    R(387,272,30,20,"#355041");
    R(392,188,20,26,"#e8b48f");
    E(403,160,36,39,"#f2c3a0");
    E(403,140,39,24,"#3b2621");E(372,166,12,26,"#3b2621");E(437,162,9,20,"#3b2621");
    E(403,128,36,18,"#c4634a");R(367,128,72,10,"#c4634a");E(437,138,22,6,"#a94f3a");
    if(t%3800<130){L("#3b2621",3,386,166,394,166);L("#3b2621",3,414,166,422,166)}
    else{E(390,166,3,4,"#3b2621");E(418,166,3,4,"#3b2621")}
    E(382,178,7,4,"rgba(220,110,100,.45)");E(427,178,7,4,"rgba(220,110,100,.45)");
    g.strokeStyle="#8a4a3c";g.lineWidth=2.5;g.beginPath();g.arc(404,178,8,.3,2.8);g.stroke();
    /* haath: pitcher se doodh */
    const lift=pour?Math.sin(cycle/.6*Math.PI):0,hx=455-lift*8,hy=290-lift*30;
    L("#e6d3b8",20,447,232,478,272,hx+8,hy);E(hx+6,hy,10,9,"#f2c3a0");
    g.save();g.translate(hx-10,hy-4);g.rotate(-lift*.9);P("#cfd6da",-16,-18,12,-18,9,16,-13,16);P("#cfd6da",-16,-18,-26,-21,-14,-10);g.restore();
    L("#e6d3b8",20,360,232,338,290,378,316);E(382,317,11,9,"#f2c3a0");
    g.restore();
    if(pour&&lift>.45)L("#fff6e8",4,hx-31,hy-13+bob,410,318);
    /* cup */
    P("#fff6e8",384,314,436,314,428,345,392,345);E(410,314,26,7,"#a9744f");
    const art=Math.min(1,cycle*2);E(405,314,6*art,3*art,"#fff1dd");E(415,314,6*art,3*art,"#fff1dd");
    if(!pour)steam(398,308,t,3);
    /* counter */
    R(0,340,800,110,"#7a4e32");R(0,340,800,12,"#b57c52");
    for(let x=0;x<800;x+=44)R(x,352,3,98,"#68402a");
    T("StudySync Café",400,400,26,"#f6dfb8");
    /* espresso machine */
    R(222,235,110,105,"#c9584a");R(214,222,126,18,"#e8ddd0");R(236,262,82,30,"#e8ddd0");
    E(256,277,9,9,"#3a2a25");L("#c9584a",2,256,277,256+Math.cos(t/900)*7,277+Math.sin(t/900)*7);
    E(294,277,5,5,Math.sin(t/500)>0?"#ffd45c":"#8a6a40");
    R(264,292,26,12,"#3a2a25");R(265,318,24,22,"#fff6e8");L("#6f4426",3,277,305,277,318);
    steam(230,215,t,3);
    /* pastry dome aur plant */
    R(515,330,100,10,"#e8ddd0");E(545,322,20,10,"#d99a4e",-.2);E(585,322,20,10,"#c98a42",.2);
    g.strokeStyle="rgba(230,240,245,.7)";g.lineWidth=3;g.beginPath();g.arc(565,330,48,Math.PI,0);g.stroke();E(565,280,6,6,"#cfd6da");
    for(let k=-3;k<=3;k++){const a=k*.4+Math.sin(t/1700+k)*.05;E(705+Math.sin(a)*36,295-Math.cos(a)*36,11,32,k%2?"#6f8f63":"#88a877",a)}
    P("#d0835c",678,292,732,292,722,340,688,340);
    /* latakte lamps */
    [130,290,480,560].forEach((x,i)=>{
      const s=Math.sin(t/1500+i)*4,y=58+i%2*18;
      L("#241712",2,x,0,x+s,y);
      const glow=g.createRadialGradient(x+s,y+20,3,x+s,y+20,95);glow.addColorStop(0,"rgba(255,196,100,.5)");glow.addColorStop(1,"rgba(255,196,100,0)");R(x+s-95,y-75,190,190,glow);
      E(x+s,y+14,17,17,"#ffdf9e");
    });
  }

  const views=[];
  function mount(parent,css,fy){
    const c=document.createElement("canvas");c.setAttribute("aria-hidden","true");c.style.cssText=css;
    parent.prepend(c);views.push({c,fy});return c;
  }
  const bg=mount(document.body,"position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:-1;pointer-events:none",1);
  mount(document.querySelector("#welcome .welcome-content"),"display:block;width:100%;aspect-ratio:16/9;margin:0 auto 14px;border-radius:24px;box-shadow:0 16px 36px #3b201455",.5);
  mount(document.querySelector(".cafe-scene"),"position:absolute;inset:0;width:100%;height:100%;z-index:0",.6);

  function draw(t){
    const yt=document.querySelector(".yt");
    bg.hidden=!!yt&&!yt.hidden;
    for(const {c,fy} of views){
      const w=c.clientWidth,h=c.clientHeight;if(!w||!h)continue;
      const d=Math.min(devicePixelRatio||1,2),W=Math.round(w*d),H=Math.round(h*d);
      if(c.width!==W||c.height!==H){c.width=W;c.height=H}
      g=c.getContext("2d");const s=Math.max(w/800,h/450);
      g.setTransform(d*s,0,0,d*s,d*(w-800*s)/2,d*(h-450*s)*fy);
      scene(still.matches?1500:t);
    }
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
})();
