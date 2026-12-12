'use strict';
const $ = selector => document.querySelector(selector);
const icons = {
  plus:'M12 5v14M5 12h14', menu:'M3 5h18M3 12h18M3 19h18',
  stack:'m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5',
  inbox:'M3 13 6 4h12l3 9v7H3zM3 13h5l2 3h4l2-3h5',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  chart:'M3 3v18h18M8 16v-5M13 16V6M18 16V9',
  db:'M20 6c0 4-16 4-16 0s16-4 16 0v12c0 4-16 4-16 0V6M4 12c0 4 16 4 16 0',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  up:'M12 20V4M5 11l7-7 7 7', right:'m9 6 6 6-6 6',
  list:'M4 6h1M9 6h11M4 12h1M9 12h11M4 18h1M9 18h11'
};
function el(tag, className='', text=''){
  const item = document.createElement(tag);
  if (className) item.className=className;
  if (text !== '') item.textContent=String(text);
  return item;
}
function icon(name){
  const frame = el('i');
  const ns='http://www.w3.org/2000/svg', shape=document.createElementNS(ns,'svg');
  for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',
    'stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'})){
    shape.setAttribute(k,v);
  }
  const path=document.createElementNS(ns,'path');
  path.setAttribute('d',icons[name]);
  shape.append(path); frame.append(shape); return frame;
}
document.querySelectorAll('[data-icon]').forEach(i=>i.replaceWith(icon(i.dataset.icon)));
const chat=$('#chat'), input=$('#question'), feed=$('#feed');
let memory={}, historyRows=[], working=false;
const sample='列出超时工单，按优先级排序';
const suggestions=[sample,'统计近 7 天工单','WiFi 掉线怎么处理？'];
function chips(list){
  $('#suggestions').replaceChildren(...list.map(q=>{
    const a=el('button','chip',q); a.dataset.q=q; return a;
  }));
}
function ticketList(r){
  const box=el('div','box'), title=el('div','boxhead'), h=el('div','row head');
  const filters=Object.values(r.filters).filter(x=>x && x!=='全部' && typeof x==='string');
  title.append(icon('list'),el('span','',(filters.join(' · ') || '全部')+'工单'),
    el('small','', (r.filters.days?'近 '+r.filters.days+' 天 · ':'')+r.rows.length+' 条'));
  ['工单号','工单主题','级别','负责团队','时限状态',''].forEach(t=>h.append(el('span','',t)));
  box.append(title,h);
  r.rows.forEach(t=>{
    const row=el('button','row');
    row.dataset.q=t.id+' 怎么处理？';
    const timing=t.status==='已解决'?'已解决':t.overdue_hours?'超时 '+t.overdue_hours+'h':'剩余 '+(t.sla_hours-t.age_hours)+'h';
    row.append(el('code','',t.id),el('span','title',t.title),el('b','level '+t.priority,t.priority),
      el('span','',t.team),el('span',t.overdue_hours?'late':'good',timing),icon('right'));
    box.append(row);
  });
  return box;
}
function detail(t){
  const box=el('div','box ticket');
  box.append(el('code','',t.id+'  '),el('b','level '+t.priority,t.priority),
    el('h3','',t.title),el('p','',t.description),
    el('small','',[t.status,t.team,'已创建 '+t.age_hours+' 小时','时限 '+t.sla_hours+' 小时'].join('  ·  ')));
  return box;
}
function report(s){
  const box=el('div','box report');
  for(const [k,v] of [['符合条件',s.total],['待跟进',s.open],['已超时',s.overdue],['解决率',s.resolution_rate===null?'—':s.resolution_rate+'%']]){
    const col=el('div');
    col.append(el('small','',k),el('b',k==='已超时'?'late':'',v)); box.append(col);
  }
  const bars=el('div','bars');
  for(const [k,v] of Object.entries(s.categories)){
    const bar=el('progress');bar.max=Math.max(...Object.values(s.categories));bar.value=v;
    bar.setAttribute('aria-label',k+' '+v+' 条');
    bars.append(el('span','',k),bar,el('span','',v));
  }
  box.append(bars);return box;
}
function guide(a){
  const box=el('div','box guide'), ol=el('ol');
  box.append(el('small','','知识库  /  '+a.id+'  ·  BM25 得分 '+a.score),el('h3','',a.title));
  a.steps.forEach(s=>ol.append(el('li','',s))); box.append(ol);return box;
}
function draft(text){
  const box=el('div','box draft'), copy=el('button','','复制草稿');
  copy.onclick=async()=>{
    try {await navigator.clipboard.writeText(text); copy.textContent='已复制';}
    catch {copy.textContent='请选中文字复制';}
  };
  box.append(copy,el('strong','','回复草稿 · 未发送'),el('p','',text));return box;
}
function trace(steps){
  const d=el('details');
  d.append(el('summary','','查看工具调用 · '+steps.length+' 步'));
  steps.forEach((s,i)=>{
    const div=el('div','trace');
    div.append(el('strong','',(i+1)+'  '+s.title+'  ·  '+s.tool),el('code','',JSON.stringify(s.args)),
      el('p',s.ok?'':'late',s.summary+'  ·  '+s.ms+' ms'));
    d.append(div);
  });
  return d;
}
function render(body,r,isSample){
  const author=el('div','author','TicketPilot');
  author.append(el('small','',isSample?'本地示例':r.mode==='local'?'本地规则':'大模型调用'));
  body.replaceChildren(author);
  if(r.notice) body.append(el('div','warn',r.notice));
  body.append(el('p','answer',r.answer));
  if(r.rows.length) body.append(ticketList(r));
  if(r.ticket) body.append(detail(r.ticket));
  if(r.stats) body.append(report(r.stats));
  if(r.draft) body.append(draft(r.draft));
  r.articles.forEach(a=>body.append(guide(a)));
  if(r.trace.length) body.append(trace(r.trace));
  if(r.ticket && r.ticket.status!=='已解决'){
    chips([r.draft?'再查超时工单':'生成回复草稿',r.articles.length?'查看这条工单详情':'这条怎么处理？','统计近 7 天工单']);
  } else if(r.rows.length){
    chips(['第一条怎么处理？','给第一条生成回复草稿','统计近 7 天工单']);
  } else chips(suggestions);
}
async function send(question,local=false){
  const q=question.trim();
  if(!q || working) return;
  working=true; $('#send').disabled=true; $('#reset').disabled=true;
  document.body.classList.remove('show');
  const pair=el('div','pair'), agent=el('div','agent'), avatar=el('div','avatar'), img=el('img');
  img.src='/mark.svg';img.width=32;img.alt='';
  const content=el('div','content','正在查询…');
  avatar.append(img);agent.append(avatar,content);
  pair.append(el('div','user',q),agent);chat.append(pair);
  feed.scrollTop=feed.scrollHeight;
  try {
    const response=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({question:q,memory,local})});
    const r=await response.json();
    if(!response.ok) throw new Error(r.error);
    render(content,r,local);memory=r.memory;historyRows.push({q,r});
  } catch(err) {
    content.replaceChildren(el('div','warn','查询失败，请检查本地服务。'+err.message));
    chips([q,...suggestions.slice(0,2)]);
  } finally {
    working=false;$('#send').disabled=false;$('#reset').disabled=false;
    pair.scrollIntoView({block:'start'});$('#export').disabled=!historyRows.length;
  }
}
document.addEventListener('click',event=>{
  const button=event.target.closest('button[data-q]');
  if(button) send(button.dataset.q);
});
$('#ask').onsubmit=e=>{e.preventDefault();if(!working && input.value.trim()){send(input.value);input.value='';}};
input.onkeydown=e=>{
  if(e.key==='Enter' && !e.shiftKey && !e.isComposing){e.preventDefault();$('#ask').requestSubmit();}
};
$('#reset').onclick=()=>{
  document.body.classList.remove('show');memory={};historyRows=[];chat.replaceChildren();
  $('#export').disabled=true;input.value='';input.focus();chips(suggestions);
  chat.append(el('div','answer','已新建对话。输入工单编号、描述故障，或使用下面的示例问题。'));
};
$('#menu').onclick=()=>document.body.classList.toggle('show');
$('#veil').onclick=()=>document.body.classList.remove('show');
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.body.classList.remove('show');});
function transcript(rows){
  const lines=['TicketPilot · 模拟工单对话记录','仅供演示，草稿均未发送。'];
  for(const {q,r} of rows){
    lines.push('','提问  '+q,'回答  '+r.answer,'运行模式  '+r.mode);
    if(r.notice) lines.push(r.notice);
    for(const t of [...r.rows,...(r.ticket?[r.ticket]:[])])
      lines.push([t.id,t.title,t.priority,t.status,t.team,'超时 '+t.overdue_hours+'h'].join(' | '));
    if(r.stats) lines.push('统计  '+JSON.stringify(r.stats));
    for(const a of r.articles) lines.push(a.id+' '+a.title,...a.steps);
    if(r.draft) lines.push('草稿  '+r.draft);
    lines.push('工具  '+r.trace.map(s=>s.tool).join(' → '));
  }
  return lines.join('\n');
}
$('#export').onclick=()=>{
  const url=URL.createObjectURL(new Blob(['\ufeff',transcript(historyRows)],{type:'text/plain;charset=utf-8'}));
  const a=el('a');a.href=url;a.download='TicketPilot.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
async function init(){
  $('#export').disabled=true;chips(suggestions);
  try{
    const res=await fetch('/api/overview'), data=await res.json();
    if(!res.ok) throw new Error(data.error);
    for(const key of ['total','open','overdue']) $('#'+key).textContent=data[key];
    if(data.model){
      $('#mode').textContent='模型模式';
      $('#note').textContent='提问和查询结果将发往已配置的模型服务 · 请勿输入隐私信息';
    }
    $('#sample').textContent=data.total+' 条模拟工单 · '+data.kb_count+' 篇知识';
    for(const t of data.recent){
      const b=el('button',t.priority.toLowerCase());
      b.append(el('small','',t.id+' · '+t.priority),document.createTextNode(t.title));
      b.dataset.q=t.id+' 怎么处理？'; $('#recent').append(b);
    }
    if(!working && !chat.children.length) await send(sample,true);
  }catch{
    chat.append(el('div','warn','无法加载工单，请启动本地服务再刷新。'));
  }
}
init();
