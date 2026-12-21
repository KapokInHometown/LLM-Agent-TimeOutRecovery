const $ = id => document.getElementById(id);
const labels = ['plain','typed','bounded'], colors = ['#b54424','#673596','#00766d'];
const defaults = {units:'loss',rooms:'both',query:1,penalty:0};
const state = {...defaults};
let zh = new URLSearchParams(location.search).get('lang') === 'zh';
const say = (en,cn) => zh ? cn : en;
const pct = n => (n*100).toFixed(1).replace(/\.0$/,'') + '%';
const nameOf = key => say({plain:'Plain',typed:'Typed',bounded:'Bounded'}[key],
                             {plain:'直接重试',typed:'分类反馈',bounded:'有界修复'}[key]);
const lineTypes = ['','7 6',''];
const mark = (i,x,y,r=5) => i===0 ? '<rect x="'+(x-r)+'" y="'+(y-r)+'" width="'+(r*2)+'" height="'+(r*2)+'" rx="1"/>'
  : i===1 ? '<path d="M'+x+' '+(y-r-1)+'l'+(r+1)+' '+(r+1)+' -'+(r+1)+' '+(r+1)+' -'+(r+1)+' -'+(r+1)+'Z"/>'
  : '<circle cx="'+x+'" cy="'+y+'" r="'+r+'"/>';
