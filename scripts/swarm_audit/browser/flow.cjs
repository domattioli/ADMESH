const {chromium}=require("playwright"),fs=require("fs"),assert=require("assert");
const OUT="/tmp/claude-0/s/555865376264/scratchpad/draw/";
(async()=>{
 const b=await chromium.launch({executablePath:"/opt/pw-browsers/chromium"});
 const errs=[];
 const open=async(o)=>{const c=await b.newContext({deviceScaleFactor:2,acceptDownloads:true,...o});const p=await c.newPage();p.on("pageerror",e=>errs.push(String(e)));p.on("console",m=>m.type()==="error"&&errs.push(m.text()));await p.goto("http://127.0.0.1:8765/");return p;};
 const geo=async(p)=>p.evaluate(()=>{const c=document.getElementById("draw-canvas"),r=c.getBoundingClientRect(),x=c.getContext("2d");x.font="12px "+getComputedStyle(document.documentElement).getPropertyValue("--font-sans").trim();const u=+document.getElementById("draw-scale").value;const L=Math.ceil(Math.max(...[0,5,10].map(k=>x.measureText(String(k*u)).width)))+14;return{x:r.left+1+L,y:r.top+1+12,cell:(c.clientWidth-L-14)/20};});
 const at=async(p,q)=>{const g=await geo(p);return[g.x+q[0]*g.cell,g.y+(12-q[1])*g.cell];};
 const click=async(p,q)=>{const[x,y]=await at(p,q);await p.mouse.click(x,y);};
 const status=(p)=>p.textContent("#draw-status");
 const save=async(p,id)=>{const[d]=await Promise.all([p.waitForEvent("download"),p.click(id)]);const f=OUT+d.suggestedFilename();await d.saveAs(f);return f;};
 // ---- desktop light: full flow
 let p=await open({viewport:{width:1100,height:1000},colorScheme:"light"});
 await p.waitForSelector('[data-state="empty"]:not([hidden])');
 assert(await p.isDisabled("#mesh-button"));
 await p.click("#draw-button"); await p.waitForTimeout(100);
 await p.locator("#draw-canvas").scrollIntoViewIfNeeded();
 console.log("empty:",await status(p)); await p.screenshot({path:OUT+"s0_empty.png",fullPage:true});
 await p.click("#mesh-button"); console.log("mesh empty:",await p.textContent("#error-text"));
 await p.locator("#draw-canvas").scrollIntoViewIfNeeded();
 for(const q of [[1,1],[18,1],[19,6],[11,6]]) await click(p,q);
 console.log("4 pts:",await status(p)," error hidden:",await p.isHidden('[data-state="error"]'));
 let m=await at(p,[8,9]);await p.mouse.move(...m);await p.waitForTimeout(80);console.log("pointer:",await p.textContent("#draw-pointer"));
 await p.screenshot({path:OUT+"s1_drawing.png",fullPage:true});
 await click(p,[11,11]);await click(p,[1,11]);await click(p,[1,1]);
 console.log("closed:",await status(p));
 for(const q of [[4,3],[7,3],[7,6],[4,6]]) await click(p,q);
 await p.click("#draw-close");console.log("island:",await status(p));
 // drag island corner to cross the outer boundary, look, undo
 await p.locator("#draw-canvas").scrollIntoViewIfNeeded();
 let a=await at(p,[7,6]),z=await at(p,[13,8]);await p.mouse.move(...a);await p.mouse.down();await p.mouse.move((a[0]+z[0])/2,(a[1]+z[1])/2);await p.mouse.move(...z);await p.mouse.up();
 console.log("dragged:",await status(p));await p.waitForTimeout(80);await p.screenshot({path:OUT+"s2_invalid.png",fullPage:true});
 assert(await p.isDisabled("#draw-download"));
 await p.click("#mesh-button");console.log("mesh invalid:",await p.textContent("#error-text"));
 await p.click("#draw-undo");console.log("undo:",await status(p),"error hidden:",await p.isHidden('[data-state="error"]'));
 // select + Delete key + undo
 await p.locator("#draw-canvas").scrollIntoViewIfNeeded();
 await click(p,[7,6]);console.log("select:",await status(p));await p.keyboard.press("Delete");
 assert.equal(await p.locator("#draw-lists tbody tr").count(),9);await p.keyboard.press("Control+z");
 assert.equal(await p.locator("#draw-lists tbody tr").count(),10);
 const jf=await save(p,"#draw-download");console.log(fs.readFileSync(jf,"utf8"));
 await p.fill("#h-max","60");await p.fill("#h-min","20");
 await p.click("#mesh-button");await p.waitForSelector('[data-state="ready"]:not([hidden])',{timeout:120000});
 console.log("result:",await p.textContent("#stat-nodes"),await p.textContent("#stat-elements"),await p.locator("#checks").innerText());
 console.log(await save(p,"#download-fort14"),await save(p,"#download-msh"));
 await p.waitForTimeout(100);await p.screenshot({path:OUT+"s3_result.png",fullPage:true});
 assert.deepEqual(JSON.parse(fs.readFileSync(OUT+"last_message.json")).text,fs.readFileSync(jf,"utf8"));
 // switching the source: the example clears its sizes when the drawing comes back
 await p.selectOption("#example-select","wnat");await p.waitForFunction(()=>document.getElementById("h-max").value==="2");
 assert(await p.isHidden("#draw-panel"));await p.click("#draw-button");
 assert.equal(await p.inputValue("#h-max"),"");assert.equal(await p.inputValue("#example-select"),"");
 assert.equal(await p.locator("#draw-lists tbody tr").count(),10);
 // scale: same picture, new coordinates
 await p.fill("#draw-scale","0");await p.click("#mesh-button");console.log("scale 0:",await p.textContent("#error-text"));
 await p.fill("#draw-scale","250");console.log("area:",await p.textContent("#draw-area"));
 // ---- dark, keyboard only
 p=await open({viewport:{width:1100,height:1000},colorScheme:"dark"});
 await p.waitForSelector('[data-state="empty"]:not([hidden])');
 await p.focus("#draw-button");await p.keyboard.press("Enter");
 await p.focus("#draw-points summary");await p.keyboard.press("Enter");await p.focus("#draw-x");
 const type=async(x,y)=>{await p.keyboard.type(String(x));await p.keyboard.press("Tab");await p.keyboard.type(String(y));await p.keyboard.press("Enter");};
 await type(100,100);await type(1200,100);console.log("typed bad:",await status(p));
 console.log("focus on bad field:",await p.evaluate(()=>document.activeElement.id));await p.fill("#draw-y","");await p.focus("#draw-x");
 await type(900,123.456);await type(900,500);await type(100,500);
 await p.focus("#draw-close");await p.keyboard.press("Enter");console.log("kbd closed:",await status(p));
 await p.focus('input[aria-label="Outer boundary, point 2, y"]');await p.keyboard.press("Control+a");await p.keyboard.type("100.5");await p.keyboard.press("Tab");
 console.log("focus after edit:",await p.evaluate(()=>document.activeElement.getAttribute("aria-label")));
 await p.focus('button[aria-label="Delete point 4 of outer boundary"]');await p.keyboard.press("Enter");
 console.log("focus after delete:",await p.evaluate(()=>document.activeElement.getAttribute("aria-label")),"|",await status(p));
 await p.waitForTimeout(80);await p.screenshot({path:OUT+"s4_dark.png",fullPage:true});
 await p.click("#theme-toggle");await p.waitForTimeout(80);await p.screenshot({path:OUT+"s5_toggled.png",fullPage:true});
 // ---- phone, touch
 p=await open({viewport:{width:375,height:812},isMobile:true,hasTouch:true,colorScheme:"light"});
 await p.waitForSelector('[data-state="empty"]:not([hidden])');
 await p.tap("#draw-button");await p.waitForTimeout(80);await p.locator("#draw-canvas").scrollIntoViewIfNeeded();
 const tap=async q=>{const[x,y]=await at(p,q);await p.touchscreen.tap(x,y);};
 for(const q of [[1,1],[19,1],[19,11],[10,11],[10,6],[9,6],[9,11],[1,11],[1,1]]) await tap(q);
 for(const q of [[4,3],[6,3],[5,5],[4,3]]) await tap(q);
 console.log("touch:",await status(p),await p.locator("#draw-lists tbody tr").count());
 await p.tap("#draw-points summary");await p.waitForTimeout(80);
 console.log("overflow:",await p.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]));
 await p.screenshot({path:OUT+"s6_phone.png",fullPage:true});
 console.log("page errors:",errs);
 await b.close();
})().catch(e=>{console.error(e);process.exit(1);});
