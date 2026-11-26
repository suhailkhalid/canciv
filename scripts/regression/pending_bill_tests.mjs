import fs from "node:fs";
const R=new URL("../../", import.meta.url).pathname;
const E=await import(R+"web/js/sim/engine.js");
const J=(n)=>JSON.parse(fs.readFileSync(R+`web/data/sim/${n}.json`,"utf8"));
const ctx=E.createContext(J("params"),J("baseline"),{exposure:J("exposure")});
const f=(x,d=1)=>x==null?"n/a":(Math.abs(x)>=1000?Math.round(x).toLocaleString():(+x).toFixed(d));
const band=(mc,id,geo,y)=>{const r=mc.bands[id]?.[geo]?.find(b=>b.y===y);return r?`${f(r.p10,2)} / ${f(r.p50,2)} / ${f(r.p90,2)}`:"n/a"};
const pm=()=>E.initState(ctx,{role:"pm",seed:1});
const out=[];const log=(...a)=>{const s=a.join(" ");console.log(s);out.push(s)};
const ids=["pop","gap_pbo","price","rent","gdp_pc","unemp","deficit","debt"];
function mc(levers,ext,geos=["01"],to=2031,st0=pm()){return E.monteCarlo(ctx,st0,{n:200,toYear:to,levers,external:ext,ids,geos})}

log("## T1 Federal Budget 2026 (tabled 2026-11-05, BIA not yet passed): homelessness $11.2B/4y as L3 proxy +2.8B/yr, plus L8 2027");
let m=mc({L3:1.46+2.8,L8:"2027"});
for(const i of ["gap_pbo","rent","deficit","debt","unemp"]) log(`  ${i} 2031 p10/p50/p90: ${band(m,i,"01",2031)}`);

log("## T2 Hypothetical next Levels Plan: PR 380K→350K. immediate vs in force 2028 vs 70% passage odds");
const run=(when)=>{let s=pm();E.runTo(ctx,s,when-1);E.setLever(s,"L1",350000);E.runTo(ctx,s,2031);return E.indicator(ctx,s,"pop","01",2031).delta};
const now=run(2026),lag=run(2028);
log(`  pop Δ2031 immediate ${f(now)} | staged 2028 ${f(lag)} | 70% expected ${f(0.7*lag)} (hand-computed; engine can't do this)`);
let s=pm();E.runTo(ctx,s,2027);E.setLever(s,"L1",350000);
const m2=E.monteCarlo(ctx,s,{n:200,toYear:2031,ids:["pop","gap_pbo","unemp"],geos:["01","35","24"]});
log(`  staged MC pop Δ 2031 CA: ${band(m2,"pop","01",2031)} | ON: ${band(m2,"pop","35",2031)} | QC: ${band(m2,"pop","24",2031)} | unemp: ${band(m2,"unemp","01",2031)}`);

log("## T3 C-2 Strong Borders Act (2nd reading): no lever/param/indicator maps → cannot represent");

log("## T4 CUSMA breakdown: US severe + L5 escalate");
m=mc({L5:"escalate"},"severe",["01","35","48","24"]);
for(const g of ["01","35","48","24"]) log(`  geo ${g} gdp_pc 2028: ${band(m,"gdp_pc",g,2028)} | unemp: ${band(m,"unemp",g,2028)}`);

log("## T5 Quebec PQ cuts QC PR by 20K (hypothetical). Only tool: national L1 −20K");
s=pm();E.setLever(s,"L1",360000);E.runTo(ctx,s,2031);
for(const g of ["01","24","35","59"]) log(`  geo ${g} pop Δ2031 ${f(E.indicator(ctx,s,"pop",g,2031).delta)}`);

log("## T6 Montréal Budget 2027 +9.8% tax (tabled 2026-11-24) — mayor role");
try{log("  availability "+JSON.stringify(E.mayorAvailability(ctx,"2466023")));let ms=E.initState(ctx,{role:"mayor",muni:"2466023"});E.setLever(ms,"M2",9.8);E.runTo(ctx,ms,2030);for(const i of["m_tax","m_starts","m_backlog"])log(`  ${i} `+JSON.stringify(E.mayorIndicator(ctx,ms,i,2030)))}catch(e){log("  ERR "+e.message)}

log("## T7 Oakville GO transit-oriented community (prov. plan Apr 2026): M4 on, M3 +20%");
let o0=E.initState(ctx,{role:"mayor",muni:"3524001"});
let mo=E.monteCarlo(ctx,o0,{n:200,toYear:2031,levers:{M4:"on",M3:20},ids:["m_pledge","m_starts","m_backlog","m_tax"]});
const ob=(i)=>{const r=Object.values(mo.bands[i])[0].find(b=>b.y===2031);return `${f(r.p10)} / ${f(r.p50)} / ${f(r.p90)}`};
for(const i of["m_pledge","m_starts","m_backlog","m_tax"]) log(`  ${i} Δ2031 ${ob(i)}`);
let o=E.initState(ctx,{role:"mayor",muni:"3524001"});E.setLever(o,"M4","on");E.setLever(o,"M3",20);E.runTo(ctx,o,2031);
log("  pledge level 2031 "+f(E.mayorIndicator(ctx,o,"m_pledge",2031).sim)+" of 33,000");
log("  why m_pledge: "+JSON.stringify(E.why(ctx,o,"m_pledge","3524001",2031)).slice(0,300));

log("## T8 Ontario Bill 17 DC deferral to occupancy (timing, not rate): proxy M1 0.8");
o=E.initState(ctx,{role:"mayor",muni:"3524001"});E.setLever(o,"M1",0.8);E.runTo(ctx,o,2031);
for(const i of["m_starts","m_dc","m_backlog"]) log(`  ${i} `+JSON.stringify(E.mayorIndicator(ctx,o,i,2031)));

log("## T9 Calgary blanket-rezoning repeal (passed 2026-04-08)");
try{log("  availability "+JSON.stringify(E.mayorAvailability(ctx,"4806016")));let c=E.initState(ctx,{role:"mayor",muni:"4806016"});E.runTo(ctx,c,2030);log("  m_starts "+JSON.stringify(E.mayorIndicator(ctx,c,"m_starts",2030)))}catch(e){log("  ERR "+e.message)}
if (process.env.BILLS_OUT) fs.writeFileSync(process.env.BILLS_OUT,out.join("\n"));
