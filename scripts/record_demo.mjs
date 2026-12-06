// Records the README demo: drives the running Streamlit app in headless Chrome through the
// DevTools protocol and writes one PNG per frame. Node 20+ and Google Chrome; no npm deps.
//
//   streamlit run app/streamlit_app.py --server.port 8504      # in another shell
//   mkdir -p /tmp/rec && node scripts/record_demo.mjs /tmp/rec
//   ffmpeg -framerate 12 -i /tmp/rec/f%05d.png -vf scale=1280:-2 \
//          -c:v libx264 -pix_fmt yuv420p -crf 26 docs/media/demo.mp4
//
// The sequence is scripted, so the recording is reproducible. It never sets an API key and
// never presses Generate report: no Gemini request is made.
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
const OUT=process.argv[2] || "/tmp/rec", FPS=10, W=1440, H=900;
const chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const profile=mkdtempSync(tmpdir()+"/bc-rec-"); const port=9499;
const proc=spawn(chrome,["--headless=new","--disable-gpu","--hide-scrollbars","--force-device-scale-factor=1",
  `--remote-debugging-port=${port}`,`--user-data-dir=${profile}`,`--window-size=${W},${H}`,"about:blank"],{stdio:"ignore"});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let t; for(let i=0;i<60&&!t;i++){try{t=(await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x=>x.type==="page");}catch{await sleep(200);} }
const ws=new WebSocket(t.webSocketDebuggerUrl); await new Promise(r=>ws.addEventListener("open",r));
let id=0;const p=new Map(); ws.addEventListener("message",e=>{const m=JSON.parse(e.data); if(m.id&&p.has(m.id)){p.get(m.id)(m);p.delete(m.id);}});
const send=(m,params={})=>new Promise(r=>{const i=++id;p.set(i,r);ws.send(JSON.stringify({id:i,method:m,params}));});
const ev=async x=>(await send("Runtime.evaluate",{expression:x,returnByValue:true,awaitPromise:true})).result?.result?.value;
await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride",{width:W,height:H,deviceScaleFactor:1,mobile:false});
const APP = process.env.APP_URL || "http://localhost:8504/";
await send("Page.navigate",{url:APP});
for(let i=0;i<80;i++){await sleep(500); if(await ev(`!!document.querySelector('[role=tablist]')`)) break;}
await sleep(3500);

const M = `document.querySelector('[data-testid="stMain"]')`;
let n=0;
const frame=async()=>{const r=await send("Page.captureScreenshot",{format:"png"});
  writeFileSync(`${OUT}/f${String(n++).padStart(5,"0")}.png`,Buffer.from(r.result.data,"base64"));};
const hold=async s=>{for(let i=0;i<Math.round(s*FPS);i++) await frame();};
async function scrollTo(target,sec){
  const start=await ev(`${M}.scrollTop`); const steps=Math.round(sec*FPS);
  for(let i=1;i<=steps;i++){const q=i/steps,e=q<0.5?2*q*q:1-Math.pow(-2*q+2,2)/2;
    await ev(`${M}.scrollTop=${Math.round(start+(target-start)*e)}`); await frame();}
}
const offsetOf = sel => `(()=>{const m=${M},e=document.querySelector(${JSON.stringify(sel)});
  return Math.round(e.getBoundingClientRect().top - m.getBoundingClientRect().top + m.scrollTop);})()`;
const clickTab = name => `(()=>{const t=[...document.querySelectorAll('[role=tab]')].find(x=>x.textContent.trim()===${JSON.stringify(name)}); if(!t) return 'MISSING'; t.click(); return 'ok';})()`;
const activeTab = `(()=>{const t=document.querySelector('[role=tab][aria-selected="true"]'); return t?t.textContent.trim():'none';})()`;

await ev(`${M}.scrollTop=0`);
await hold(3);
await scrollTo(560,4); await hold(3);          // intro + value cards
await scrollTo(1050,4); await hold(3.5);        // mode cards
await scrollTo(1430,3); await hold(3);          // how it works + prediction banner
const ty = await ev(offsetOf('[role=tablist]')) - 40;
console.log("tabs at", ty);
await scrollTo(ty,3); await hold(2.5);
await scrollTo(ty+720,4); await hold(3);        // summary
await scrollTo(ty+1500,4.5); await hold(3);     // published evidence
await scrollTo(ty,2.5);
console.log("pub:", await ev(clickTab("Publications"))); await hold(2.5);
console.log("active:", await ev(activeTab));
await scrollTo(ty+640,4); await hold(3);
await scrollTo(ty,2.5);
console.log("pred:", await ev(clickTab("Prediction"))); await hold(2.5);
console.log("active:", await ev(activeTab));
await scrollTo(ty+520,3.5); await hold(3.5);
await scrollTo(ty+1400,4); await hold(3);
await scrollTo(ty,2.5);
console.log("prov:", await ev(clickTab("Provenance"))); await hold(2.5);
console.log("active:", await ev(activeTab));
await scrollTo(ty+600,3.5); await hold(4);
await scrollTo(0,3);
console.log("live:", await ev(`(()=>{const i=[...document.querySelectorAll('[data-testid="stSidebar"] input[type=radio]')][1]; if(!i) return 'MISSING'; i.click(); return 'ok';})()`));
await hold(3.5);
console.log("mode now:", await ev(`document.body.innerText.includes('No Gemini API key found') ? 'live' : 'example'`));
const qy = Math.max(0, await ev(offsetOf('textarea')) - 340);
await scrollTo(qy,4); await hold(2.5);
console.log("sugg:", await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='Look for disagreement'); if(!b) return 'MISSING'; b.click(); return 'ok';})()`));
await hold(4); await hold(3);
console.log("frames",n,"dur",(n/FPS).toFixed(1));
ws.close(); proc.kill();
