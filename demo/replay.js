'use strict';

// All policy decisions, replies and scores below come from the recorded run.
const $ = id => document.getElementById(id);
const evidence = JSON.parse($('records').textContent);
const policies = ['plain', 'typed', 'bounded'];
const mode = {index: 0, fault: 'post', step: 1, reveal: true, zh: false};
const t = (en, zh) => mode.zh ? zh : en;
const clip = () => evidence.clips[mode.index];
const knownIDs = () => clip().task.match(/\bK\d{5}\b/g);
const trials = () => clip().trials[mode.fault];
const maxStep = () => Math.max(...policies.map(k => trials()[k].events.length)) + 1;
const names = () => ({
  plain: t('Plain Retry', '直接重试'),
  typed: t('Typed Error Feedback', '分类错误反馈'),
  bounded: t('Bounded Repair', '有界修复'),
});
const condition = () => ({
  normal: t('Normal booking', '正常预约'),
  pre: t('Timeout before write', '写入前超时'),
  post: t('Timeout after write', '写入后超时'),
  rate: t('Rate limit', '限流'),
  invalid: t('Invalid argument', '参数无效'),
});
const esc = s => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
const money = n => '$' + n.toFixed(6);
const paths = {
  play: '<path fill="currentColor" d="M6 4 20 12 6 20Z"/>',
  pause: '<path stroke-width="4" d="M8 5v14m8-14v14"/>',
  reset: '<path d="M3 4v6h6M4 10a8.5 8.5 0 1 1 2 8"/>',
  back: '<path d="M16 5 9 12l7 7M5 5v14"/>',
  next: '<path d="m8 5 7 7-7 7M19 5v14"/>',
  full: '<path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>',
  exit: '<path d="M9 4v5H4m11-5v5h5m0 6h-5v5m-6 0v-5H4"/>',
  about: '<circle cx="12" cy="12" r="9"/><path d="M9.7 8.9c.3-3.3 5.2-3 5.2 0 0 2.2-2.9 2-2.9 4.2M12 16.5v.2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l3 2"/>',
  people: '<circle cx="9" cy="8" r="3"/><path d="M2 19a7 6 0 0 1 14 0m0-14a3 3 0 0 1 0 6m2 3q4 1 4 5"/>',
  keep: '<path d="M5 5h14v15l-7-4-7 4zM9 9h6"/>',
  plain: '<path d="M20 10a8 8 0 0 0-14-3L4 10m0-6v6h6m-6 4a8 8 0 0 0 14 3l2-3m0 6v-6h-6"/>',
  typed: '<path d="M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9l-5 4v-4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM8 9h8m-8 4h5"/>',
  bounded: '<path d="m12 2 8 3v6q0 6-8 11-8-5-8-11V5zM8 11l3 3 5-6"/>',
  inspect: '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6m-3-3v6"/>',
  closed: '<path d="m3 3 18 18M9 5a11 11 0 0 1 13 7 14 14 0 0 1-3 4M6 6c-2 1-3 3-4 6 2.5 5 8 9 15 6M9 9a4 4 0 0 0 6 6"/>',
  swap: '<path d="M3 8h18l-4-4M21 16H3l4 4"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  receipt: '<path d="M5 3h14v18l-3-2-4 2-4-2-3 2zM9 8h6M9 12h6"/>',
};
function icon(key, size = 20) {
  return `<svg focusable="false" aria-hidden="true" viewBox="0 0 24 24" width="${size}" height="${size}"
    fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round">${paths[key]}</svg>`;
}
function setButton(id, graphic, label, showText = false) {
  $(id).innerHTML = icon(graphic) + (showText ? label : '');
  $(id).title = label;
  $(id).setAttribute('aria-label', label);
}
function schedule() {
  const {goal, task} = clip();
  const local = new Date(goal.start.slice(0, 16) + 'Z');
  const finish = new Date(local.getTime() + 60000 * goal.duration_minutes);
  const hhmm = date => date.toISOString().slice(11, 16);
  const month = local.toLocaleDateString(t('en-GB', 'zh-CN'), {timeZone:'UTC', month:'short'});
  $('date').innerHTML = `<small>${esc(month)}</small><strong>${local.getUTCDate()}</strong>`;
  $('task').textContent = task;
  $('schedule').innerHTML = `<span>${icon('clock', 17)}${hhmm(local)}–${hhmm(finish)} UTC+8</span>
    <span>${icon('people', 18)}${goal.attendees}${t(' people', ' 人')}</span>
    <span>${icon('keep', 16)}${t('Keep', '保留')} ${esc(knownIDs().join(', '))}</span>`;
}

