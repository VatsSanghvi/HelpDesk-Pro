// Captures every screen the video uses, from the running app (seeded demo data).
// Every position the video frames is written to shots/boxes.json, which render.js injects into comp.html.
const { chromium } = require('playwright'); const B='http://localhost:8000';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function login(b,e){const ctx=await b.newContext({viewport:{width:1600,height:900},deviceScaleFactor:2});const p=await ctx.newPage();
 await p.goto(B+'/login/',{waitUntil:'networkidle'});await p.fill('input[name=username]',e);await p.fill('input[name=password]','VFS@2026Secure');
 await Promise.all([p.waitForNavigation(),p.locator('form:has(input[name=password]) [type=submit]').click()]);return p;}
async function full(p,u,n){await p.goto(B+u,{waitUntil:'networkidle'});await p.evaluate(()=>document.fonts.ready);await sleep(1600);await p.screenshot({path:`shots/${n}.png`,fullPage:true});await boxes(p,n);console.log(n,p.url());}
const BOX={};
// positions (css px, page coordinates) of the elements the camera frames
async function boxes(p,n){BOX[n]=await p.evaluate(()=>{const r=e=>{if(!e)return null;const b=e.getBoundingClientRect();return [Math.round(b.left+scrollX),Math.round(b.top+scrollY),Math.round(b.right+scrollX),Math.round(b.bottom+scrollY)];};
 const q=s=>r(document.querySelector(s)); const rowOf=t=>{const a=[...document.querySelectorAll('tr')].find(x=>x.textContent.includes(t));return r(a);};
 const th=t=>{const a=[...document.querySelectorAll('th')].find(x=>x.textContent.trim().startsWith(t));return r(a);};
 const panel=t=>{const h=[...document.querySelectorAll('h2,h3,.panel-title,.panel h2')].find(x=>x.textContent.trim().startsWith(t));return h?r(h.closest('section,.panel,article,div.panel')||h):null;};
 const btn=t=>{const a=[...document.querySelectorAll('button,a.btn')].find(x=>x.textContent.trim().startsWith(t));return r(a);};
 return {h1:q('h1'),alert:q('.alert, .messages, [role=alert]'),row33:rowOf('TKT000033'),row32:rowOf('TKT000032'),slaHead:th('SLA')||th('Time against'),
  title:q('input[name=title]'),desc:q('textarea[name=problem_descp]'),cat:q('select[name=category]'),prio:q('select[name=priority]'),assignee:q('select[name=assigned_to]'),
  submit:btn('Raise ticket'),approve:btn('Approve and assign'),csv:btn('CSV'),excel:btn('Excel'),transferBtn:btn('Transfer ticket'),
  emailFact:r([...document.querySelectorAll('dd')].find(x=>x.textContent.includes('raised by email'))),
  viewerRow:q('.progress-row'),transferForm:q('form.form'),
  commits:panel('What each priority'),workload:panel('Team workload'),triage:panel('Waiting for triage'),openPanel:panel('Open tickets'),charts:panel('Ticket volume'),
  figures:q('.figures, .figures-row, dl.figures'),docH:document.documentElement.scrollHeight};});}
(async()=>{const b=await chromium.launch();
 // 1 · employee raises a ticket (typed, frame by frame)
 const v=await login(b,'james.wilson@vatsfinancial.com'); await v.setViewportSize({width:1600,height:1200});
 await v.goto(B+'/ticket_create/',{waitUntil:'networkidle'}); await v.evaluate(()=>document.fonts.ready); await sleep(1200);
 let i=0; const snap=async()=>{await sleep(110);await v.screenshot({path:`shots/type/${String(i++).padStart(3,'0')}.png`});};
 await boxes(v,'create'); await snap();
 await v.selectOption('select[name=category]','1'); await sleep(1200); await snap();
 const sub=await v.$eval('select[name=subcategory]',s=>{const o=[...s.options].find(o=>/Laptop/.test(o.text));return o&&o.value;}); await v.selectOption('select[name=subcategory]',sub); await sleep(800); await snap();
 const title='Laptop won\'t start after last night\'s update'; await v.click('input[name=title]');
 for(let k=3;k<=title.length+2;k+=3){await v.fill('input[name=title]',title.slice(0,k)); await snap();}
 const desc='Black screen after the Windows update. Power light is on, but it never reaches the login screen.'; await v.click('textarea[name=problem_descp]');
 for(let k=7;k<=desc.length+6;k+=7){await v.fill('textarea[name=problem_descp]',desc.slice(0,k)); await snap();}
 const submit=v.locator('form:has(textarea[name=problem_descp]) button[type=submit]'); await submit.hover(); await snap();
 console.log('type frames',i);
 await Promise.all([v.waitForNavigation(),submit.click()]); await sleep(1500); await v.setViewportSize({width:1600,height:900}); await sleep(500); await v.screenshot({path:'shots/after_submit.png'}); await boxes(v,'after_submit'); console.log('after submit',v.url());
 // 2 · admin triages it
 const a=await login(b,'admin@vatsfinancial.com'); await a.setViewportSize({width:1600,height:1200}); // the approve form is taller than 900px
 await a.goto(B+'/ticket_list/Pending',{waitUntil:'networkidle'});
 const tid=await a.$$eval('a[href*="ticket_detail"]',(as,t)=>{const x=as.find(a=>a.textContent.includes(t));return x&&x.getAttribute('href').split('/').pop();},"Laptop won't start"); console.log('new ticket id',tid);
 await a.goto(B+'/ticket_approve/'+tid,{waitUntil:'networkidle'}); await a.evaluate(()=>document.fonts.ready); await sleep(1200);
 let j=0; const tsnap=async()=>{await sleep(150);await a.screenshot({path:`shots/triage/${j++}.png`});};
 await boxes(a,'triage'); await tsnap();
 await a.selectOption('select[name=priority]','High'); await tsnap();
 await a.selectOption('select[name=assigned_to]','4'); await tsnap();
 const ap=a.locator('form:has(select[name=priority]) button[type=submit]'); await ap.hover(); await tsnap();
 await Promise.all([a.waitForNavigation(),ap.click()]); await sleep(1500); await a.evaluate(()=>document.fonts.ready); await sleep(1200);
 await a.screenshot({path:'shots/triaged.png',fullPage:true}); await boxes(a,'triaged'); console.log('triaged',a.url()); await a.setViewportSize({width:1600,height:900});
 // 3 · the board, dashboard and the rest
 await full(a,'/ticket_list/','tickets'); await full(a,'/','dashboard'); await full(a,'/inbox/','inbox');
 await full(a,'/user_list/','users'); await full(a,'/ticket_transfer/7','transfer'); await full(a,'/ticket_detail/7','detail7');
 await full(a,'/ticket_detail/32','email_ticket');
 await full(v,'/','viewer_dash');
 require('fs').writeFileSync('shots/boxes.json',JSON.stringify(BOX,null,1)); await b.close();})();