function group(key,title,buttons) {
  const root = $(key);
  root.innerHTML = '<legend>'+title+'</legend><div class="group"></div>';
  buttons.forEach(([value,label])=>{
    const b = document.createElement('button');
    b.textContent = label;
    b.setAttribute('aria-pressed',state[key]===value);
    b.addEventListener('click',()=>{
      state[key] = value;
      root.querySelectorAll('button').forEach(item=>item.setAttribute('aria-pressed',item===b));
      refresh();
    });
    root.lastElementChild.appendChild(b);
  });
}
function controls() {
  document.documentElement.lang = zh ? 'zh-Hans' : 'en';
  $('headline').textContent = say('When is a check worth it?', '什么时候值得先查预约？');
  $('language').textContent = say('中文','English');
  $('reset').textContent = say('Reset','重置');
  $('share').textContent = say('Share of timeouts after a write','超时中已写入的比例');
  $('derivation').textContent = say('How we calculated the curves','曲线怎么算？');
  $('legend').innerHTML = labels.map((key,i)=>'<span><svg aria-hidden="true" width="14" height="14" fill="'+colors[i]+'">'+mark(i,7,7)+'</svg>'+nameOf(key)+'</span>').join('');
  group('units',say('Cost measure','成本口径'),[['loss',say('Tool units','工具成本')],['api',say('Model API','模型费用')]]);
  group('rooms',say('Suitable free rooms','符合要求的空房数'),[['both',say('Half each','各占一半')],['one',say('One','一间')],['many',say('Two','两间')]]);
  group('query',say('Price of one read','每次查询成本'),[0,.25,1,2].map(v=>[v,v]));
  group('penalty',say('Penalty per duplicate episode','每次发生重复预约的损失'),[0,1,9].map(v=>[v,v]));
  $('math').innerHTML = say(
    '<p>Each curve mixes two groups of recorded timeouts. The first group had no write. The second group lost the response after a write. Select the share p of the second group. The remaining share is 1 − p.</p><p>Mix the mean cost and exact success rate separately. Divide the mixed cost by the mixed success rate. This includes spending on failures. A zero success rate gives no defined ratio.</p><p>The boundary compares Bounded Repair and Plain Retry. We solve for an interior change in their ordering. The display uses point estimates. See the report for uncertainty and controls.</p>',
    '<p>每条曲线都用两组实测轨迹推算。设写入后超时占全部超时的 p，写入前超时占 1 − p。</p><p>先用这两个权重分别计算平均成本和正确完成率，再用前者除以后者。失败也会产生成本。成功率为零时，单次成功成本无法计算。</p><p>图中的分界点只比较有界修复和直接重试。求解两条成本曲线在区间内部交换高低的位置。图中显示点估计，置信区间和对照实验见报告。</p>');
  refresh();
}
function refresh() {
  const {rooms,units,query:q,penalty:d} = state, api = units==='api';
  const data = observed[rooms], p = Number($('p').value)/1000;
  const cuts = boundaries(data,q,d,units);
  const value = (policy,share) => point(data[policy],share,q,d,units);
  $('percent').textContent = pct(p);
  $('p').setAttribute('aria-valuetext',pct(p));
  $('metric').textContent = api ? say('API cost per success (µUSD)','每次成功的模型费用（微美元）')
                              : say('Tool cost per success','每次成功的工具成本');
  $('query').disabled = $('penalty').disabled = api;
  $('pricing').textContent = api ? say('One µUSD is one millionth of a US dollar. We charge all tokens on each path at uncached rates. Tool prices are excluded.',
    '1 微美元为百万分之一美元。按每条轨迹完整的输入和输出词元计算，采用未缓存价格，单独核算模型费用。')
    : say('Each booking attempt costs one unit. Reads and duplicate penalties have the prices above. These are scenario assumptions.',
    '每次尝试预约计 1 个单位，查询和重复预约按上面的假设计价。这些单位用于比较不同场景。');
  const label = cuts.length ? cuts.map(pct).join(' / ') : say('None','无交点');
  const left = value('bounded',.5).cost < value('plain',.5).cost ? 'bounded' : 'plain';
  const right = value('bounded',.999).cost < value('plain',.999).cost ? 'bounded' : 'plain';
  const explanation = cuts.length===1 ?
    say(nameOf(right)+' costs less per success above this share. '+nameOf(right==='bounded'?'plain':'bounded')+' costs less below it.',
        '超过这个比例时，'+nameOf(right)+'的单次成功成本更低。低于这个比例时，'+nameOf(right==='bounded'?'plain':'bounded')+'更省。') :
    cuts.length===0 ? say(nameOf(left)+' costs less throughout the interior of this range. The two policies do not switch order.',
      '两条曲线在区间内部没有交换高低。'+nameOf(left)+'在区间内的单次成功成本更低。')
      : say('The two policies switch order at both values.','两种策略在这两处交换成本高低。');
  $('switch').innerHTML = '<strong>'+label+'</strong><span>'+explanation+'</span>';
  $('summary').textContent = say('Projected outcomes at '+pct(p), '写后超时占 '+pct(p)+' 时的推算');
  const n = data.bounded.pre.n;
  $('source').textContent = say('Each strategy has '+n+' measured episodes per timeout type. The slider reweights those observations. It runs no new trials.',
    '每种策略在两类超时下各实测 '+n+' 次。滑块改变两组记录的权重，所有推算都在本机完成。');
  $('cols').innerHTML = '<tr>'+[say('Policy','策略'),say('Exact','成功'),say('Duplicate','重复'),say('Verified','证据充分'),api?'µUSD':say('Units','单位')].map(x=>'<th scope="col">'+x+'</th>').join('')+'</tr>';
  $('values').innerHTML = labels.map((key,i)=>{
    const x = value(key,p);
    const cost = x.cost===null ? say('N/A','不可算') : x.cost.toFixed(api?1:2);
    return '<tr><th scope="row" style="color:'+colors[i]+'">'+nameOf(key)+'</th><td>'+pct(x.success)+'</td><td>'+pct(x.duplicate)+'</td><td>'+pct(x.verified)+'</td><td>'+cost+'</td></tr>';
  }).join('');
  chart(value,cuts,p,api);
}