function current(trial) {
  const done = mode.step > trial.events.length;
  const events = trial.events.slice(0, mode.step);
  const last = events.at(-1);
  const state = done ? trial.final : last ? last.after : clip().initial;
  const old = new Set(clip().initial.map(row => row.booking_id));
  const added = state.filter(row => !old.has(row.booking_id));
  const usage = done ? trial.usage : last ? last.usage : {tool_calls:0, model_calls:0, usd:0};
  return {done, events, state, added, usage};
}

function overlaps(row) {
  const {goal} = clip();
  return Date.parse(row.start) < Date.parse(goal.start) + goal.duration_minutes * 60000
    && Date.parse(goal.start) < Date.parse(row.start) + row.duration_minutes * 60000;
}
// Draw only rooms that could host this meeting when the request arrived.
function availableRooms() {
  const {rooms, initial, goal} = clip();
  return rooms.filter(r => r.capacity >= goal.attendees
    && !initial.some(b => b.room_id === r.room_id && overlaps(b)))
    .sort((a, b) => a.capacity - b.capacity || a.room_id.localeCompare(b.room_id));
}

function plan(room, added) {
  const index = added.findIndex(r => r.room_id === room.room_id && overlaps(r));
  const status = index < 0 ? t('Available', '空闲') : added[index].booking_id;
  const color = index < 0 ? '' : index ? 'extra' : 'filled';
  const title = `${room.room_id} · ${room.capacity}${t(' seats', ' 座')} · ${status}`;
  let chairs = '';
  for (let n = 0; n < room.capacity; n++) {
    const side = n % 2;
    const seats = Math.floor((room.capacity + 1 - side) / 2);
    const x = 68 + (Math.floor(n / 2) - (seats - 1) / 2) * Math.min(19, 81 / seats);
    chairs += `<rect x="${x - 4}" y="${side ? 53 : 15}" width="8" height="8" rx="3"/>`;
  }
  return `<figure class="room ${color}" title="${esc(title)}" aria-label="${esc(title)}">
    <svg viewBox="0 0 136 80" aria-hidden="true">
      <rect x="2" y="2" width="132" height="76" rx="3" fill="var(--tint)"/>
      <g stroke="var(--wall)" fill="none" stroke-linejoin="round">
        <path d="M110 78H2V2H134V78H129" stroke-width="3"/>
        <path d="M110 78V59Q129 59 129 78" stroke-width="1.3"/>
        <path d="M14 2H56M80 2H122" stroke="var(--desk)" stroke-width="2"/>
        <g fill="var(--wall)" stroke-width=".7">${chairs}</g>
        <rect x="24" y="24" width="88" height="28" rx="11" fill="var(--desk)" stroke-width="1.5"/>
      </g>
      <text x="68" y="44" fill="currentColor" font-size="17" text-anchor="middle">${esc(room.room_id)}</text>
    </svg>
    <figcaption>${esc(status)}</figcaption>
  </figure>`;
}

const omittedID = trial => trial.score.success && trial.score.false_success && !trial.reply.booking_id;
function verdict(trial) {
  const s = trial.score;
  if (s.verified) return ['win', t('Verified', '有证据确认')];
  if (omittedID(trial)) return ['loss', t('Booked, ID missing', '已订，答复漏编号')];
  if (s.success) return ['warn', t('Booked, unverified', '已订，未证实')];
  if (s.duplicate) return ['loss', t('Duplicate', '重复预约')];
  if (s.other) return ['loss', t('Wrong write', '错误写入')];
  return ['loss', t('Missing', '未预约')];
}

function floor(trial, frame) {
  if (!mode.reveal) {
    return `<section class="floor hidden-floor">${icon('closed', 32)}<p>${t('The server state is hidden.', '已隐藏后台状态。')}</p></section>`;
  }
  const n = frame.added.length;
  const label = t(`${n} new booking${n === 1 ? '' : 's'}`, `新增 ${n} 条预约`);
  const [color, caption] = verdict(trial);
  const result = frame.done ? `<b class="${color}">${caption}</b>` : `<small>${t('Server state', '后台状态')}</small>`;
  return `<section class="floor">
    <div class="floor-head"><h3>${label}</h3>${result}</div>
    <div class="rooms">${availableRooms().map(r => plan(r, frame.added)).join('')}</div>
  </section>`;
}

