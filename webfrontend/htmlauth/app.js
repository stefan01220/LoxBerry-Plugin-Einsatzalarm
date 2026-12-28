/* Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder */
(() => {
'use strict';
const data = JSON.parse(document.getElementById('ea-data').textContent), T = data.texts, root = document.getElementById('ea');
const t = (key, ...values) => values.reduce((s, v, i) => s.replace('{' + i + '}', () => v), T[key] || key);
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const COLORS = {1: '#b9a9a1', 2: '#e8190f', 3: '#3d8fe0', 4: '#ffb000', 5: '#75665f'}, ORDER = [2, 3, 4, 5, 1];
const TABS = ['personen', 'arten', 'loxone', 'telegram', 'zugang'];
const kindName = k => t('KIND_' + k);
let config = null, status = {}, loggedIn = false, inputs = [], template = '', tab = '', sources = [], custom = '', busy = Promise.resolve();

async function api(command, body = {}) {
  try {
    const answer = await fetch('api.php?cmd=' + command, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Einsatzalarm': '1'}, body: JSON.stringify(body)});
    return await answer.json();
  } catch (e) { return {ok: false, error: 'ERR_SERVICE'}; }
}
const problem = r => T[r.error] || T.API_OTHER;

const pane = (x, y) => `<rect class="gl" x="${x}" y="${y}" width="46" height="48"/><path d="M${x + 23} ${y}v48M${x} ${y + 24}h46" stroke="#0b0706" stroke-width="4"/><rect class="bl" x="${x}" y="${y}" width="46" height="48"/>`;
const house = `<svg viewBox="0 0 520 300" role="img" aria-label="${esc(t('HOUSE'))}"><path d="M30 122L190 18 350 122H330V292H50V122ZM330 186L346 160H486L506 186H496V292H330Z" fill="#0b0706" stroke="#7a2416" stroke-width="2.5" stroke-linejoin="round"/><path d="M262 40h26v44l-26-17Z" fill="#0b0706" stroke="#7a2416" stroke-width="2.5"/>
${pane(84, 142)}${pane(167, 142)}${pane(250, 142)}${pane(84, 222)}${pane(250, 222)}<rect class="door" x="170" y="222" width="40" height="70"/>
<rect class="gl" x="352" y="204" width="122" height="88"/><g class="truck"><path d="M362 284V240q0-6 6-6h60v-12h26q6 0 9 6l8 20q1 3 1 7v29Z" fill="#d5140c"/><path d="M434 230h18l8 19h-26Z" fill="#ffe9b0"/><path d="M362 262h110" stroke="#fff" stroke-width="5"/><path d="M366 228h58M372 222v12M388 222v12M404 222v12" stroke="#f4ece6" stroke-width="3"/><rect class="blue" x="436" y="213" width="14" height="9" rx="2"/><circle cx="386" cy="284" r="10" fill="#0b0706"/><circle cx="450" cy="284" r="10" fill="#0b0706"/></g><rect class="bl gate" x="352" y="204" width="122" height="88"/></svg>`;
const head = (title, text, extra = '') => `<div class="top"><div><h2>${esc(t(title))}</h2><p>${esc(t(text))}</p></div>${extra}</div>`;
const field = (id, label, more = '') => `<label for="ea-${id}">${esc(t(label))}</label><input class="f" id="ea-${id}" type="text" autocomplete="off" data-role="none" ${more}>`;

root.innerHTML = `<div class="hero" id="ea-hero"><canvas id="ea-fire-canvas" aria-hidden="true"></canvas><div class="w"><div class="t" aria-live="polite"><p id="ea-who"></p><h1 id="ea-head"></h1><p id="ea-line"></p><p class="facts" id="ea-facts"></p>
<div class="b"><select id="ea-kindsel" data-role="none" aria-label="${esc(t('DRILL_KIND'))}">${ORDER.map(k => `<option value="${k}">${esc(kindName(k))}</option>`).join('')}</select><button type="button" id="ea-fire" data-role="none"></button></div><p class="msg" id="ea-firemsg" role="status"></p></div>${house}</div></div>
<div class="stripe" aria-hidden="true"></div>
<div class="tabs"><div class="w" role="tablist" aria-label="${esc(t('TABS'))}">${TABS.map(n => `<button type="button" role="tab" data-role="none" id="ea-t-${n}" aria-controls="ea-s-${n}" data-tab="${n}">${esc(t('TAB_' + n))}</button>`).join('')}</div></div>
<div class="w main">
<section role="tabpanel" id="ea-s-personen" aria-labelledby="ea-t-personen">${head('PEOPLE_HEAD', 'PEOPLE_TEXT')}<div class="two"><div><div id="ea-people"></div><p class="msg" id="ea-peoplemsg" role="status"></p></div>
<div><form class="box" id="ea-addform" data-ajax="false"><h3>${esc(t('PERSON_ADD'))}</h3>${field('phone', 'PHONE', 'inputmode="tel" placeholder="+43 664 5550 199"')}${field('name', 'NAME', 'placeholder="Max" maxlength="40"')}<div class="acts"><button class="go" data-role="none">${esc(t('ADD'))}</button></div><p class="msg" id="ea-addmsg" role="status"></p><p class="note">${esc(t('PHONE_NOTE'))}</p></form><div class="box"><h3>${esc(t('PRES_HEAD'))}</h3><p class="note">${esc(t('PRES_TEXT'))}</p>${field('grace', 'PRES_GRACE', 'inputmode="numeric"')}<p class="note">${esc(t('PRES_GRACE_NOTE'))}</p><p class="msg" id="ea-gracemsg" role="status"></p></div>
<div class="box"><h3>${esc(t('UNLISTED_HEAD'))}</h3><p class="note">${esc(t('UNLISTED_TEXT'))}</p><div class="line"><label for="ea-unlisted">${esc(t('UNLISTED_ACTIVE'))}<small>${esc(t('UNLISTED_NOTE'))}</small></label><input class="sw" type="checkbox" id="ea-unlisted" data-role="none"></div><p class="msg" id="ea-unlistedmsg" role="status"></p></div></div></div></section>
<section role="tabpanel" id="ea-s-arten" aria-labelledby="ea-t-arten">${head('KINDS_HEAD', 'KINDS_TEXT')}<div class="two"><div><div id="ea-kinds"></div><p class="msg" id="ea-kindsmsg" role="status"></p></div>
<div><div class="box"><h3>${esc(t('TRY_HEAD'))}</h3>${field('try', 'TRY_LABEL', `value="${esc(t('TRY_EXAMPLE'))}"`)}<div class="res" id="ea-res" role="status"></div><p class="note" id="ea-why"></p></div>
<div class="box"><h3>${esc(t('RESET_HEAD'))}</h3><p class="note">${esc(t('RESET_TEXT'))}</p>${field('reset', 'RESET_LABEL', 'inputmode="numeric"')}<p class="msg" id="ea-resetmsg" role="status"></p></div>
<div class="box"><h3>${esc(t('RADIO_HEAD'))}</h3><p class="note">${esc(t('RADIO_TEXT'))}</p><div class="line"><label for="ea-radio">${esc(t('RADIO_ACTIVE'))}</label><input class="sw" type="checkbox" id="ea-radio" data-role="none"></div>${field('radiomin', 'RADIO_MINUTES', 'inputmode="numeric"')}<div class="acts"><button type="button" id="ea-radionow" data-role="none"></button></div><p class="msg" id="ea-radiomsg" role="status"></p></div></div></div></section>
<section role="tabpanel" id="ea-s-loxone" aria-labelledby="ea-t-loxone">${head('LOX_HEAD', 'LOX_TEXT', `<button type="button" class="go" id="ea-download" data-role="none">${esc(t('LOX_DOWNLOAD'))}</button>`)}<p class="note" id="ea-loxnote"></p><p class="note">${esc(t('LOX_TEXTS'))}</p>
<div class="scroll"><table data-role="none"><thead><tr><th>${esc(t('LOX_INPUT'))}</th><th>${esc(t('LOX_VALUE'))}</th><th>${esc(t('LOX_NAME'))}</th><th>${esc(t('LOX_TOPIC'))}</th></tr></thead><tbody id="ea-values"></tbody></table></div><div class="box"><h3>${esc(t('LOX_FAULT_HEAD'))}</h3><p class="note">${esc(t('LOX_FAULT'))}</p><p class="note">${esc(t('LOX_GARAGE'))}</p></div></section>
<section role="tabpanel" id="ea-s-telegram" aria-labelledby="ea-t-telegram">${head('TG_HEAD', 'TG_TEXT')}<div class="two"><div>${['active', 'details', 'faults'].map(n => `<div class="line"><label for="ea-tg-${n}">${esc(t('TG_' + n))}<small>${esc(t('TG_' + n + '_NOTE'))}</small></label><input class="sw" type="checkbox" id="ea-tg-${n}" data-tg="${n}" data-role="none"></div>`).join('')}<p class="msg" id="ea-tgmsg" role="status"></p></div>
<div class="box"><h3>${esc(t('TG_BOX'))}</h3><p id="ea-tgstate" role="status"></p><p class="note" id="ea-tglast"></p><p style="margin-top:14px"><a id="ea-tglink" href="/admin/system/telegram.cgi">${esc(t('TG_LINK'))}</a></p><p class="note" style="margin-top:14px">${esc(t('TG_TRY'))}</p></div></div></section>
<section role="tabpanel" id="ea-s-zugang" aria-labelledby="ea-t-zugang">${head('ACC_HEAD', 'ACC_TEXT')}<div class="two"><form id="ea-login" data-ajax="false">${field('customer', 'CUSTOMER', 'inputmode="numeric"')}${field('username', 'MONITOR')}${field('password', 'PASSWORD').replace('type="text" autocomplete="off"', 'type="password" autocomplete="new-password"')}<p class="note" style="margin-top:8px">${esc(t('PASSWORD_NOTE'))}</p><div class="acts"><button class="go" id="ea-loginbtn" data-role="none">${esc(t('LOGIN'))}</button><button type="button" id="ea-logout" data-role="none">${esc(t('LOGOUT'))}</button></div><p class="msg" id="ea-loginmsg" role="status"></p></form>
<div class="box"><h3>${esc(t('CONN_HEAD'))}</h3><div id="ea-conn"></div><p style="margin-top:14px"><a href="${esc(data.log)}" target="_blank" rel="noopener">${esc(t('LOG'))}</a></p></div></div></section>
<p class="warn">${esc(t('WARN'))}<br>${esc(t('COPYRIGHT'))}</p></div>`;
const $ = id => document.getElementById('ea-' + id);
const say = (id, text, bad) => { $(id).textContent = text; $(id).classList.toggle('bad', !!bad); };
const set = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };  // sonst liest ein Vorleseprogramm alles ständig neu vor
const when = s => new Date(s * 1000).toLocaleString(data.lang === 'de' ? 'de-AT' : 'en-GB', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'});

/* Flammen aus Rauschen, auf der Grafikkarte gerechnet. Ohne WebGL bleibt der rote Schein aus dem Stylesheet. */
const fire = (() => {
  const self = {level: .5}, canvas = $('fire-canvas'), gl = canvas.getContext('webgl', {alpha: true, antialias: false});
  if (!gl) return self;
  const vertex = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  const fragment = `precision highp float;uniform vec2 size;uniform float time,level;
float hash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<5;i++){v+=a*noise(p);p=p*2.03+17.;a*=.5;}return v;}
void main(){
 vec2 uv=gl_FragCoord.xy/size;float x=uv.x*size.x/size.y,y=uv.y;
 vec2 warp=vec2(fbm(vec2(x*2.2,y*1.6-time*.9)),fbm(vec2(x*2.2+9.,y*1.6-time*.7)))-.5;
 float lick=fbm(vec2(x*4.2+warp.x*1.9,y*1.7-time*1.25+warp.y));
 float room=size.x>size.y*1.5?mix(.5,1.,smoothstep(.3,.62,uv.x)):.55;
 float reach=level*(.55+.85*noise(vec2(x*1.7,time*.35)))*mix(1.,room,smoothstep(.45,.9,level));
 float heat=clamp(1.-y/max(reach,.01),0.,1.);
 float f=clamp(heat*.9+(lick-.5)*2.1*smoothstep(0.,.25,heat+.12),0.,1.)*smoothstep(0.,.2,heat);
 vec3 c=mix(vec3(.30,.02,.01),vec3(.84,.08,.03),smoothstep(.02,.3,f));
 c=mix(c,vec3(1.,.42,.04),smoothstep(.28,.6,f));c=mix(c,vec3(1.,.78,.25),smoothstep(.58,.86,f));c=mix(c,vec3(1.,.96,.8),smoothstep(.88,1.,f));
 float a=smoothstep(.0,.16,f);
 vec3 glow=vec3(.42,.05,.02)*level*exp(-y*1.9)*.9;
 vec2 g=vec2(x*9.,y*7.-time*1.1);vec2 cell=floor(g);float h=hash(cell);vec2 o=fract(g)-vec2(.2+.6*hash(cell+3.),.5);
 float spark=step(.955,h)*smoothstep(.09,.0,length(o))*smoothstep(1.,.25,y)*level;
 vec3 col=vec3(.043,.027,.024)+glow;col=mix(col,c,a)+vec3(1.,.55,.15)*spark;gl_FragColor=vec4(col,1.);
}`;
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) { const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s); gl.attachShader(program, s); }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { canvas.hidden = true; return self; }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0); gl.bindAttribLocation(program, 0, 'p'); gl.linkProgram(program); gl.useProgram(program);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const at = n => gl.getUniformLocation(program, n), size = at('size'), time = at('time'), level = at('level');
  let now = self.level, last = 0, seen = true;
  function draw(ms) {
    // Halbe Auflösung reicht für Feuer und schont schwache Geräte.
    const w = Math.max(2, canvas.clientWidth >> 1), h = Math.max(2, canvas.clientHeight >> 1);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; gl.viewport(0, 0, w, h); }
    gl.uniform2f(size, w, h); gl.uniform1f(time, ms / 1000 % 3600); gl.uniform1f(level, now); gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) { self.still = () => { now = self.level; draw(4000); }; return self; }
  new IntersectionObserver(e => { seen = e[0].isIntersecting; }).observe(canvas);
  const loop = ms => { if (seen && ms - last > 32) { last = ms; now += (self.level - now) * .05; draw(ms); } requestAnimationFrame(loop); };
  requestAnimationFrame(loop);
  return self;
})();
function drawHero() {
  const a = status.current, people = config.persons;
  let mode = '', top = status.department || t('DEPARTMENT_NONE'), title, line, facts = '';
  if (!status.running) { mode = 'fault'; title = t('FAULT'); line = t('FAULT_SERVICE'); }
  else if (a) {
    const names = people.filter(p => p.id in a.persons).map(p => p.name);
    mode = 'on'; title = kindName(a.kind); line = [a.text, a.address].filter(x => x && x !== '-').join(', ');
    if (names.length && !a.unlisted) top = t('ALERTED', top, names.length > 1 ? names.slice(0, -1).join(', ') + t('AND') + names[names.length - 1] : names[0]);
    facts = a.drill ? t('DRILL_NOTE') : t(a.unlisted ? 'SINCE_UNLISTED' : 'SINCE', when(a.time));
  } else if (!status.mqtt) { mode = 'fault'; title = t('FAULT'); line = t('FAULT_MQTT'); }
  else if (status.error === 'SESSION_ENDED') { mode = 'fault'; title = t('FAULT'); line = t('FAULT_SESSION'); }
  else if (status.error === 'CONFIG') { mode = 'fault'; title = t('FAULT_CONFIG_HEAD'); line = t('FAULT_CONFIG'); }
  else if (!loggedIn) { title = t('SETUP'); line = t('SETUP_MSG'); }
  else if (!status.online && status.error) { mode = 'fault'; title = t('FAULT'); line = t('FAULT_API'); }
  else if (!people.length) { title = t('SETUP_PERSON'); line = t('SETUP_PERSON_MSG'); }
  else { title = t('IDLE'); line = t('IDLE_MSG'); }
  const gone = !a && status.running && status.away;
  if (gone) { facts = t('AWAY_LAST', people.filter(p => p.id in gone.away).map(p => p.name).join(t('AND'))); }
  else if (!a && status.last) facts = t('LAST', kindName(status.last.kind), when(status.last.time));
  $('hero').className = 'hero ' + mode; fire.level = mode === 'on' ? 1 : mode === 'fault' ? .16 : .34; if (fire.still) fire.still();
  set('who', top); set('head', title); set('line', line); set('facts', facts);
  set('fire', a ? t('ALARM_STOP') : t('DRILL_START')); $('kindsel').hidden = !!a;
  set('radionow', t(status.radio ? 'RADIO_OFF' : 'RADIO_ON'));
  people.forEach(p => { const e = root.querySelector(`[data-state="${p.id}"]`); if (e) { const h = (status.home || {})[p.id], text = !p.presence ? '' : t(h === true ? 'PRES_HOME' : h === false ? 'PRES_AWAY' : (status.stale || []).includes(p.id) ? 'PRES_STALE' : 'PRES_UNKNOWN'); if (e.textContent !== text) e.textContent = text; e.className = 'state ' + (h === true ? 'in' : ''); } });
}
function drawConnection() {
  const parts = [];
  if (loggedIn && status.online) parts.push(`<p class="done">${esc(t('CONN_OK', status.department || ''))}</p>`);
  else parts.push(`<p>${esc(loggedIn && !status.error ? t('CONN_WAIT') : t(loggedIn && status.error !== 'SESSION_ENDED' ? status.error === 'CONFIG' ? 'FAULT_CONFIG' : 'FAULT_API' : 'CONN_NO'))}</p>`);
  if (status.last_ok) parts.push(`<p>${esc(t('CONN_LAST', Math.max(0, Math.round(status.now - status.last_ok))))}</p>`);
  parts.push(`<p>${esc(t(status.running && status.mqtt ? 'MQTT_OK' : 'MQTT_NO'))}</p>`);
  $('conn').innerHTML = parts.join('');
  $('logout').hidden = !loggedIn;
}
const key = s => JSON.stringify([s.topic, s.path]), label = s => s.topic + (s.path.length ? ': ' + s.path.join(' / ') : '');
function presenceField(p, i) {
  const list = sources.slice();
  if (p.presence && !list.some(s => key(s) === key(p.presence))) list.unshift(p.presence);
  const own = custom === p.id;
  return `<div class="pres"><label for="ea-pres${i}">${esc(t('PRES_LABEL', p.name))}</label><select class="f" id="ea-pres${i}" data-role="none" data-pres="${p.id}"><option value="">${esc(t('PRES_ALWAYS'))}</option>${list.map(s => `<option value="${esc(key(s))}" ${!own && p.presence && key(s) === key(p.presence) ? 'selected' : ''}>${esc(t('PRES_ONLY', label(s)))}</option>`).join('')}<option value="other" ${own ? 'selected' : ''}>${esc(t('PRES_OTHER'))}</option></select>${own ? `<form data-own="${p.id}" data-ajax="false">${field('owntopic', 'PRES_TOPIC', 'placeholder="handy/stefan/zuhause"')}${field('ownfield', 'PRES_FIELD', 'placeholder="groups/Stefan/anyone"')}<div class="acts"><button data-role="none">${esc(t('PRES_APPLY'))}</button></div></form>` : ''}</div>`;
}
function drawPeople() {
  $('people').innerHTML = config.persons.map((p, i) => `<div class="row"><div class="ava" aria-hidden="true">${esc([...p.name].slice(0, 2).join(''))}</div><div><h3>${esc(p.name)}</h3><small>${esc(p.phone)}</small> <span class="state" data-state="${p.id}"></span></div><input class="sw" type="checkbox" data-role="none" data-person="${i}" aria-label="${esc(t('ACTIVE', p.name))}" ${p.active ? 'checked' : ''}><button type="button" data-role="none" data-remove="${i}">${esc(t('REMOVE'))}</button>${presenceField(p, i)}</div>`).join('') || `<p class="note">${esc(t('PEOPLE_EMPTY'))}</p>`;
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
    return `<tr><td>${esc(i.title)}${i.text ? ` <small>${esc(t('TEXT'))}</small>` : ''}</td><td>${esc(value === undefined ? '' : value)}</td><td><code>${esc(i.name)}</code></td><td><code>${esc(i.topic)}</code></td></tr>`;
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
  $('loxnote').textContent = r.gateway.version === '2' ? t('LOX_V2') : r.gateway.http && !r.gateway.udp ? t('LOX_HTTP') : t('LOX_UDP', r.gateway.port);
  drawValues();
}
async function loadTelegram() {
  const r = await api('telegram'), state = r.ok ? r.state : '';
  set('tgstate', r.ok ? t('TG_' + state) : problem(r)); $('tgstate').classList.toggle('done', state === 'OK'); $('tglink').hidden = state === 'OLD';
}
function fill() {
  $('reset').value = config.reset_minutes; $('grace').value = config.away_minutes; $('unlisted').checked = config.unlisted;
  $('radio').checked = config.radio.active; $('radiomin').value = config.radio.minutes;
  for (const n of ['active', 'details', 'faults']) { $('tg-' + n).checked = config.telegram[n]; $('tg-' + n).disabled = n !== 'active' && !config.telegram.active; }
}
// Änderungen nacheinander speichern, damit schnelle Klicks sich nicht überholen.
function change(edit, messageId, message) {
  busy = busy.then(async () => {
    const next = JSON.parse(JSON.stringify(config));
    edit(next);
    const r = await api('save', {config: next});
    if (r.ok) config = r.config;
    say(messageId, r.ok ? message || t('SAVED') : problem(r), !r.ok);
    drawPeople(); drawKinds(); drawHero(); fill();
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
  if (tab === 'telegram') loadTelegram();
  if (focus) $('t-' + tab).focus();
}
async function refresh() {
  const r = await api('status');
  status = r.ok ? r.status : {};
  if (status.error === 'SESSION_ENDED' || status.error === 'NO_SESSION') { const c = await api('config'); if (c.ok) loggedIn = c.logged_in && status.error !== 'SESSION_ENDED'; }
  drawHero(); drawConnection(); drawValues();
  set('tglast', status.telegram ? t('TG_LAST_' + status.telegram) : '');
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
  } else if (b === $('radionow')) {
    const r = await api('radio', {on: !status.radio});
    say('radiomsg', r.ok ? '' : problem(r), !r.ok); setTimeout(refresh, 1600);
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
  else if (d.tg) change(c => { c.telegram[d.tg] = on; }, 'tgmsg');
  else if (d.active) change(c => { c.kinds[d.active].active = on; }, 'kindsmsg');
  else if (d.new && value) change(c => { c.kinds[d.new].words.push(value); }, 'kindsmsg');
  else if (d.pres) {
    custom = value === 'other' ? d.pres : '';
    if (custom) { drawPeople(); drawHero(); $('owntopic').focus(); }
    else change(c => { const s = value && JSON.parse(value); c.persons.find(p => p.id === d.pres).presence = s ? {topic: s[0], path: s[1]} : null; }, 'peoplemsg');
  }
  else if (e.target === $('grace')) change(c => { c.away_minutes = value; }, 'gracemsg');
  else if (e.target === $('unlisted')) change(c => { c.unlisted = on; }, 'unlistedmsg');
  else if (e.target === $('radio')) change(c => { c.radio.active = on; }, 'radiomsg');
  else if (e.target === $('radiomin')) change(c => { c.radio.minutes = value; }, 'radiomsg');
  else if (e.target === $('reset')) change(c => { c.reset_minutes = value; }, 'resetmsg');
});
root.addEventListener('submit', async e => {
  const id = e.target.dataset.own;
  if (!id) return;
  e.preventDefault();
  const topic = $('owntopic').value.trim(), path = $('ownfield').value.split('/').map(x => x.trim()).filter(Boolean);
  const before = custom; custom = '';
  if (!await change(c => { c.persons.find(p => p.id === id).presence = {topic, path}; }, 'peoplemsg')) { custom = before; drawPeople(); drawHero(); $('owntopic').value = topic; $('ownfield').value = path.join('/'); }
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
  $('customer').value = r.account.customer; $('username').value = r.account.username; fill();
  api('presence').then(p => { if (p.ok) { sources = p.candidates; drawPeople(); drawHero(); } });
  showTab(location.hash.slice(1) || (loggedIn ? 'personen' : 'zugang'));
  drawPeople(); drawKinds(); tryText();
  await refresh(); loadLoxone();
  const loop = async () => { if (!document.hidden) await refresh(); setTimeout(loop, 3000); };
  setTimeout(loop, 3000);
})();
})();
