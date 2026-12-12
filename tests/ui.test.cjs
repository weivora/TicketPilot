// Unit tests use synthetic API responses and never start or control a browser.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { join } = require('node:path');
const { JSDOM } = require('jsdom');
const file = path => fs.readFileSync(join(__dirname, '..', 'web', path), 'utf8');
const next = () => new Promise(resolve => setImmediate(resolve));
const ticket = {id:'WO-1024', title:'教学楼无线网频繁掉线', description:'多台设备掉线', team:'网络组',
  status:'处理中', priority:'P1', age_hours:6, overdue_hours:4, sla_hours:2};
const article = {id:'KB-01', title:'无线网络', steps:['检查覆盖范围'], score:9.5};
const overview = {recent:[ticket],total:24,open:8,overdue:4,kb_count:9,model:false};
const listing = {answer:'找到 1 条。',rows:[ticket],articles:[],trace:[],filters:{status:'超时'},
  memory:{ids:[ticket.id]},mode:'local'};
async function setup(){
  const dom=new JSDOM(file('index.html'),{runScripts:'outside-only'});
  const win=dom.window;
  win.HTMLElement.prototype.scrollIntoView=()=>{};
  const requests=[], replies=[listing];
  win.fetch=async(path,opts)=>{
    if(opts) requests.push(JSON.parse(opts.body));
    return {ok:true,json:async()=>opts?replies.shift():overview};
  };
  win.eval(file('app.js'));
  await next();
  return {win,requests,replies,$:s=>win.document.querySelector(s)};
}
test('sample, follow-up, sources, draft and session reset', async t=>{
  const {win,requests,replies,$}=await setup();
  t.after(()=>win.close());
  assert.equal($('#total').textContent,'24');
  assert.equal(requests[0].local,true);
  assert.match($('.row code').textContent,/WO-1024/);
  const detail={...listing, rows:[], ticket, articles:[article], memory:{focus:ticket.id},
    trace:[{tool:'search_kb',title:'检索知识库',args:{query:'掉线'},summary:'KB-01',ok:true,ms:1}]};
  replies.push(detail);
  $('.chip').click();
  await next();
  assert.deepEqual(requests[1].memory,listing.memory);
  assert.match($('.guide').textContent,/KB-01/);
  assert.match($('.trace').textContent,/search_kb/);
  replies.push({...detail,draft:'回复内容'});
  $('.chip').click();
  await next();
  assert.match($('.draft').textContent,/回复内容/);
  assert.equal(requests[2].memory.focus,ticket.id);
  assert.equal($('#export').disabled,false);
  $('#reset').click();
  assert.equal($('.draft'),null);
  assert.equal($('#export').disabled,true);
  replies.push(listing);
  $('.chip').click();
  await next();
  assert.deepEqual(requests[3].memory,{});
});
test('typed question, literal rendering, chart and fallback notice',async t=>{
  const {win,requests,replies,$}=await setup();
  t.after(()=>win.close());
  replies.push({...listing,answer:'<b>不可执行</b>',notice:'已回退',rows:[],stats:{
    total:18,open:8,overdue:4,resolution_rate:55.6,categories:{网络:5,打印:3}}});
  $('#question').value='统计近七天';
  $('#send').click();
  await next();
  assert.equal(requests[1].question,'统计近七天');
  assert.equal($('.answer b'),null);
  assert.match($('#chat').textContent,/<b>不可执行/);
  assert.equal($('.warn').textContent,'已回退');
  assert.match($('.report').textContent,/55.6%/);
  assert.equal($('progress').value,5);
});