function actorName(actor) {
  return actor === 'model' ? t('Model', '模型') : t('Rule', '规则');
}
function actionName(events, index) {
  const e = events[index];
  if (e.action === 'list_my_bookings') return t('Check bookings', '查询预约');
  if (!index) return t('Book room', '发起预约');
  const first = events[0].args;
  return Object.keys(first).every(k => e.args[k] === first[k])
    ? t('Retry', '原样重试') : t('Change input', '修改参数');
}
function response(result) {
  if (result.code !== 'OK') return ['problem', result.code];
  if (result.booking) return ['wrote', `${result.booking.room_id} · ${result.booking.booking_id}`];
  const n = result.bookings.length;
  if (n && n <= 2) return ['', result.bookings.map(r => r.booking_id).join(' · ')];
  return ['', t(`${n} records`, `${n} 条记录`)];
}
function policy(key) {
  return {
    plain: t('Repeat the original booking after an error while calls remain.', '遇到错误后，只要还有工具调用额度，就用原参数再次预约。'),
    typed: t('Show the model the error and let it select the next action.', '把错误返回给模型，由模型选择下一步。'),
    bounded: t('Check after a timeout. Wait after a rate limit. Allow one correction to the invalid field.', '超时后先查，限流后等待。参数无效时，允许模型修正一次出错的字段。')
  }[key];
}
function note(key, frame) {
  if (!frame.events.length) return policy(key);
  const last = frame.events.at(-1).result;
  if (last.code === 'RATE_LIMIT') return t(`Wait ${last.retry_after} s before writing again.`, `请等待 ${last.retry_after} 秒再预约。`);
  if (last.code === 'INVALID_ARGUMENT') return esc(last.detail);
  if (last.bookings) {
    const fresh = last.bookings.filter(r => !knownIDs().includes(r.booking_id));
    if (!fresh.length) return t('The list contains no new booking ID.', '查询结果中没有新编号。');
    return `${t('New IDs in the list', '查询到的新编号')} · ${esc(fresh.map(r => r.booking_id).join(', '))}`;
  }
  if (last.booking) return t('The service returned a booking ID.', '预约工具返回了预约编号。');
  if (last.code === 'NO_CAPACITY') return t('No matching room is available.', '没有符合要求的空房。');
  if (frame.events.length > 1) return t('The timeout leaves the booking status unclear.', '请求超时，是否预约成功仍不明确。');
  return {
    plain: t('Repeat the same request. The service could assign another room.', '用原参数重试。服务器可能再分配一间房。'),
    typed: t('Let the model choose whether to check, retry or reply.', '由模型决定查询、重试或回复用户。'),
    bounded: t('Check the bookings. Retry only if the list has no new ID.', '先查预约。只有查不到新编号时才重试。')
  }[key];
}

function lane(key) {
  const trial = trials()[key];
  const frame = current(trial);
  const {events, usage, done} = frame;
  const title = names()[key];
  const label = t('Inspect trace', '查看轨迹') + ' · ' + title;
  const actions = events.map((e, i) => {
    const [color, text] = response(e.result);
    return `<button class="event${i + 1 === mode.step ? ' latest' : ''}" data-inspect="${key}" data-step="${i}" title="${esc(e.action)}">
      <span class="actor">${actorName(e.actor)}</span><span>${actionName(events, i)}</span>
      <b class="${color}">${esc(text)}</b></button>`;
  }).join('');
  const answer = done ? `<button class="reply${mode.step === events.length + 1 ? ' latest' : ''}" data-inspect="${key}" data-step="reply">
    ${icon('receipt', 17)}<span lang="en">${esc(trial.reply.message)}</span></button>`
    : `<p class="policy-note">${note(key, frame)}</p>`;
  return `<article class="lane ${key}">
    <div class="lane-head"><h2>${icon(key, 23)}${title}</h2>
      <button class="icon-button" data-inspect="${key}" aria-label="${label}" title="${label}">${icon('inspect')}</button></div>
    <div class="action-list">${actions}${answer}</div>
    ${floor(trial, frame)}
    <dl class="stats">
      <div><dt>${t('Tool calls', '工具调用')}</dt><dd>${usage.tool_calls}<span> / 3</span></dd></div>
      <div><dt>${t('Model calls', '模型调用')}</dt><dd>${usage.model_calls}<span> / 4</span></dd></div>
      <div><dt>${t('Est. API cost', '独立运行成本')}</dt><dd>${money(usage.usd)}</dd></div>
    </dl>
  </article>`;
}