let plotBounds;
function chart(value,cuts,p,api){
  const svg=$('chart'), w=svg.clientWidth, h=svg.clientHeight;
  if(w<90 || h<80) return;
  svg.setAttribute('viewBox','0 0 '+w+' '+h);
  const small=w<470, x0=small?35:45, x1=w-22, y0=25, y1=h-31;
  plotBounds={x0,x1};
  const topValues=labels.flatMap(k=>[0,.5,.85,1].map(t=>value(k,t).cost)).filter(n=>n!==null);
  // With two rooms, Plain diverges near p=1. The capped view keeps other estimates legible.
  const diverges=labels.some(k=>value(k,1).cost===null);
  const ceiling = diverges ? Math.max(...labels.map(k=>value(k,.5).cost),value('bounded',0).cost)*1.25
                           : Math.max(...topValues)*1.05;
  const floor = Math.min(...topValues);
  const step = api ? (ceiling-floor>550?200:ceiling-floor>240?100:50)
                   : (ceiling-floor>9?4:ceiling-floor>4?2:ceiling-floor>2?1:.5);
  const bottom=Math.max(0,Math.floor(floor/step-.15)*step), top=Math.ceil(ceiling/step)*step;
  const X=t=>x0+(x1-x0)*t, Y=v=>y1-(v-bottom)*(y1-y0)/(top-bottom);
  const text=(x,y,s,anchor='middle',color='#506681')=>'<text x="'+x+'" y="'+y+'" text-anchor="'+anchor+'" font-size="'+(small?11:13)+'" fill="'+color+'">'+s+'</text>';
  const line=(x,y,u,v,c,dash='')=>'<line x1="'+x+'" y1="'+y+'" x2="'+u+'" y2="'+v+'" stroke="'+c+'" stroke-width="1.1" stroke-dasharray="'+dash+'"/>';
  let a='<defs><clipPath id="window"><rect x="'+(x0-1)+'" y="'+(y0-1)+'" width="'+(x1-x0+2)+'" height="'+(y1-y0+3)+'"/></clipPath></defs>';
  if(cuts.length===1) {
    const start=value('bounded',.999).cost < value('plain',.999).cost ? X(cuts[0]) : x0;
    const stop=start===x0?X(cuts[0]):x1;
    a+='<rect x="'+start+'" y="'+y0+'" width="'+(stop-start)+'" height="'+(y1-y0)+'" fill="#edf8f5"/>';
  }
  for(let v=bottom;v<=top+.001;v+=step){
    a+=line(x0,Y(v),x1,Y(v),'#d5e1ee')+text(x0-9,Y(v)+4,v,'end');
  }
  const count=small?4:5;
  for(let j=0;j<=count;j++) a+=text(X(j/count),y1+22,(j/count*100)+'%');
  for(const cut of cuts){
    a+=line(X(cut),y0,X(cut),y1,'#00766d','4 4')+
       text(Math.max(x0+15,Math.min(x1-8,X(cut))),y0-8,pct(cut),'middle','#00766d');
  }
  if(diverges) a+=text(x1,y0-8,say('Plain rises off scale','重试曲线超出范围'),'end','#b54424');
  a+='<g clip-path="url(#window)">';
  for(const i of [0,2,1]){
    const k=labels[i];
    const path=[];
    for(let j=0;j<=300;j++){
      const v=value(k,j/300).cost;
      if(v===null) break;
      path.push((j?'L':'M')+X(j/300).toFixed(2)+' '+Y(v).toFixed(2));
    }
    a+='<path d="'+path.join(' ')+'" fill="none" stroke="'+colors[i]+'" stroke-width="'+(i===1?2.6:3.2)+'" stroke-dasharray="'+lineTypes[i]+'" stroke-linejoin="round"/>';
  }
  a+='</g>'+line(X(p),y0,X(p),y1,'#122d49');
  for(const i of [0,2,1]){
    const v=value(labels[i],p).cost;
    if(v===null || v>top) continue;
    a+='<g stroke="white" stroke-width="1.8" fill="'+colors[i]+'">'+mark(i,X(p),Y(v),i===1?4:6)+'</g>';
  }
  svg.innerHTML=a;
}
function setFromPoint(e){
  if(!plotBounds) return;
  const x=e.clientX-$('chart').getBoundingClientRect().left;
  $('p').value=Math.round((x-plotBounds.x0)*1000/(plotBounds.x1-plotBounds.x0));
  refresh();
}
$('chart').addEventListener('pointerdown',e=>{$('chart').setPointerCapture(e.pointerId);setFromPoint(e)});
$('chart').addEventListener('pointermove',e=>{if($('chart').hasPointerCapture(e.pointerId)) setFromPoint(e)});
$('p').addEventListener('input',refresh);
$('language').addEventListener('click',()=>{zh=!zh;controls()});
$('reset').addEventListener('click',()=>{Object.assign(state,defaults);$('p').value=500;controls()});
controls();
new ResizeObserver(refresh).observe($('chart'));
