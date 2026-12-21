// Optional Node.js cross-check of the browser calculations against the archived CSVs.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = file => fs.readFileSync(path.join(__dirname,file),'utf8');
const data = JSON.parse(read('index.html').match(/const observed = (.*);/)[1]);
const {point,boundaries} = vm.runInNewContext(read('engine.js')+'\n;({point,boundaries})');
function readCSV(file) {
  // These numerical CSVs have no quoted strings or embedded commas.
  const [head,...rows] = read('../results/'+file+'.csv').trim().split('\n');
  const keys = head.split(',');
  return rows.map(line=>{
    const fields = line.split(',');
    assert.equal(fields.length,keys.length);
    return Object.fromEntries(keys.map((name,i)=>[name,fields[i]]));
  });
}
let checks=0;
function close(actual,expected) {
  checks++;
  if(expected==='N/A') assert.equal(actual,null);
  else assert.ok(actual!==null && Math.abs(actual-Number(expected))<1e-8,
                 'Observed '+actual+' instead of '+expected);
}
for(const file of ['mixture','mixture_by_inventory']) {
  for(const r of readCSV(file)) {
    const info = data[r.inventory||'both'][r.policy];
    if(!info) continue;
    const y=point(info,+r.p,1,0,'loss');
    for(const k of ['success','duplicate','verified']) close(y[k],r[k+'_rate']);
    close(y.cost,r.tools_per_success);
    const dollars=point(info,+r.p,1,0,'api').cost;
    close(dollars===null?null:dollars/1e6,r.usd_per_success);
  }
}
for (const r of readCSV('sensitivity')){
  if (!data.both[r.policy]) continue;
  const y=point(data.both[r.policy],+r.p,+r.query_price,+r.duplicate_penalty,'loss');
  close(y.cost,r.loss_per_success);
  close(y.loss,r.loss_per_task);
}
for (const file of ['sensitivity_crossings','crossings','crossings_by_inventory']){
  for(const r of readCSV(file)){
    if(r.left!=='bounded'||r.right!=='plain') continue;
    const roots=boundaries(data[r.inventory||'both'],Number(r.query_price??1),Number(r.duplicate_penalty??0),
                           r.metric==='usd_per_success'?'api':'loss');
    assert.ok(roots.length<2);
    close(roots[0]??null,r.p);
  }
}
console.log(checks+' comparisons of interactive estimates with the analysis tables passed.');