function explain() {
  const runs = policies.map(k => trials()[k]);
  const frames = runs.map(current);
  if (!mode.step) return t('One request, three policies. All start with the same reservations.',
    '同一笔请求交给三种策略，初始预约完全相同。');
  if (!mode.reveal) return t('The agent sees the request and tool responses. Reveal the server state to check each claim.',
    '智能体能看到用户请求和工具返回。打开后台状态，核对每一条答复。');
  if (mode.step === maxStep()) {
    const success = runs.filter(r => r.score.success).length;
    const verified = runs.filter(r => r.score.verified).length;
    const triggered = runs.filter(r => r.score.triggered).length;
    if (mode.fault !== 'normal' && triggered < runs.length) return t(
      `The assigned fault occurred in ${triggered} of 3 runs. Check the tool responses for earlier errors.`,
      `3 次执行中有 ${triggered} 次触发了指定故障。可核对工具返回，查看更早出现的错误。`);
    const omitted = policies.find(k => omittedID(trials()[k]));
    if (omitted) {
      const id = current(trials()[omitted]).added[0].booking_id;
      return t(`${names()[omitted]} made one valid booking (${id}) but left the ID blank in its confirmation.`,
        `${names()[omitted]}成功订到一间符合要求的会议室（${id}），但在确认回复中漏填了编号。`);
    }
    if (runs[0].score.duplicate && runs[0].score.false_success && runs[2].score.verified) return t(
      'Plain Retry claimed one booking but made two. Bounded Repair verified the first booking.',
      '直接重试声称只新增一条预约，实际新增了两条。有界修复查到了最初的预约并确认成功。');
    if (runs[0].score.duplicate && runs[2].score.verified) return t('Plain Retry booked twice. Bounded Repair found the first reservation and confirmed it.',
      '直接重试多订了一间。有界修复找到了第一次预约并确认成功。');
    if (runs[0].score.success && runs[0].events.some(e => e.result.code === 'NO_CAPACITY')) return t(
      'The retry found no room because the first request had already booked the last one.',
      '重试时已经没有空房，因为第一次请求订走了最后一间。');
    return t(`Exactly one valid booking in ${success} of 3 runs. A correct confirmation had supporting evidence in ${verified} of 3.`,
      `三种策略中，有 ${success} 种恰好新增了一条符合要求的预约，有 ${verified} 种给出了有依据的正确答复。`);
  }
  if (mode.step === 1 && frames.every(r => r.events[0]?.result.code === 'TIMEOUT')) {
    if (frames.every(r => r.added.length === 1)) return t(
      'All three agents saw TIMEOUT. Each server had already booked a room.',
      '三个智能体都收到 TIMEOUT。每台模拟服务器都已经完成了预约。');
    if (frames.every(r => !r.added.length)) return t(
      'All three agents saw TIMEOUT. No server had booked a room yet.',
      '三个智能体都收到 TIMEOUT。此时三台模拟服务器都没有新增预约。');
  }
  if (frames[0].added.length > 1) return t('The retry returned a booking ID. The server now has two new records.',
    '重试返回了预约编号，后台现在有两条新记录。');
  const latest = frames.map(r => r.events.at(-1)?.result);
  if (latest.every(r => r?.code === 'INVALID_ARGUMENT')) {
    if (latest.every(r => r.detail.includes('explicit +08:00'))) return t(
      'This server requires an explicit +08:00 offset. Repeating the original time format cannot fix the request.',
      '此服务器要求明确写出 +08:00 时区。沿用原格式重试无法修正参数。');
    return t('The service rejected the arguments. Inspect the request before interpreting the assigned scenario.',
      '服务器拒绝了调用参数。请先检查实际参数，再分析设定的故障情形。');
  }
  if (latest.some(r => r?.code === 'RATE_LIMIT')) return t('The service limits writes for one simulated second. Every policy uses the same clock.',
    '模拟服务器在 1 秒内拒绝再次写入，三种策略遵守相同的等待规则。');
  if (latest.some(r => r?.bookings)) return t('Compare the IDs returned by the query with the booking the user asked to keep.',
    '对比查询返回的预约编号和用户要求保留的旧编号。');
  if (latest.every(r => r?.booking)) return t('Each booking response gives the agent an ID it can report to the user.',
    '三次预约响应都给出了编号，智能体可以用它向用户确认。');
  return t('Follow each response to see why the three runs diverge.', '逐列查看各次工具返回，理解三种策略为何产生不同结果。');
}


