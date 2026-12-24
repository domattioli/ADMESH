// Serves web/ on localhost. worker.js is replaced by a stub that sends the mesh message to CPython
// running the PY_RUN source of the real worker.js. usage: node server.cjs <repo> <python> <port>
const http=require("http"),fs=require("fs"),path=require("path"),{spawnSync}=require("child_process");
const [,,repo,python,port]=process.argv;
const PY=`
import re,sys,json,os
src=re.search(r"const PY_RUN = \`\\n(.*?)\\n\`;",open(sys.argv[1]).read(),re.S).group(1)
os.makedirs("/tmp/claude-0/s/555865376264/scratchpad/draw/run",exist_ok=True)
m=json.load(sys.stdin); p="/tmp/claude-0/s/555865376264/scratchpad/draw/run/"+m["name"]; open(p,"w").write(m["text"])
ns={}; exec(src,ns); sys.stdout.write("\\n@@"+ns["run"](p,m["hMin"],m["hMax"],None))
`;
const STUB=`self.postMessage({type:"status",text:"stub"});setTimeout(()=>self.postMessage({type:"ready",version:"stub"}),200);
self.onmessage=async e=>{self.postMessage({type:"status",text:"Computing element sizes"});const r=await fetch("/__mesh",{method:"POST",body:JSON.stringify(e.data)});const t=await r.text();
if(r.ok)self.postMessage({type:"result",result:JSON.parse(t)});else self.postMessage({type:"error",message:t});};`;
const types={".html":"text/html",".js":"text/javascript",".json":"application/json"};
http.createServer((q,s)=>{const u=q.url.split("?")[0];
 if(u==="/__mesh"){let b="";q.on("data",d=>b+=d);q.on("end",()=>{fs.writeFileSync("/tmp/claude-0/s/555865376264/scratchpad/draw/last_message.json",b);const r=spawnSync(python,["-c",PY,path.join(repo,"web/worker.js")],{input:b,encoding:"utf8",maxBuffer:1e9,env:{...process.env,NUMBA_NUM_THREADS:"1"}});
  const o=r.stdout.split("@@")[1];s.writeHead(o?200:500);s.end(o||r.stderr.trim().split("\n").pop());});return;}
 if(u==="/worker.js"){s.writeHead(200,{"content-type":"text/javascript"});s.end(STUB);return;}
 const f=path.join(repo,"web",u==="/"?"index.html":u);if(!fs.existsSync(f)){s.writeHead(404);s.end();return;}
 s.writeHead(200,{"content-type":types[path.extname(f)]||"text/plain"});s.end(fs.readFileSync(f));}).listen(+port,"127.0.0.1",()=>console.log("up"));
