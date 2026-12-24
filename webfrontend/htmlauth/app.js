(() => {
'use strict';
const data = JSON.parse(document.getElementById('ea-data').textContent), T = data.texts, root = document.getElementById('ea');
const t = (key, ...values) => values.reduce((s, v, i) => s.replace('{' + i + '}', () => v), T[key] || key);
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const COLORS = {1: '#4a4a50', 2: '#c8141b', 3: '#1f6fb2', 4: '#d98a00', 5: '#77767c'}, ORDER = [2, 3, 4, 5, 1];
const TABS = ['personen', 'arten', 'loxone', 'zugang'];
const kindName = k => t('KIND_' + k);
let config = null, status = {}, loggedIn = false, inputs = [], template = '', tab = '', busy = Promise.resolve();

const dark = [document.documentElement, document.body].some(e => /theme-glass|\bdark\b/.test(e.className));
root.classList.toggle('dark', dark);

async function api(command, body = {}) {
  try {
    const answer = await fetch('api.php?cmd=' + command, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Einsatzalarm': '1'}, body: JSON.stringify(body)});
    return await answer.json();
  } catch (e) { return {ok: false, error: 'ERR_SERVICE'}; }
}
const problem = r => T[r.error] || T.API_OTHER;

const windows = [[100, 160], [180, 160], [258, 160], [100, 244], [262, 244]].map(([x, y]) => `<rect x="${x - 4}" y="${y - 4}" width="56" height="58" fill="#fff"/><rect class="gl" x="${x}" y="${y}" width="48" height="50"/><path d="M${x + 24} ${y}v50M${x} ${y + 25}h48" stroke="#fff" stroke-width="3"/><g class="bl"><rect x="${x}" y="${y}" width="48" height="50" fill="#a9a297"/><path d="M${x} ${y + 10}h48M${x} ${y + 20}h48M${x} ${y + 30}h48M${x} ${y + 40}h48" stroke="#8d867b" stroke-width="1.5"/></g>`).join('');
const house = `<svg viewBox="0 0 560 340" role="img" aria-label="${esc(t('HOUSE'))}"><circle class="night" cx="500" cy="52" r="22" fill="#e9e6da"/>
<path d="M0 318Q140 296 280 314T560 306V340H0Z" fill="#151517"/><path d="M60 140L215 44 370 140Z" fill="#6d3a33"/><path d="M215 44L370 140H330L215 66Z" fill="#8a4a40"/>
<rect x="78" y="138" width="274" height="180" fill="#e9e4dc"/><rect x="306" y="138" width="46" height="180" fill="#cfc8bd"/><path d="M352 206H520L502 180H352Z" fill="#6d3a33"/><rect x="352" y="206" width="156" height="112" fill="#d9d2c7"/>${windows}
<rect x="196" y="236" width="44" height="82" fill="#5b3a2e"/><circle cx="232" cy="280" r="3" fill="#ffd21f"/><rect x="372" y="226" width="116" height="92" fill="#55555c"/>
<g class="day"><path d="M384 318V290q0-8 8-8h12l12-20h42l12 20q8 0 8 8v28Z" fill="#c8141b" stroke="#fff" stroke-width="2"/><path d="M418 268h34l8 14h-50Z" fill="#cfe6ee"/><circle cx="402" cy="318" r="9" fill="#151517"/><circle cx="462" cy="318" r="9" fill="#151517"/></g>
<g class="bl"><rect x="372" y="226" width="116" height="92" fill="#b9b2a7"/><path d="M372 249h116M372 272h116M372 295h116" stroke="#9b9489" stroke-width="2"/></g>
<g class="day"><text x="96" y="130">${esc(t('HOUSE_LIGHT'))}</text><text x="372" y="172">${esc(t('HOUSE_GARAGE'))}</text><path d="M20 196h52v34H50l-8 12v-12H20Z" fill="#fff"/><path d="M34 208v10h6l8 6v-22l-8 6Z" fill="#c8141b"/><path d="M53 207q5 6 0 12" stroke="#c8141b" stroke-width="2.5" fill="none"/><text x="4" y="262">${esc(t('HOUSE_VOICE'))}</text></g>
<text class="night" x="372" y="172">${esc(t('HOUSE_CALM'))}</text></svg>`;
const head = (title, text, extra = '') => `<div class="top"><div><h2>${esc(t(title))}</h2><p>${esc(t(text))}</p></div>${extra}</div>`;
const field = (id, label, more = '') => `<label for="ea-${id}">${esc(t(label))}</label><input class="f" id="ea-${id}" type="text" autocomplete="off" data-role="none" ${more}>`;

root.innerHTML = `<div class="hero" id="ea-hero"><div class="w"><div class="t" aria-live="polite"><p id="ea-who"></p><h1 id="ea-head"></h1><p id="ea-line"></p><p class="facts" id="ea-facts"></p>
<div class="b"><select id="ea-kindsel" data-role="none" aria-label="${esc(t('DRILL_KIND'))}">${ORDER.map(k => `<option value="${k}">${esc(kindName(k))}</option>`).join('')}</select><button type="button" id="ea-fire" data-role="none"></button></div><p class="msg" id="ea-firemsg" role="status"></p></div>${house}</div></div>
<div class="tabs"><div class="w" role="tablist" aria-label="${esc(t('TABS'))}">${TABS.map(n => `<button type="button" role="tab" data-role="none" id="ea-t-${n}" aria-controls="ea-s-${n}" data-tab="${n}">${esc(t('TAB_' + n))}</button>`).join('')}</div></div>
<div class="w main">
<section role="tabpanel" id="ea-s-personen" aria-labelledby="ea-t-personen">${head('PEOPLE_HEAD', 'PEOPLE_TEXT')}<div class="two"><div><div id="ea-people"></div><p class="msg" id="ea-peoplemsg" role="status"></p></div>
<form class="box" id="ea-addform" data-ajax="false"><h3>${esc(t('PERSON_ADD'))}</h3>${field('phone', 'PHONE', 'inputmode="tel" placeholder="+43 664 5550 199"')}${field('name', 'NAME', 'placeholder="Max" maxlength="40"')}<div class="acts"><button class="go" data-role="none">${esc(t('ADD'))}</button></div><p class="msg" id="ea-addmsg" role="status"></p><p class="note">${esc(t('PHONE_NOTE'))}</p></form></div></section>
<section role="tabpanel" id="ea-s-arten" aria-labelledby="ea-t-arten">${head('KINDS_HEAD', 'KINDS_TEXT')}<div class="two"><div><div id="ea-kinds"></div><p class="msg" id="ea-kindsmsg" role="status"></p></div>
<div><div class="box"><h3>${esc(t('TRY_HEAD'))}</h3>${field('try', 'TRY_LABEL', `value="${esc(t('TRY_EXAMPLE'))}"`)}<div class="res" id="ea-res" role="status"></div><p class="note" id="ea-why"></p></div>
<div class="box"><h3>${esc(t('RESET_HEAD'))}</h3><p class="note">${esc(t('RESET_TEXT'))}</p>${field('reset', 'RESET_LABEL', 'inputmode="numeric"')}<p class="msg" id="ea-resetmsg" role="status"></p></div></div></div></section>
<section role="tabpanel" id="ea-s-loxone" aria-labelledby="ea-t-loxone">${head('LOX_HEAD', 'LOX_TEXT', `<button type="button" class="go" id="ea-download" data-role="none">${esc(t('LOX_DOWNLOAD'))}</button>`)}<p class="note" id="ea-loxnote"></p><p class="note">${esc(t('LOX_TEXTS'))}</p>
<div class="scroll"><table data-role="none"><thead><tr><th>${esc(t('LOX_INPUT'))}</th><th>${esc(t('LOX_VALUE'))}</th><th>${esc(t('LOX_NAME'))}</th></tr></thead><tbody id="ea-values"></tbody></table></div><div class="box"><h3>${esc(t('LOX_FAULT_HEAD'))}</h3><p class="note">${esc(t('LOX_FAULT'))}</p><p class="note">${esc(t('LOX_GARAGE'))}</p></div></section>
<section role="tabpanel" id="ea-s-zugang" aria-labelledby="ea-t-zugang">${head('ACC_HEAD', 'ACC_TEXT')}<div class="two"><form id="ea-login" data-ajax="false">${field('customer', 'CUSTOMER', 'inputmode="numeric"')}${field('username', 'MONITOR')}${field('password', 'PASSWORD').replace('type="text" autocomplete="off"', 'type="password" autocomplete="new-password"')}<p class="note" style="margin-top:8px">${esc(t('PASSWORD_NOTE'))}</p><div class="acts"><button class="go" id="ea-loginbtn" data-role="none">${esc(t('LOGIN'))}</button><button type="button" id="ea-logout" data-role="none">${esc(t('LOGOUT'))}</button></div><p class="msg" id="ea-loginmsg" role="status"></p></form>
<div class="box"><h3>${esc(t('CONN_HEAD'))}</h3><div id="ea-conn"></div><p style="margin-top:14px"><a href="${esc(data.log)}" target="_blank" rel="noopener">${esc(t('LOG'))}</a></p></div></div></section>
<p class="warn">${esc(t('WARN'))}</p></div>`;
const $ = id => document.getElementById('ea-' + id);
const say = (id, text, bad) => { $(id).textContent = text; $(id).classList.toggle('bad', !!bad); };
const set = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };  // sonst liest ein Vorleseprogramm alles ständig neu vor
const when = s => new Date(s * 1000).toLocaleString(data.lang === 'de' ? 'de-AT' : 'en-GB', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'});

function drawHero() {
  const a = status.current, people = config.persons;
  let mode = '', top = status.department || t('DEPARTMENT_NONE'), title, line, facts = '';
  if (!status.running) { mode = 'fault'; title = t('FAULT'); line = t('FAULT_SERVICE'); }
  else if (a) {
    const names = people.filter(p => p.id in a.persons).map(p => p.name);
    mode = 'on'; title = kindName(a.kind); line = [a.text, a.address].filter(x => x && x !== '-').join(', ');
    if (names.length) top = t('ALERTED', top, names.length > 1 ? names.slice(0, -1).join(', ') + t('AND') + names[names.length - 1] : names[0]);
    facts = a.drill ? t('DRILL_NOTE') : t('SINCE', when(a.time));
  } else if (!status.mqtt) { mode = 'fault'; title = t('FAULT'); line = t('FAULT_MQTT'); }
  else if (status.error === 'SESSION_ENDED') { mode = 'fault'; title = t('FAULT'); line = t('FAULT_SESSION'); }
  else if (!loggedIn) { title = t('SETUP'); line = t('SETUP_MSG'); }
  else if (!status.online && status.error) { mode = 'fault'; title = t('FAULT'); line = t('FAULT_API'); }
  else if (!people.length) { title = t('SETUP_PERSON'); line = t('SETUP_PERSON_MSG'); }
  else { title = t('IDLE'); line = t('IDLE_MSG'); }
  if (!a && status.last) facts = t('LAST', kindName(status.last.kind), when(status.last.time));
  $('hero').className = 'hero ' + mode;
  set('who', top); set('head', title); set('line', line); set('facts', facts);
  set('fire', a ? t('ALARM_STOP') : t('DRILL_START')); $('kindsel').hidden = !!a;
}
function drawConnection() {
  const parts = [];
  if (loggedIn && status.online) parts.push(`<p class="done">${esc(t('CONN_OK', status.department || ''))}</p>`);
  else parts.push(`<p>${esc(loggedIn && !status.error ? t('CONN_WAIT') : t(loggedIn && status.error !== 'SESSION_ENDED' ? 'FAULT_API' : 'CONN_NO'))}</p>`);
  if (status.last_ok) parts.push(`<p>${esc(t('CONN_LAST', Math.max(0, Math.round(status.now - status.last_ok))))}</p>`);
  parts.push(`<p>${esc(t(status.running && status.mqtt ? 'MQTT_OK' : 'MQTT_NO'))}</p>`);
  $('conn').innerHTML = parts.join('');
  $('logout').hidden = !loggedIn;
}
function drawPeople() {
  $('people').innerHTML = config.persons.map((p, i) => `<div class="row"><div class="ava" aria-hidden="true">${esc([...p.name].slice(0, 2).join(''))}</div><div><h3>${esc(p.name)}</h3><small>${esc(p.phone)}</small></div><input class="sw" type="checkbox" data-role="none" data-person="${i}" aria-label="${esc(t('ACTIVE', p.name))}" ${p.active ? 'checked' : ''}><button type="button" data-role="none" data-remove="${i}">${esc(t('REMOVE'))}</button></div>`).join('') || `<p class="note">${esc(t('PEOPLE_EMPTY'))}</p>`;
}
function drawKinds() {
  $('kinds').innerHTML = ORDER.map(k => {
    const kind = config.kinds[k];
    const words = k === 1 ? `<small>${esc(t('KIND_OTHER_NOTE'))}</small>` : `<div class="chips">${kind.words.map((w, i) => `<button type="button" data-role="none" data-word="${i}" data-kind="${k}" aria-label="${esc(t('WORD_REMOVE', w))}">${esc(w)}</button>`).join('')}<input type="text" data-role="none" data-new="${k}" maxlength="40" placeholder="${esc(t('WORD_ADD'))}" aria-label="${esc(kindName(k) + ': ' + t('WORD_ADD'))}"></div>`;
    return `<div class="kind"><div class="dot" style="background:${COLORS[k]}"></div><div><h3>${esc(kindName(k))}</h3>${words}${k === 5 ? `<small>${esc(t('KIND_DRILL_NOTE'))}</small>` : ''}</div><input class="sw" type="checkbox" data-role="none" data-active="${k}" aria-label="${esc(t('KIND_ACTIVE', kindName(k)))}" ${kind.active ? 'checked' : ''}></div>`;
  }).join('');
}
function drawValues() {
  const values = status.values || {};
  $('values').innerHTML = inputs.map(i => {
    const value = values[i.topic.replace(/^einsatzalarm\//, '')];
    return `<tr><td>${esc(i.title)}${i.text ? ` <small>${esc(t('TEXT'))}</small>` : ''}</td><td>${esc(value === undefined ? '' : value)}</td><td><code>${esc(i.name)}</code></td></tr>`;
  }).join('');
}
async function tryText() {
  const r = await api('classify', {text: $('try').value, kinds: config.kinds});
  if (!r.ok) return;
  $('res').innerHTML = `<div class="dot" style="background:${COLORS[r.kind]}"></div>${esc(kindName(r.kind))}`;
  $('why').textContent = (r.word ? t('TRY_WORD', r.word) : t('TRY_NONE')) + ' ' + t(r.active ? 'TRY_ON' : 'TRY_OFF');
}
async function loadLoxone() {
  const r = await api('loxone', {lang: data.lang});
  if (!r.ok) return;
  inputs = r.inputs; template = r.xml;
  $('loxnote').textContent = r.gateway.http && !r.gateway.udp ? t('LOX_HTTP') : t('LOX_UDP', r.gateway.port);
  drawValues();
}
// Änderungen nacheinander speichern, damit schnelle Klicks sich nicht überholen.
function change(edit, messageId, message) {
  busy = busy.then(async () => {
    const next = JSON.parse(JSON.stringify(config));
    edit(next);
    const r = await api('save', {config: next});
    if (r.ok) config = r.config;
    say(messageId, r.ok ? message || t('SAVED') : problem(r), !r.ok);
    drawPeople(); drawKinds(); drawHero(); $('reset').value = config.reset_minutes;
    tryText(); loadLoxone();
    return r.ok;
  });
  return busy;
}
// Erst der zweite Klick löscht. Sonst rutscht beim Löschen das nächste Stichwort unter die Maus.
function sure(b, question) {
  if (b.dataset.sure) return true;
  const before = b.textContent, label = b.getAttribute('aria-label');
  b.dataset.sure = '1'; b.textContent = question; if (label) b.setAttribute('aria-label', question);
  setTimeout(() => { delete b.dataset.sure; b.textContent = before; if (label) b.setAttribute('aria-label', label); }, 4000);
  return false;
}
function showTab(name, focus) {
  tab = TABS.includes(name) ? name : 'personen';
  for (const n of TABS) { $('s-' + n).hidden = n !== tab; $('t-' + n).setAttribute('aria-selected', n === tab); $('t-' + n).tabIndex = n === tab ? 0 : -1; }
  if (focus) $('t-' + tab).focus();
}
async function refresh() {
  const r = await api('status');
  status = r.ok ? r.status : {};
  if (status.error === 'SESSION_ENDED' || status.error === 'NO_SESSION') { const c = await api('config'); if (c.ok) loggedIn = c.logged_in && status.error !== 'SESSION_ENDED'; }
  drawHero(); drawConnection(); drawValues();
}

root.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.tab) { history.replaceState(null, '', '#' + b.dataset.tab); showTab(b.dataset.tab); }
  else if (b.dataset.remove) {
    if (!sure(b, t('REMOVE_SURE'))) return;
    const id = config.persons[b.dataset.remove].id;
    change(c => { c.persons = c.persons.filter(p => p.id !== id); }, 'peoplemsg');
  } else if (b.dataset.word) {
    const word = config.kinds[b.dataset.kind].words[b.dataset.word];
    if (!sure(b, t('WORD_SURE', word))) return;
    change(c => { c.kinds[b.dataset.kind].words = c.kinds[b.dataset.kind].words.filter(w => w !== word); }, 'kindsmsg');
  } else if (b === $('fire')) {
    b.disabled = true;
    const kind = Number($('kindsel').value);
    const r = await api('drill', status.current ? {stop: true} : {kind, text: t('KIND_5') + ': ' + kindName(kind)});
    say('firemsg', r.ok ? '' : problem(r), !r.ok);
    $('firemsg').style.color = '#fff';
    setTimeout(async () => { await refresh(); b.disabled = false; }, 1600);
  } else if (b === $('download')) {
    await loadLoxone();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([template], {type: 'application/xml'}));
    link.download = 'VIU_Einsatzalarm.xml'; link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  } else if (b === $('logout')) {
    const r = await api('logout');
    if (r.ok) { loggedIn = false; say('loginmsg', ''); refresh(); }
  }
});
root.addEventListener('keydown', e => {
  if (e.target.dataset.tab && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
    const next = TABS[(TABS.indexOf(tab) + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length];
    history.replaceState(null, '', '#' + next); showTab(next, true);
  }
  if (e.target.dataset.new && e.key === 'Enter') { e.preventDefault(); e.target.blur(); }
});
root.addEventListener('change', e => {
  const d = e.target.dataset, on = e.target.checked, value = e.target.value.trim();
  if (d.person) { const id = config.persons[d.person].id; change(c => { c.persons.find(p => p.id === id).active = on; }, 'peoplemsg'); }
  else if (d.active) change(c => { c.kinds[d.active].active = on; }, 'kindsmsg');
  else if (d.new && value) change(c => { c.kinds[d.new].words.push(value); }, 'kindsmsg');
  else if (e.target === $('reset')) change(c => { c.reset_minutes = value; }, 'resetmsg');
});
let timer;
$('try').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(tryText, 250); });
$('addform').addEventListener('submit', async e => {
  e.preventDefault();
  const name = $('name').value.trim(), phone = $('phone').value.trim();
  if (await change(c => { c.persons.push({name, phone, active: true}); }, 'addmsg', t('ADDED', name))) $('name').value = $('phone').value = '';
});
$('login').addEventListener('submit', async e => {
  e.preventDefault();
  $('loginbtn').disabled = true; say('loginmsg', t('LOGIN_BUSY'));
  const r = await api('login', {customer: $('customer').value, username: $('username').value, password: $('password').value});
  $('loginbtn').disabled = false;
  if (r.ok) { $('password').value = ''; loggedIn = true; setTimeout(refresh, 1600); }
  say('loginmsg', r.ok ? t('LOGIN_OK') : problem(r), !r.ok);
});
window.addEventListener('hashchange', () => showTab(location.hash.slice(1)));

(async () => {
  const r = await api('config');
  if (!r.ok) { set('head', t('FAULT')); set('line', problem(r)); return; }
  config = r.config; loggedIn = r.logged_in;
  $('customer').value = r.account.customer; $('username').value = r.account.username; $('reset').value = config.reset_minutes;
  showTab(location.hash.slice(1) || (loggedIn ? 'personen' : 'zugang'));
  drawPeople(); drawKinds(); tryText();
  await refresh(); loadLoxone();
  const loop = async () => { if (!document.hidden) await refresh(); setTimeout(loop, 3000); };
  setTimeout(loop, 3000);
})();
})();