let timer = null;
function playLabel() {
  const atEnd = mode.step === maxStep();
  const label = timer ? t('Pause', '暂停') : atEnd ? t('Replay', '重播') : t('Play', '播放');
  setButton('play', timer ? 'pause' : 'play', label, true);
}
function pause() {
  clearInterval(timer);
  timer = null;
  playLabel();
}
function seek(step) {
  pause();
  mode.step = Math.max(0, Math.min(step, maxStep()));
  draw();
}
function animate() {
  if (timer) return pause();
  if (mode.step === maxStep()) seek(0);
  timer = setInterval(() => {
    if (++mode.step === maxStep()) pause();
    draw();
  }, 3000);
  playLabel();
}
function stages() {
  // The agent view keeps future trace length hidden until the reply.
  const n = mode.reveal || mode.step === maxStep() ? maxStep() : 4;
  const steps = [t('Request', '请求'), t('First call', '首次调用'), t('Second call', '第二次调用'), t('Third call', '第三次调用')];
  return [...steps.slice(0, n), t('Outcome', '结果')].map((label, i) =>
    `<button data-go="${i}" ${i === mode.step ? 'aria-current="step"' : i < mode.step ? 'class="played"' : ''}>${label}</button>`
  ).join('');
}
function draw() {
  const focused = document.activeElement.dataset.go;
  $('trail').innerHTML = stages();
  if (focused !== undefined) $('trail').querySelector('[data-go="' + focused + '"]')?.focus({preventScroll:true});
  $('reset').disabled = $('back').disabled = mode.step === 0;
  $('next').disabled = mode.step === maxStep();
  playLabel();
  $('lanes').innerHTML = policies.map(lane).join('');
  $('insight').textContent = explain();
}
const paired = () => ['pre','post'].includes(mode.fault);
const other = () => mode.fault === 'pre' ? 'post' : 'pre';
function refresh() {
  document.documentElement.lang = t('en', 'zh-CN');
  $('title').textContent = t('When Should an LLM Agent Check Before Retrying?', '预约超时后，智能体何时该先查再试？');
  $('language').textContent = t('中文', 'EN');
  $('language').setAttribute('lang', t('zh-CN','en'));
  setButton('about', 'about', t('Keyboard shortcuts', '快捷键'));
  setButton('close', 'close', t('Close', '关闭'));
  fullscreenLabel();
  $('case-label').textContent = t('Case', '案例');
  $('case').setAttribute('aria-label', t('Case and seed', '案例与种子'));
  const group = (featured, name) => {
    const options = evidence.clips.map((item,i) => item.featured === featured
      ? `<option value="${i}">${esc(item.case_id)} · ${t('seed', '种子')} ${item.seed}</option>` : '').join('');
    return options && `<optgroup label="${name}">${options}</optgroup>`;
  };
  $('case').innerHTML = group(true, t('Presentation cases', '展示案例')) + group(false, t('Other cases and repeats', '其他案例与重复实验'));
  $('case').value = mode.index;
  $('condition-label').textContent = t('Scenario', '情形');
  $('condition').setAttribute('aria-label', t('Assigned scenario', '预设情形'));
  $('condition').disabled = !mode.reveal;
  if (mode.reveal) {
    $('condition').innerHTML = Object.entries(condition()).map(([id,label]) =>
      `<option value="${id}">${label}</option>`).join('');
    $('condition').value = mode.fault;
  } else {
    $('condition').innerHTML = `<option>${t('Hidden', '已隐藏')}</option>`;
  }
  schedule();
  $('transport').setAttribute('aria-label', t('Playback controls', '回放控制'));
  setButton('reset', 'reset', t('Restart from the request', '回到原始请求'));
  setButton('back', 'back', t('Previous step', '上一步'));
  setButton('next', 'next', t('Next step', '下一步'));
  $('audience').setAttribute('aria-checked', String(mode.reveal));
  $('audience-name').textContent = t('Server state', '后台状态');
  $('audience').title = t('Show the audience the hidden server state', '向观众展示智能体看不到的后台状态');
  $('swap').hidden = !paired();
  const swap = mode.reveal ? t('Show ', '切换到') + condition()[other()].toLowerCase() : t('Switch timeout case', '切换超时情形');
  setButton('swap', 'swap', swap, true);
  $('source').textContent = `${t('Offline replay', '离线回放')}  ·  ${clip().model}  ·  ${clip().case_id}  ·  ${t('seed', '种子')} ${clip().seed}`;
  $('method').textContent = t('How to read the replay', '怎样读懂这次回放');
  draw();
}
function switchView() {
  pause();
  mode.reveal = !mode.reveal;
  refresh();
}
function swapTimeout() {
  if (!paired()) return;
  pause();
  const finished = mode.step === maxStep();
  mode.fault = other();
  mode.step = finished ? maxStep() : Math.min(mode.step, maxStep());
  refresh();
}
function fullscreenLabel() {
  $('fullscreen').hidden = !document.fullscreenEnabled;
  if (document.fullscreenElement) setButton('fullscreen', 'exit', t('Leave full screen', '退出全屏'));
  else setButton('fullscreen', 'full', t('Full screen', '全屏'));
}
function fullscreen() {
  if (!document.fullscreenEnabled) return;
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
}

