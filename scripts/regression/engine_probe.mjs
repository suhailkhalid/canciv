import fs from "node:fs";
const E = await import(new URL("../../web/js/sim/engine.js", import.meta.url));
const J=(n)=>JSON.parse(fs.readFileSync(new URL(`../../web/data/sim/${n}.json`, import.meta.url),"utf8"));
const ctx=E.createContext(J("params"),J("baseline"),{exposure:J("exposure")});
const ids=["pop","gap_pbo","price","rent","gdp_pc","unemp","deficit","debt"];
const r=(lv,ext)=>{let st=E.initState(ctx,{role:"pm",seed:1}); if(ext) st.external=ext; for(const[k,v] of Object.entries(lv))E.setLever(st,k,v); E.runTo(ctx,st,2030); const o={}; for(const i of ids){const x=E.indicator(ctx,st,i,"01",2030); o[i]=x&&{base:+(x.base??0).toFixed?.(2),delta:x.delta!=null?+x.delta.toFixed(3):null,pct:x.pct!=null?+x.pct.toFixed(2):null}} return o;};
const sc0={current:{},imm2023:{L1:465000,L2:600000},lowImm:{L1:250000,L2:200000},bch10:{L3:10},noGST:{L4:"off"},escalate:{L5:"escalate"},def2:{L6:"flat2"},cht5:{L7:"fixed5"},nobal:{L8:"none"},bal27:{L8:"2027"}};
const sc={def2:sc0.def2,cht5:sc0.cht5,nobal:sc0.nobal,bal27:sc0.bal27};for(const[k,v] of Object.entries(sc)){try{console.log(k,JSON.stringify(r(v)))}catch(e){console.log(k,"ERR",e.message)}}
const p=J("params"); console.log(JSON.stringify(p.levers.pm.map(l=>[l.id,l.options||[l.min,l.max]])));
try{console.log("MC",JSON.stringify(E.monteCarlo(ctx,E.initState(ctx,{role:"pm"}),{n:200,toYear:2035,levers:{L1:300000},ids:["pop","gap_pbo"]})).slice(0,800))}catch(e){console.log(e.message)}
try{console.log("tornado",JSON.stringify(E.tornado(ctx,E.initState(ctx,{role:"pm"}),"gap_pbo")).slice(0,600))}catch(e){console.log("tornado",e.message)}
let m=E.initState(ctx,{role:"mayor",muni:"3524001"});E.runTo(ctx,m,2031);for(const i of["m_pledge","m_starts","m_tax","m_backlog"]){try{console.log(i,JSON.stringify(E.mayorIndicator(ctx,m,i,2031)))}catch(e){console.log(i,e.message)}}
console.log("mayorAvail",JSON.stringify(E.mayorAvailability?.(ctx,"3521005")));
try{console.log("backtest",JSON.stringify(J("backtest")).slice(0,700))}catch(e){}
