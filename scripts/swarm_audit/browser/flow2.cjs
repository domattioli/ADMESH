// Edge checks: no snap, touch drag, undo of clear, no-op edits, file and example switching, stale download name.
const {chromium}=require("playwright"),fs=require("fs"),assert=require("assert");
const OUT="/tmp/claude-0/s/555865376264/scratchpad/draw/";
(async()=>{
 const b=await chromium.launch({executablePath:"/opt/pw-browsers/chromium"});const errs=[];
 const c=await b.newContext({viewport:{width:375,height:812},isMobile:true,hasTouch:true,deviceScaleFactor:2,acceptDownloads:true});
 const p=await c.newPage();p.on("pageerror",e=>errs.push(String(e)));await p.goto("http://127.0.0.1:8765/");
 await p.waitForSelector('[data-state="empty"]:not([hidden])');await p.tap("#draw-button");await p.waitForTimeout(80);
 const box=async()=>{await p.locator("#draw-canvas").scrollIntoViewIfNeeded();return p.locator("#draw-canvas").boundingBox();};
 const at=async q=>{const r=await box();const L=await p.evaluate(()=>{const c=document.getElementById("draw-canvas"),x=c.getContext("2d");x.font="12px "+getComputedStyle(document.documentElement).getPropertyValue("--font-sans").trim();return Math.ceil(Math.max(...["0","250","500"].map(k=>x.measureText(k).width)))+14;});const cell=(r.width-2-L-14)/20;return[r.x+1+L+q[0]*cell,r.y+1+12+(12-q[1])*cell];};
 const tap=async q=>p.touchscreen.tap(...await at(q));
 const pts=()=>p.$$eval("#draw-lists tbody tr",t=>t.map(r=>[...r.querySelectorAll("input")].map(i=>+i.value)));
 for(const q of [[2,2],[18,2],[18,10],[2,10],[2,2]])await tap(q);
 // real touch drag through the DevTools protocol; the page must not scroll
 const cdp=await c.newCDPSession(p);const from=await at([18,10]),to=await at([15,8]);const y0=await p.evaluate(()=>scrollY);
 const T=(type,q)=>cdp.send("Input.dispatchTouchEvent",{type,touchPoints:q?[{x:q[0],y:q[1]}]:[]});
 await T("touchStart",from);for(let i=1;i<=6;i++)await T("touchMove",[from[0]+(to[0]-from[0])*i/6,from[1]+(to[1]-from[1])*i/6]);await T("touchEnd");
 console.log("touch drag:",JSON.stringify(await pts()),"scrolled:",await p.evaluate(()=>scrollY)-y0);
 await p.tap("#draw-undo");console.log("one undo:",JSON.stringify((await pts())[2]));
 // Clear, then undo
 await p.tap("#draw-clear");assert.equal((await pts()).length,0);await p.tap("#draw-undo");assert.equal((await pts()).length,4);
 // no snap: a typed or tapped off-grid point
 await p.uncheck("#draw-snap");await tap([5.5,5.3]);await tap([8.2,5.1]);await tap([7,7.4]);await p.tap("#draw-close");console.log("no snap:",JSON.stringify((await pts()).slice(4)));
 // committing an unchanged value adds no undo step
 await p.tap("#draw-points summary");const f=p.locator('input[aria-label="Outer boundary, point 1, x"]');await f.fill("150");await f.press("Enter");await p.locator("#draw-x").focus();
 await p.tap("#draw-undo");console.log("undo typed edit:",JSON.stringify((await pts())[0]));
 // a mesh from the drawing keeps its name after the source changes
 await p.fill("#h-min","50");await p.fill("#h-max","80");await p.tap("#mesh-button");await p.waitForSelector('[data-state="ready"]:not([hidden])',{timeout:120000});
 await p.setInputFiles("#domain-file",{name:"other.json",mimeType:"application/json",buffer:Buffer.from("{}")});
 assert(await p.isHidden("#draw-panel"));
 const[d]=await Promise.all([p.waitForEvent("download"),p.tap("#download-fort14")]);console.log("name:",d.suggestedFilename());
 await p.tap("#draw-button");assert.equal(await p.inputValue("#domain-file"),"");
 // units changed: same picture, new coordinates
 await p.fill("#draw-scale","0.1");console.log("rescaled:",JSON.stringify(await pts()));
 console.log("errors:",errs);await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