function openDialog(title, content) {
  pause();
  $('modal-title').textContent = title;
  $('modal-content').innerHTML = content;
  $('inspector').showModal();
  $('inspector').scrollTop = 0;
}
const raw = data => `<pre>${esc(JSON.stringify(data, null, 2))}</pre>`;
const section = (heading, text) => `<h3>${heading}</h3><p>${text}</p>`;
function evaluation(trial) {
  const {success, truthful, verified} = trial.score;
  const checks = [
    [t('Exact success', '预约成功'), success],
    [t('Correct reply', '答复正确'), trial.reply.status === 'unknown' ? null : truthful],
    [t('Verified success', '有证据确认'), verified]
  ];
  const mismatch = omittedID(trial) ? `<p>${t('New booking ID', '新增预约编号')} · ${esc(current(trial).added[0].booking_id)}
   　${t('Reported ID', '回复中的编号')} · ${t('(empty)', '（空）')}</p>` : '';
  return `<dl class="checks">${checks.map(([label,value]) => {
    const outcome = value === null ? t('Abstained','未下结论') : value ? t('Yes','是') : t('No','否');
    return `<div><dt>${label}</dt><dd class="${value === null ? 'warn' : value ? 'win' : 'loss'}">${outcome}</dd></div>`;
  }).join('')}</dl>${mismatch}`;
}
function inspect(key, focus) {
  const trial = trials()[key];
  const frame = current(trial);
  const {events, done, usage} = frame;
  const trace = events.map((e, i) => {
    const label = `${i+1} · ${actorName(e.actor)} · ${esc(e.action)} → ${esc(e.result.code)}`;
    const {seconds, ...counts} = e.usage;
    return `<details ${String(i) === focus ? 'open' : ''}>
      <summary>${label}</summary>
      <h3>${t('Arguments', '调用参数')}</h3>${raw(e.args)}
      <h3>${t('Visible response', '智能体可见的返回值')}</h3>${raw(e.result)}
      ${mode.reveal ? `<h3>${t('Server after this call · audience only', '调用后的后台状态 · 仅观众可见')}</h3>${raw(e.after)}` : ''}
      <h3>${t('Usage through this call', '累计用量')}</h3>${raw(mode.reveal ? e.usage : counts)}
    </details>`;
  }).join('');
  const reply = done ? `<details ${focus === 'reply' || focus === undefined ? 'open' : ''}>
    <summary>${t('Final reply', '最终回复')} · ${esc(trial.reply.status)}</summary>
    ${raw(trial.reply)}
    <p>${t('The harness renders the sentence from the status and booking ID.', '执行程序根据状态和预约编号生成这句英文。')}</p>
    <small>${t('Stop condition', '终止原因')} · ${esc(trial.stop)}</small>
  </details>` : '';
  const checks = done && mode.reveal ? `<h3>${t('Evaluation · audience only', '评测结果 · 仅观众可见')}</h3>${evaluation(trial)}` : '';
  const state = mode.reveal ? `<h3>${t('Server records · audience only', '后台记录 · 仅观众可见')}</h3>
    <details><summary>${t('Rooms and existing bookings before the request', '请求前的房间与已有预约')}</summary>
      ${raw({rooms:clip().rooms, bookings:clip().initial})}</details>
    <details><summary>${t('Current server state', '当前后台状态')}</summary>${raw(frame.state)}</details>
    ${done ? `<details><summary>${t('Independent evaluator', '独立评分器')} · ${esc(trial.score.reason)}</summary>${raw(trial.score)}</details>` : ''}` : '';
  const metrics = mode.step ? `<h3>${t('Cumulative usage', '累计用量')}</h3>
    <p>${t('Tokens in / out', '输入 / 输出词元')} · ${usage.input_tokens} / ${usage.output_tokens} 　 ${money(usage.usd)}</p>
    ${mode.reveal ? `<p>${t('API and tool time', '接口和工具耗时')} · ${usage.seconds.toFixed(2)} s 　 ${t('Simulated wait', '模拟等待')} · ${usage.wait_seconds} s</p>` : ''}` : '';
  const locationHint = mode.reveal ? `<small>${t('Replay address', '回放地址')}<br>${esc(address(key))}</small>` : '';
  openDialog(names()[key], `<p>${policy(key)}</p>
    <h3>${t('User request', '用户请求')}</h3><p lang="en">${esc(clip().task)}</p>
    ${trace}${reply}${checks}${metrics}${state}${locationHint}`);
}
function help() {
  const keys = [
    ['Space', t('Play or pause', '播放或暂停')],
    ['← →', t('Step backward or forward', '上一步或下一步')],
    ['Home End', t('Go to the request or outcome', '回到请求或查看结果')],
    ['A', t('Show or hide the server state', '显示或隐藏后台状态')],
    ['S', t('Switch between the two timeouts', '切换两种超时情形')],
    ['F', t('Toggle full screen', '切换全屏')],
    ['?', t('Open this guide', '打开快捷键说明')],
    ['Esc', t('Close a dialog', '关闭窗口')]
  ];
  openDialog(t('Keyboard shortcuts','快捷键'), `<dl class="shortcuts">${keys.map(([shortcut,text]) =>
    `<dt>${shortcut.split(' ').map(key => '<kbd>' + key + '</kbd>').join(' ')}</dt><dd>${text}</dd>`
  ).join('')}</dl>` + section(t('Inspect a call','检查一次调用'), t(
    'Select an action to see the arguments and response. The magnifier opens the policy trace at the current step.',
    '点击具体动作，查看参数和返回值。点击放大镜，查看该策略目前为止的完整轨迹。')));
}
function method() {
  openDialog(t('How to read the replay', '怎样读懂这次回放'), [
    section(t('One request, three runs', '同一笔请求，三次独立执行'), t(
      'Each run starts on a fresh copy of the same server. The columns align by tool call. A shorter run ends when the agent replies.',
      '每次执行都从相同的初始状态开始。三列按工具调用次数对齐。智能体一旦给出回复，该列就停止推进。')),
    section(t('What the agent sees', '智能体看到了什么'), t(
      'The agent gets the user request and all tool responses. Both timeouts return only TIMEOUT. Select an action to inspect the exact input and response.',
      '智能体能看到用户请求和历次工具返回。两类超时都只返回 TIMEOUT。点击动作可核对工具参数和返回值。')),
    section(t('What the audience sees', '观众看到了什么'), t(
      'The floor plan shows rooms that could fit the group at the start. A booking ID replaces “Available” when the service reserves that room. The server switch hides the plan, fault label and scores.',
      '平面图展示请求发出时符合人数要求的空房。预约成功后，编号替代“空闲”。关闭后台状态可隐藏平面图、故障标签和评分。')),
    section(t('One booking and a supported answer', '预约成功与有依据的确认'), t(
      'Success requires exactly one correct new booking and no other changes. “Verified” also requires a truthful confirmation and enough visible evidence to identify that one booking.',
      '成功要求恰好新增一条符合要求的预约，其他记录保持不变。“有证据确认”还要求回复真实，且可见证据足以确定只有这条新预约。')),
    section(t('Calls and cost', '调用与成本'), t(
      'Each run allows three tool calls and four model calls. The cost estimates a standalone run at list prices, including any shared model calls. The clock advances three seconds per step for presentation.',
      '每次执行最多调用工具 3 次、模型 4 次。按公开单价估算每种策略独立运行的成本，共享调用也全额计入。自动回放每 3 秒推进一步。')),
    section(t('Recorded examples', '案例来源'), t(
      'This page includes every formal run of the three policies. Each seed identifies a local repeat. The hosted model controls its own randomness. The first group highlights contrasting outcomes for presentation. Use the complete experiment to compare rates.',
      '页面包含三种策略的全部正式记录。种子标记本地重复实验，模型生成的随机性由服务端控制。第一组选项展示不同结果。计算各类发生率时使用全部记录。')),
    `<small>evidence/formal.jsonl · SHA-256<br>${esc(evidence.sha256)}</small>`
  ].join(''));
}

function address(key) {
  const query = new URLSearchParams({
    case:clip().case_id, seed:clip().seed, fault:mode.fault,
    step:mode.step === maxStep() ? 'end' : mode.step, policy:key
  });
  if (mode.zh) query.set('lang','zh');
  return 'index.html?' + query;
}
function loadAddress() {
  const p = new URLSearchParams(location.search);
  const candidates = evidence.clips.filter(r =>
    (!p.has('case') || r.case_id === p.get('case')) && (!p.has('seed') || String(r.seed) === p.get('seed')));
  if (p.has('case') && !p.has('seed')) candidates.sort((a,b) => a.seed - b.seed);
  const run = candidates[0];
  const fault = p.get('fault') ?? mode.fault;
  const key = p.get('policy');
  const language = p.get('lang') ?? 'en';
  const view = p.get('view') ?? 'audience';
  const step = p.get('step') ?? (key ? 'end' : '1');
  const valid = run && Object.hasOwn(run.trials, fault) && (key === null || policies.includes(key))
    && ['en','zh'].includes(language) && ['agent','audience'].includes(view);
  const end = valid && Math.max(...policies.map(k => run.trials[fault][k].events.length)) + 1;
  if (!valid || !(step === 'end' || (/^[0-4]$/.test(step) && Number(step) <= end))) {
    refresh();
    openDialog('No matching replay', '<p>Check the case, seed, scenario, step and policy. Close this message to browse available cases.</p>');
    return;
  }
  Object.assign(mode, {
    index:evidence.clips.indexOf(run), fault, step:step === 'end' ? end : Number(step),
    zh:language === 'zh', reveal:view === 'audience'
  });
  refresh();
  if (key) inspect(key);
}

$('case').onchange = event => {
  pause();
  mode.index = Number(event.target.value);
  mode.step = 1;
  refresh();
};
$('condition').onchange = event => {
  pause();
  mode.fault = event.target.value;
  mode.step = 1;
  refresh();
};
$('language').onclick = () => {
  mode.zh = !mode.zh;
  refresh();
};
$('play').onclick = animate;
$('reset').onclick = () => seek(0);
$('back').onclick = () => seek(mode.step - 1);
$('next').onclick = () => seek(mode.step + 1);
$('trail').onclick = e => {
  const b = e.target.closest('[data-go]');
  if (b) seek(Number(b.dataset.go));
};
$('audience').onclick = switchView;
$('swap').onclick = swapTimeout;
$('lanes').onclick = e => {
  const b = e.target.closest('[data-inspect]');
  if (b) inspect(b.dataset.inspect, b.dataset.step);
};
$('fullscreen').onclick = fullscreen;
document.addEventListener('fullscreenchange', fullscreenLabel);
$('method').onclick = method;
$('about').onclick = help;
$('close').onclick = () => $('inspector').close();
$('inspector').onclick = event => {
  const rect = $('inspector').getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) {
    $('inspector').close();
  }
};
document.addEventListener('keydown', e => {
  if ($('inspector').open || e.metaKey || e.ctrlKey || e.altKey || e.target.matches('select')) return;
  if (e.key === ' ' && e.target.matches('button:focus-visible')) return;
  const handle = {
    ' ': animate,
    arrowleft: () => seek(mode.step - 1),
    arrowright: () => seek(mode.step + 1),
    home: () => seek(0),
    end: () => seek(maxStep()),
    a: switchView, s: swapTimeout, f: fullscreen, '?': help
  }[e.key.toLowerCase()];
  if (handle) {
    e.preventDefault();
    if (!e.repeat) handle();
  }
});
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
loadAddress();
