// 归档独立读取器：只依据 docs/FORMAT.zh.md，只读不写。
// 用法：node check.mjs <归档文件夹> [--json]
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import crypto from 'node:crypto';

const sha = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const problems = [];
const seenProblem = new Set();
function problem(code, p = null, detail = '') {
  const key = code + '\0' + (p ?? ''); // code+path 相同只报一次，detail 只留第一次的
  if (seenProblem.has(key)) return;
  seenProblem.add(key);
  problems.push({ code, ...(p !== null ? { path: p } : {}), detail });
}
const isObj = (x) => x !== null && typeof x === 'object' && !Array.isArray(x);
const isStr = (x) => typeof x === 'string';
const isInt = (x) => Number.isInteger(x);
const nonEmpty = (x) => isStr(x) && x !== '';
const orNull = (v, test) => v === null || test(v); // undefined 不是 null：会被 test 拒掉
const isBool = (x) => x === true || x === false;

// ---------- 第 1 步：文件层 ----------
function pathAllowed(p) {
  if (p.startsWith('/') || p.includes('\\') || /[\x00-\x1f\x7f]/.test(p)) return false;
  return p.split('/').every((s) => s !== '' && s !== '..');
}

// 列出归档里的所有文件（忽略点开头的名字）；符号链接与特殊文件记 path_not_allowed
function walk(root) {
  const files = [];
  const bad = new Set();
  const rec = (dir, prefix) => {
    for (const name of fs.readdirSync(dir)) {
      if (name.startsWith('.')) continue;
      const rel = prefix + name;
      const st = fs.lstatSync(path.join(dir, name));
      if (!pathAllowed(rel) || st.isSymbolicLink() || !(st.isFile() || st.isDirectory())) bad.add(rel);
      else if (st.isDirectory()) rec(path.join(dir, name), rel + '/');
      else files.push(rel);
    }
  };
  rec(root, '');
  return { files, bad };
}

// 返回 true 表示文件层通过，可以继续看内容
function fileLayer(root) {
  const { files, bad } = walk(root);
  for (const b of bad) problem('path_not_allowed', b);
  const sumsPath = path.join(root, 'SHA256SUMS');
  let text;
  try { text = fs.readFileSync(sumsPath); } catch { problem('file_missing', 'SHA256SUMS'); return false; }
  let s;
  try { s = new TextDecoder('utf-8', { fatal: true }).decode(text); } catch { problem('file_changed', 'SHA256SUMS'); return false; }
  const listed = new Map();
  const lines = s.split('\n');
  if (lines[lines.length - 1] === '') lines.pop();
  for (const ln of lines) {
    const m = /^([0-9a-f]{64})  (.+)$/.exec(ln);
    if (!m || listed.has(m[2])) { problem('file_changed', 'SHA256SUMS'); return false; }
    listed.set(m[2], m[1]);
  }
  for (const [p, h] of listed) {
    if (!pathAllowed(p) || p.split('/').some((x) => x.startsWith('.'))) { problem('path_not_allowed', p); continue; } // 点开头的名字不许列
    if (bad.has(p)) continue; // 已报 path_not_allowed，不再报第二个
    let st;
    try { st = fs.lstatSync(path.join(root, p)); } catch { problem('file_missing', p); continue; }
    if (st.isSymbolicLink()) { problem('path_not_allowed', p); continue; }
    if (!st.isFile()) { problem('file_missing', p); continue; }
    try { if (sha(fs.readFileSync(path.join(root, p))) !== h) problem('file_changed', p); } catch { problem('file_changed', p); } // 读不了也算变了
  }
  for (const f of files) if (f !== 'SHA256SUMS' && !listed.has(f)) problem('file_extra', f);
  for (const need of ['manifest.json', 'records.jsonl'])
    if (!files.includes(need) && !bad.has(need)) problem('file_missing', need);
  return problems.length === 0;
}

// ---------- 第 2 步（上）：清单 ----------
const HEX64 = /^[0-9a-f]{64}$/;
const WAYS = ['forwarded_by_person', 'official_export', 'phone_backup', 'other'];
const TEACH = ['unknown', 'no', 'own_words', 'yes'];

// 每个 null 都要有同名 _why（递归）
function nullsHaveWhy(o) {
  if (Array.isArray(o)) return o.every(nullsHaveWhy);
  if (!isObj(o)) return true;
  return Object.entries(o).every(([k, v]) =>
    (v === null ? isStr(o[k + '_why']) && o[k + '_why'] !== '' : true) && nullsHaveWhy(v));
}
// 第 1 节：数字绝对值不能超过 2^53-1
const tooBig = (o) => (typeof o === 'number' ? !(Math.abs(o) <= Number.MAX_SAFE_INTEGER)
  : Array.isArray(o) ? o.some(tooBig) : isObj(o) ? Object.values(o).some(tooBig) : false);
const readJson = (p) => JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(fs.readFileSync(p)));

function readSums(root) {
  const m = new Map();
  for (const ln of fs.readFileSync(path.join(root, 'SHA256SUMS'), 'utf8').split('\n'))
    if (ln) m.set(ln.slice(66), ln.slice(0, 64));
  return m;
}

// 返回 manifest；不合格就记 manifest_wrong / version_unknown 并返回 null
function checkManifest(root) {
  const bad = (msg) => problem('manifest_wrong', null, msg);
  let m;
  try { m = readJson(path.join(root, 'manifest.json')); } catch (e) { bad('读不懂 manifest.json'); return null; }
  if (!isObj(m)) { bad('不是对象'); return null; }
  if (tooBig(m)) bad('有数字超过 9007199254740991');
  if (m.version !== '0.1') { problem('version_unknown', null, String(m.version)); return null; }
  if (m.format !== 'social-archive') bad('format 不对');
  if (!isStr(m.written_by)) bad('written_by 缺');
  if (!nullsHaveWhy(m)) bad('有 null 没有 _why');
  const ids = (arr, what) => {
    if (!Array.isArray(arr) || !arr.every((x) => isObj(x) && nonEmpty(x.id))) { bad(what + ' 不是带 id 的数组'); return new Set(); }
    const set = new Set(arr.map((x) => x.id));
    if (set.size !== arr.length) bad(what + ' 的 id 有重复');
    return set;
  };
  const srcIds = ids(m.sources, 'sources'), chatIds = ids(m.chats, 'chats');
  for (const s of Array.isArray(m.sources) ? m.sources : [])
    if (!nonEmpty(s.app) || !orNull(s.app_version, isStr) || !WAYS.includes(s.way_in) || !TEACH.includes(s.may_teach) || !nonEmpty(s.may_teach_why)) bad('来源字段不对 ' + s.id);
  for (const c of Array.isArray(m.chats) ? m.chats : []) if (!isStr(c.title) || !isStr(c.title_from) || !orNull(c.complete, isBool) || !orNull(c.account, isStr)) bad('聊天字段不对 ' + c.id);
  const sums = readSums(root);
  const listCheck = (arr, dir, what) => {
    if (!Array.isArray(arr)) { bad(what + ' 不是数组'); return; }
    const want = new Set();
    for (const x of arr) {
      if (!isObj(x) || !HEX64.test(x.sha256) || !isInt(x.bytes) || !isStr(x.path) || !x.path.startsWith(dir + x.sha256)) { bad(what + ' 项不对'); continue; }
      want.add(x.path);
      if (sums.get(x.path) !== x.sha256) bad(what + ' 与 SHA256SUMS 不符 ' + x.path);
      else if (fs.statSync(path.join(root, x.path)).size !== x.bytes) bad('字节数不符 ' + x.path);
      if (what === 'originals') {
        if (!srcIds.has(x.source) || !Array.isArray(x.chats) || !x.chats.every((c) => chatIds.has(c)) || new Set(x.chats).size !== x.chats.length) bad('原件引用的来源或聊天不存在 ' + x.path);
        const src = Array.isArray(m.sources) ? m.sources.find((q) => q.id === x.source) : null;
        if (src && src.app === 'WeChat' && src.way_in === 'forwarded_by_person' && !(Array.isArray(x.chats) && x.chats.length === 1)) bad('转发的微信原件 chats 必须恰好一个 ' + x.path);
        if (!isInt(x.records) || x.records < 0 || !isStr(x.added_at) || !isStr(x.name) || !orNull(x.own_account, isStr) || !orNull(x.made_at, isStr) || !orNull(x.system, isStr) || !(x.own_name === null ? x.own_name_why === 'person_did_not_say' : nonEmpty(x.own_name))) bad('原件字段不对 ' + x.path);
      }
    }
    if (want.size !== arr.length) bad(what + ' 有重复');
    for (const p of sums.keys()) if (p.startsWith(dir) && !want.has(p)) bad(what + ' 缺少清单项 ' + p);
  };
  listCheck(m.originals, 'originals/', 'originals');
  listCheck(m.media, 'media/', 'media');
  if (!isObj(m.counts) || !Object.values(m.counts).every(isInt)) bad('counts 不对');
  if (!Array.isArray(m.gaps)) bad('gaps 不是数组');
  return m;
}

// ---------- 第 2 步（下）：记录 ----------
const TYPES = ['text', 'image', 'video', 'file', 'link', 'channel', 'unsure'];
const PRECS = ['second', 'minute', 'day', 'unknown'];

function readRecords(root) {
  const bad = (msg) => problem('records_wrong', null, msg);
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(fs.readFileSync(path.join(root, 'records.jsonl'))); }
  catch { bad('不是 UTF-8'); return null; }
  if (text.charCodeAt(0) === 0xfeff) { bad('带 BOM'); return null; }
  const lines = text.split('\n'); // 只按 \n 切
  if (lines.pop() !== '') { bad('最后一行没有 \\n'); return null; }
  const recs = [];
  for (const [i, ln] of lines.entries()) {
    try { const r = JSON.parse(ln); if (!isObj(r)) throw 0; if (tooBig(r)) bad(`第 ${i + 1} 行有数字超过 9007199254740991`); recs.push(r); } catch { bad(`第 ${i + 1} 行不是 JSON 对象`); return null; }
  }
  return recs;
}

function checkMessage(r, m, media, origIdx) {
  const t = r.time, f = r.from;
  if (!isStr(r.chat) || !m.chats.some((c) => c.id === r.chat)) return '聊天不存在';
  if (!isInt(r.stretch) || r.stretch < 1) return 'stretch 不对';
  if (!orNull(r.source_number, isStr)) return 'source_number 类型不对';
  if (!isObj(f) || !orNull(f.name, isStr) || !orNull(f.account, isStr)) return 'from 不对';
  if (!orNull(r.own, isBool)) return 'own 不对';
  if (!isObj(t) || !orNull(t.raw, isStr) || !orNull(t.value, (v) => isStr(v) && /^\d{4}-\d\d-\d\d(T\d\d:\d\d(:\d\d)?)?$/.test(v)) || !PRECS.includes(t.precision)) return 'time 不对';
  if (!orNull(t.utc, (v) => isStr(v) && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(v))) return 'utc 不对';
  if (!orNull(t.zone, isStr) || (t.zone !== null && !['source_gave', 'person_said'].includes(t.zone_why))) return 'zone 不对';
  if (!TYPES.includes(r.type) || !isStr(r.text)) return 'type 或 text 不对';
  if (!(r.unread === undefined || isObj(r.unread))) return 'unread 不对';
  if (!Array.isArray(r.files)) return 'files 不是数组';
  for (const x of r.files)
    if (!isObj(x) || !orNull(x.name, isStr) || !(x.sha256 === null ? true : media.has(x.sha256))) return '文件引用不对';
  if (!Array.isArray(r.seen_in) || r.seen_in.length === 0) return 'seen_in 不对';
  let last = -1;
  for (const s of r.seen_in) {
    if (!isObj(s) || !origIdx.has(s.original) || !isInt(s.index) || s.index < 1 || !(s.differs === undefined || isBool(s.differs))) return 'seen_in 项不对';
    const o = m.originals[origIdx.get(s.original)];
    if (s.index > packCount(m, origIdx.get(s.original)) || !o.chats.includes(r.chat)) return 'seen_in 超出原包或聊天不符';
    if (origIdx.get(s.original) <= last) return 'seen_in 没按 originals 的顺序';
    last = origIdx.get(s.original);
  }
  const first = r.seen_in[0];
  if (r.id !== first.original.slice(0, 16) + '-' + String(first.index).padStart(4, '0')) return 'id 不是按规则编的';
  return null;
}

// 返回记录数组或 null；同时核对数量、分组和段号
function checkRecords(root, m) {
  const bad = (msg) => problem('records_wrong', null, msg);
  const recs = readRecords(root);
  if (!recs) return null;
  const media = new Set(m.media.map((x) => x.sha256));
  const origIdx = new Map(m.originals.map((o, i) => [o.sha256, i]));
  const ids = new Set(), counts = {}, perOrig = new Array(m.originals.length).fill(0);
  let sawOther = false, chatPos = -1, stretch = 0;
  for (const r of recs) {
    if (!nullsHaveWhy(r)) { bad('有 null 没有 _why ' + r.id); continue; }
    if (!nonEmpty(r.kind) || !nonEmpty(r.id) || ids.has(r.id)) { bad('kind 或 id 缺失/重复 ' + r.id); continue; }
    ids.add(r.id);
    counts[r.kind] = (counts[r.kind] || 0) + 1;
    if (r.kind !== 'message') { sawOther = true; continue; }
    const err = checkMessage(r, m, media, origIdx);
    if (err) { bad(err + ' ' + r.id); continue; }
    if (sawOther) bad('消息排在别的种类之后 ' + r.id);
    for (const s of r.seen_in) perOrig[origIdx.get(s.original)]++;
    const pos = m.chats.findIndex((c) => c.id === r.chat);
    if (pos !== chatPos) { // 换聊天：必须是按 chats 顺序往后，且段号重新从 1 开始
      if (pos < chatPos) bad('聊天没按 chats 的顺序 ' + r.id);
      chatPos = pos; stretch = 0;
    }
    if (r.stretch === stretch) continue;
    if (r.stretch === stretch + 1) stretch++; else bad('段号不是 1,2,3… ' + r.id);
  }
  for (const k of new Set([...Object.keys(counts), ...Object.keys(m.counts)]))
    if ((counts[k] || 0) !== (m.counts[k] || 0)) problem('manifest_wrong', null, 'counts 与记录数不符 ' + k);
  m.originals.forEach((o, i) => {
    if (!PARSED[i]) { if (perOrig[i] !== o.records) problem('records_wrong', null, '原件的 records 与 seen_in 不符 ' + o.path); return; }
    const have = new Set();
    for (const r of recs) if (r.kind === 'message') for (const x of r.seen_in || []) if (x.original === o.sha256) have.add(x.index);
    for (let k = 1; k <= PARSED[i].length; k++) if (!have.has(k)) { bad(`records.jsonl 少了原包的第 ${k} 条 ${o.path}`); break; }
  });
  return recs;
}

// ---------- 第 3、4 步：顺序与缺口 ----------
function toTime(v) { // 没有时间返回 null；读不懂返回 NaN
  if (v === null) return null;
  const x = /^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d)(?::(\d\d))?)?$/.exec(v);
  return x ? Date.UTC(+x[1], +x[2] - 1, +x[3], +(x[4] || 0), +(x[5] || 0), +(x[6] || 0)) : NaN;
}
// 一条消息的时间：有 utc 用 utc，没有用 value，都没有就是 null（第 5 节第 1 点）
function tm(r) {
  const u = r.time.utc, v = toTime(r.time.value);
  if (u !== null) return { k: 'utc', t: Date.parse(u) };
  return v === null ? null : { k: 'value', t: v };
}
const NOCOUNT = { count: null, count_why: 'cannot_tell' };
const canon = (g) => JSON.stringify(Object.fromEntries(Object.entries(g).sort()));
const gapKey = (g) => [g.chat, g.from, g.to, g.what, g.why];
const cmpGap = (a, b) => { const x = gapKey(a), y = gapKey(b); for (let i = 0; i < 5; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1; return 0; };

function orderAndGaps(m, recs) {
  const bad = (msg) => problem('records_wrong', null, msg);
  const msgs = recs.filter((r) => r.kind === 'message');
  const origIdx = new Map(m.originals.map((o, i) => [o.sha256, i]));
  for (const r of msgs) if (Number.isNaN(toTime(r.time.value))) bad('时间读不懂 ' + r.id);
  // 每个原包：序号 1..records 恰好出现一次，同属一段，且文件里的先后与序号一致
  const byOrig = m.originals.map(() => new Map());
  const pos = new Map(msgs.map((r, i) => [r, i]));
  for (const r of msgs) for (const s of r.seen_in) {
    const mp = byOrig[origIdx.get(s.original)];
    if (mp.has(s.index)) bad(`原包序号重复 ${s.original.slice(0, 8)}#${s.index}`); else mp.set(s.index, r);
  }
  const gaps = [];
  m.originals.forEach((o, oi) => {
    const mp = byOrig[oi];
    const prevBy = new Map(); // 每个聊天各自的“紧挨着的前一条”；序号在整个原件里通排
    for (let i = 1; i <= packCount(m, oi); i++) {
      const r = mp.get(i);
      if (!r) { bad(`原包缺序号 ${o.path}#${i}`); continue; }
      const prev = prevBy.get(r.chat);
      if (prev) {
        if (prev.stretch !== r.stretch) bad(`原包跨段 ${o.path}#${i}`);
        if (pos.get(prev) >= pos.get(r)) bad(`原包序号与文件先后不一致 ${o.path}#${i}`);
        const a = tm(prev), b = tm(r);
        if (a && b && a.k === b.k && b.t < a.t) gaps.push({ what: 'order', why: 'time_goes_back', chat: r.chat, from: prev.id, to: r.id, ...NOCOUNT });
      }
      prevBy.set(r.chat, r);
    }
  });
  // 每个聊天：把段排序（第 5 节第 1-4 点），再和记录里的段号比
  const appOf = (r) => m.sources.find((x) => x.id === m.originals[origIdx.get(r.seen_in[0].original)].source).app;
  for (const c of m.chats) {
    const st = new Map(), numbers = new Set(), fields = new Map();
    for (const r of msgs.filter((x) => x.chat === c.id)) {
      if (!st.has(r.stretch)) st.set(r.stretch, { n: r.stretch, rs: [], lo: Infinity, hi: -Infinity, first: Infinity, kinds: new Set() });
      const g = st.get(r.stretch), t = tm(r);
      g.rs.push(r);
      if (t) { g.kinds.add(t.k); g.lo = Math.min(g.lo, t.t); g.hi = Math.max(g.hi, t.t); }
      g.first = Math.min(g.first, ...r.seen_in.map((x) => origIdx.get(x.original)));
      if (r.source_number !== null) { // 同一聊天里，同一个应用的编号不能重复
        const key = appOf(r) + '\0' + r.source_number;
        if (numbers.has(key)) bad('source_number 重复 ' + r.id); else numbers.add(key);
      }
      for (const k of Object.keys(r.unread || {})) {
        const f = fields.get(k) || { first: r, last: r, n: 0 };
        f.last = r; f.n++; fields.set(k, f);
      }
    }
    for (const [k, f] of fields) gaps.push({ what: 'fields', why: 'not_understood', chat: c.id, from: f.first.id, to: f.last.id, name: k, count: f.n });
    const all = [...st.values()];
    for (const g of all) if (g.kinds.size > 1) bad(`一段里有两种钟 ${c.id} 段${g.n}`);
    const byKind = (k) => all.filter((g) => g.kinds.has(k)).sort((a, b) => a.lo - b.lo || a.first - b.first);
    const utcs = byKind('utc'), vals = byKind('value');
    const untimed = all.filter((g) => g.kinds.size === 0).sort((a, b) => a.first - b.first);
    [...utcs, ...vals, ...untimed].forEach((g, i) => { if (g.n !== i + 1) bad(`段的次序不对 ${c.id} 段${g.n}`); });
    const latest = (list) => { let best = null; for (const p of list) if (!best || p.hi >= best.hi) best = p; return best; };
    for (const list of [utcs, vals]) list.forEach((g, i) => {
      if (i === 0) return;
      const best = latest(list.slice(0, i)); // 结束最晚的前面的段，并列取排在后面的
      const later = g.lo > best.hi;
      gaps.push({ what: later ? 'messages' : 'order', why: later ? 'no_shared_messages' : 'overlap_unclear', chat: c.id,
        from: best.rs[best.rs.length - 1].id, to: g.rs[0].id, ...NOCOUNT });
    });
    if (utcs.length && vals.length)
      gaps.push({ what: 'order', why: 'clocks_differ', chat: c.id, from: latest(utcs).rs.at(-1).id, to: vals[0].rs[0].id, ...NOCOUNT });
  }
  // 同一个段里的几个原件，要靠这个段自己的共同消息连成一片（每个聊天+段各用一套并查集）
  const sets = new Map(); // "聊天/段" -> {dsu: Map}
  for (const r of msgs) {
    const ois = r.seen_in.map((x) => origIdx.get(x.original)), key = r.chat + '/' + r.stretch;
    if (!sets.has(key)) sets.set(key, new Map());
    const dsu = sets.get(key), f = (x) => (dsu.get(x) === x ? x : (dsu.set(x, f(dsu.get(x))), dsu.get(x)));
    for (const o of ois) if (!dsu.has(o)) dsu.set(o, o);
    for (const o of ois) dsu.set(f(o), f(ois[0]));
    dsu.find = f;
  }
  for (const [key, dsu] of sets) if (new Set([...dsu.keys()].map(dsu.find)).size > 1) bad('同一段里的原件没有靠共同的消息连起来 ' + key);
  for (const r of msgs) {
    if (tm(r) === null) gaps.push({ what: 'order', why: 'no_time', chat: r.chat, from: r.id, to: r.id, ...NOCOUNT });
    for (const f of r.files) if (f.sha256 === null) gaps.push({ what: 'file', why: f.sha256_why, chat: r.chat, from: r.id, to: r.id, name: f.name, ...(f.name === null ? { name_why: f.name_why } : {}), count: 1 });
  }
  gaps.sort(cmpGap);
  const order = sha(Buffer.from(recs.map((r) => r.id + '\n').join('')));
  // 和清单里的缺口比：全部字段都比，个数也要一样（多重集合）
  const mine = gaps.map(canon).sort();
  const theirs = m.gaps.map((g) => (isObj(g) ? canon(g) : 'x:' + JSON.stringify(g))).sort();
  if (mine.join('\n') !== theirs.join('\n')) {
    const left = [...theirs];
    for (const g of mine) { const i = left.indexOf(g); if (i < 0) problem('gaps_wrong', null, '清单缺少 ' + g); else left.splice(i, 1); }
    for (const g of left) problem('gaps_wrong', null, '清单多出或写错 ' + g);
  }
  return { order, gaps: gaps.map(({ what, why, chat, from, to }) => ({ what, why, chat, from, to })) };
}

// ---------- 第 5 步（上）：自己的 ZIP 读取器 ----------
const GiB = 2 ** 30, MiB = 2 ** 20;
const LIMIT = { pack: GiB, entries: 2000, totalBytes: 2 * GiB, text: 16 * MiB };
class Reject extends Error {}
const u16 = (b, o) => b.readUInt16LE(o), u32 = (b, o) => b.readUInt32LE(o);

// 成功返回 Map(名字 -> {sha256, data?(仅正文)}|{damaged:true}|{dir:true})；整包要拒收的情况抛 Reject
function readZip(buf) {
  const bad = (m) => { throw new Reject(m); };
  if (buf.length > LIMIT.pack) bad('整包超过 1 GiB');
  let e = -1;
  for (let i = buf.length - 22; i >= Math.max(0, buf.length - 22 - 65535); i--)
    if (u32(buf, i) === 0x06054b50) { e = i; break; }
  if (e < 0) bad('找不到目录');
  const n = u16(buf, e + 10), size = u32(buf, e + 12), off = u32(buf, e + 16);
  if (u16(buf, e + 4) !== 0 || n === 0xffff || off === 0xffffffff) bad('分卷或 zip64');
  if (n > LIMIT.entries || off + size > e) bad('条目太多或目录越界');
  const out = new Map();
  let p = off, total = 0;
  for (let i = 0; i < n; i++) {
    if (p + 46 > buf.length || u32(buf, p) !== 0x02014b50) bad('目录损坏');
    const flags = u16(buf, p + 8), method = u16(buf, p + 10), crc = u32(buf, p + 16);
    const csize = u32(buf, p + 20), usize = u32(buf, p + 24);
    const nl = u16(buf, p + 28), xl = u16(buf, p + 30), cl = u16(buf, p + 32);
    const mode = u32(buf, p + 38) >>> 16, lho = u32(buf, p + 42);
    let name;
    try { name = new TextDecoder('utf-8', { fatal: true }).decode(buf.subarray(p + 46, p + 46 + nl)); } catch { bad('名字不是 UTF-8'); }
    p += 46 + nl + xl + cl;
    if (flags & 1) bad('有加密');
    if ((mode & 0xf000) === 0xa000) bad('有符号链接');
    const isDir = name.endsWith('/');
    const core = isDir ? name.slice(0, -1) : name;
    if (name.startsWith('/') || name.includes('\\') || /[\x00-\x1f]/.test(name) || /^[A-Za-z]:/.test(name) || core.split('/').some((x) => x === '' || x === '.' || x === '..')) bad('名字不合规 ' + name);
    if (out.has(name)) bad('重名 ' + name);
    if (isDir) { out.set(name, { dir: true }); continue; }
    if ((total += usize) > LIMIT.totalBytes || (name === '聊天记录.txt' && usize > LIMIT.text)) bad('超过大小上限');
    if (csize === 0xffffffff || usize === 0xffffffff || (method !== 0 && method !== 8)) bad('不支持的压缩');
    if (lho + 30 > buf.length || u32(buf, lho) !== 0x04034b50) bad('本地头损坏');
    const start = lho + 30 + u16(buf, lho + 26) + u16(buf, lho + 28);
    if (start + csize > buf.length) bad('数据被截断');
    try {
      const raw = buf.subarray(start, start + csize);
      const data = method === 0 ? raw : zlib.inflateRawSync(raw, { maxOutputLength: usize + 1 });
      if (data.length !== usize || zlib.crc32(data) !== crc) throw 0;
      // 只有正文要留着；其他成员算完哈希就丢，省内存
      out.set(name, name === '聊天记录.txt' ? { data, sha256: sha(data) } : { sha256: sha(data) });
    } catch { out.set(name, { damaged: true }); } // 单个条目坏了不拒收
  }
  return out;
}

// ---------- 第 5 步（中）：解析微信转发包（第 7 节） ----------
const MEDIA_DIR = '聊天记录内的图片、视频和文件/';
const TIME_LINE = /^(\d{4})年(\d{1,2})月(\d{1,2})日 (\d{1,2}):(\d{2})$/;
const KIND = { '[图片]': 'image', '[视频]': 'video', '[文件]': 'file' };
const pad = (n, w = 2) => String(n).padStart(w, '0');

// 文件按“去掉文件夹后的名字”找，两边先做 NFC；去掉文件夹后重名（不分大小写）整包拒收
function baseIndex(entries) {
  const byBase = new Map(), lower = new Set();
  for (const [name, e] of entries) {
    if (e.dir) continue;
    const base = name.slice(name.lastIndexOf('/') + 1).normalize('NFC');
    if (lower.has(base.toLowerCase())) throw new Reject('去掉文件夹后重名 ' + base);
    lower.add(base.toLowerCase());
    byBase.set(base, { entry: e, isText: name === '聊天记录.txt' });
  }
  return byBase;
}
function lookupFile(byBase, name) {
  const e = byBase.get(name.normalize('NFC'));
  return { name, sha256: e && e.entry.sha256 ? e.entry.sha256 : null, why: e ? 'damaged_in_package' : 'not_in_package' };
}

// 返回 [{name, raw, value, precision, type, text, file}]；file = {name, sha256, why}|null
function parseWeChat(entries) {
  const bad = (m) => { throw new Reject(m); };
  const byBase = baseIndex(entries);
  const t = entries.get('聊天记录.txt');
  if (!t || !t.data) bad('没有或损坏 聊天记录.txt');
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true }).decode(t.data); } catch { bad('正文不是 UTF-8'); }
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  if (lines[lines.length - 1] === '') lines.pop(); // 最后一条以一个换行结尾
  const timeOf = (ln) => { // 不是时间行返回 null；日期不存在就拒收
    const m = TIME_LINE.exec(ln ?? '');
    if (!m) return null;
    const [y, mo, d, h, mi] = m.slice(1).map(Number);
    const dt = new Date(Date.UTC(y, mo - 1, d, h, mi));
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d || h > 23 || mi > 59) bad('日期不存在');
    return { raw: ln, value: `${m[1]}-${pad(mo)}-${pad(d)}T${pad(h)}:${m[5]}` };
  };
  if (!lines[0]?.startsWith('·')) bad('看不懂的排版');
  const heads = []; // 一条消息从“空行(或开头)+·名字+时间行”开始
  if (timeOf(lines[1]) === null) heads.push(0); // 只有一条、没有时间行：整份是一条
  else for (let i = 0; i < lines.length; i++)
    if (lines[i].startsWith('·') && (i === 0 || lines[i - 1] === '') && timeOf(lines[i + 1])) heads.push(i);
  if (heads[0] !== 0) bad('看不懂的排版');
  const out = [];
  // 包里每个完好的文件（正文提没提到都算）都要存进 media
  out.intact = [...byBase.values()].filter((x) => !x.isText && x.entry.sha256).map((x) => x.entry.sha256);
  heads.forEach((h, k) => {
    const last = k + 1 === heads.length;
    const end = last ? lines.length : heads[k + 1];
    const t = heads.length === 1 && timeOf(lines[1]) === null ? null : timeOf(lines[h + 1]);
    let body = lines.slice(h + (t ? 2 : 1), end);
    if (!last) body.pop(); // 只去掉分隔的那一个空行
    const msg = { name: lines[h].slice(1), raw: null, value: null, precision: 'unknown' };
    if (t) Object.assign(msg, { raw: t.raw, value: t.value, precision: 'minute' });
    msg.text = body.join('\n');
    msg.type = 'text'; msg.file = null;
    const one = body.length === 1 ? body[0] : null;
    const f = one === null ? null : /^\[(图片|视频|文件)\](?: (.*))?$/.exec(one);
    if (f) { // 规则 1：没写文件名的，名字是 null，按包里没有处理
      msg.type = KIND['[' + f[1] + ']'];
      const nm = f[2] ? f[2] : null;
      msg.file = nm === null ? { name: null, sha256: null, why: 'not_in_package' } : lookupFile(byBase, nm);
    } else if (msg.text.startsWith('[链接]')) msg.type = 'link'; // 规则 2
    else if (msg.text.startsWith('[视频号]')) msg.type = 'channel';
    else if (one !== null && /^\[[^\]]+\](?: |$)/.test(one) && [...one.slice(1, one.indexOf(']'))].length <= 20) msg.type = 'unsure'; // 规则 3
    out.push(msg);
  });
  // 时间倒退过：整包的 own 都不确定
  const ts = out.map((x) => toTime(x.value));
  out.back = ts.some((v, i) => i > 0 && v !== null && ts[i - 1] !== null && v < ts[i - 1]);
  return out;
}

let PARSED = []; // 每个原包读出来的消息（不认识的来源是 null）
const packCount = (m, i) => (PARSED[i] ? PARSED[i].length : m.originals[i].records);
function parseAll(root, m) {
  const bad = (msg) => problem('records_wrong', null, msg);
  const srcOk = new Map(m.sources.map((x) => [x.id, x.app === 'WeChat' && x.way_in === 'forwarded_by_person']));
  const mediaSet = new Set(m.media.map((x) => x.sha256));
  PARSED = m.originals.map((o) => {
    if (!srcOk.get(o.source)) return null; // 不认识的来源：不比原包
    try {
      if (fs.statSync(path.join(root, o.path)).size > LIMIT.pack) throw new Reject('整包超过 1 GiB');
      const msgs = parseWeChat(readZip(fs.readFileSync(path.join(root, o.path))));
      if (msgs.length !== o.records) problem('manifest_wrong', null, `原包条数与清单不符 ${o.path}`);
      for (const h of msgs.intact) if (!mediaSet.has(h)) problem('manifest_wrong', null, `原包里的完好文件没进 media ${o.path} ${h.slice(0, 8)}`);
      return msgs;
    } catch (e) {
      if (!(e instanceof Reject)) throw e;
      bad(`原包被拒收 ${o.path}: ${e.message}`);
      return null;
    }
  });
}

// 第 6 节：两个包里同一位置的消息像不像。'equal' 完全相同；'ok' 不矛盾（缺文件/损坏，或只有视频号链接不同）；'clash' 矛盾
const SPH = /^([\s\S]*) https:\/\/weixin\.qq\.com\/sph\/([^ \n]+)$/;
function relate(a, b) {
  if (a.file && b.file) return a.file.sha256 && b.file.sha256 ? (a.file.sha256 === b.file.sha256 ? 'equal' : 'clash') : 'ok';
  if (a.text === b.text) return 'equal';
  const x = a.type === 'channel' && b.type === 'channel' ? [SPH.exec(a.text), SPH.exec(b.text)] : [];
  return x[0] && x[1] && x[0][1] === x[1][1] && x[0][2] !== x[1][2] ? 'ok' : 'clash';
}

// ---------- 第 5、6 步（下）：和原包逐条比，并检查拼接 ----------
function checkOriginals(root, m, recs) {
  const bad = (msg) => problem('records_wrong', null, msg);
  const origIdx = new Map(m.originals.map((o, i) => [o.sha256, i]));
  const srcOk = new Map(m.sources.map((x) => [x.id, x.app === 'WeChat' && x.way_in === 'forwarded_by_person']));
  const mediaSet = new Set(m.media.map((x) => x.sha256));
  const parsed = PARSED;
  const dsu = new Map(); // 并查集：同一段里的原包要靠共享记录连成一片
  const find = (x) => (dsu.get(x) === x ? x : (dsu.set(x, find(dsu.get(x))), dsu.get(x)));
  const pairs = new Map(); // "a,b" -> 共享的 [{ma, mb, ia, ib}]
  const stretchOrigs = new Map();
  for (const r of recs.filter((x) => x.kind === 'message')) {
    const packs = r.seen_in.map((si) => ({ oi: origIdx.get(si.original), i: si.index }))
      .map((x) => ({ ...x, msg: parsed[x.oi] ? parsed[x.oi][x.i - 1] : null }));
    const key = r.chat + '/' + r.stretch;
    if (!stretchOrigs.has(key)) stretchOrigs.set(key, new Set());
    for (const x of packs) { if (parsed[x.oi]) stretchOrigs.get(key).add(x.oi); if (!dsu.has(x.oi)) dsu.set(x.oi, x.oi); }
    for (let k = 1; k < packs.length; k++) dsu.set(find(packs[k].oi), find(packs[0].oi));
    const ps = packs.filter((x) => x.msg);
    if (ps.length === 0) continue;
    const first = ps[0].msg, where = ' ' + r.id;
    if (packs.some((x) => x.msg && r.seen_in.find((q) => origIdx.get(q.original) === x.oi).differs !== undefined)) bad('转发包的出处不能写 differs' + where);
    // 这种包从不给编号、账号、时区、准确时刻
    if (r.time.utc !== null || r.time.utc_why !== 'source_gave_none' || r.source_number !== null || r.source_number_why !== 'source_gave_none' || r.from.account !== null || r.from.account_why !== 'source_gave_none' ||
        r.time.zone !== null || r.time.zone_why !== 'source_gave_none') bad('source_number/account/zone 必须是 null(source_gave_none)' + where);
    const same = (a, b) => a === b;
    if (!same(r.from.name, first.name) || !same(r.time.raw, first.raw) || !same(r.time.value, first.value) ||
        !same(r.time.precision, first.precision) || !same(r.type, first.type) || !same(r.text, first.text)) bad('与原包不符(名字/时间/类型/正文)' + where);
    for (const x of ps) if (x.msg.name !== first.name || x.msg.raw !== first.raw || x.msg.value !== first.value || x.msg.type !== first.type) bad('各包里同一条的时间/名字/类型不一致' + where);
    // 文件：取第一份完好的；都没有时，有一份损坏就记损坏
    let want = [];
    if (first.file) {
      // 文件连同文件名取自同一个包：第一份完好的；没有就取第一份损坏的；都没有取最早的包
      const pick = ps.find((x) => x.msg.file?.sha256) || ps.find((x) => x.msg.file?.why === 'damaged_in_package' && x.msg.file.sha256 === null) || ps[0];
      const pf = pick.msg.file;
      want = [pf.sha256 ? { name: pf.name, sha256: pf.sha256 }
        : { name: pf.name, ...(pf.name === null ? { name_why: 'source_gave_none' } : {}), sha256: null, sha256_why: pf.why }];
    }
    const got = r.files.map((f) => ({ name: f.name, ...(f.name === null ? { name_why: f.name_why } : {}), sha256: f.sha256, ...(f.sha256 === null ? { sha256_why: f.sha256_why } : {}) }));
    if (JSON.stringify(got) !== JSON.stringify(want)) bad('文件与原包不符' + where);
    // own：每个包各算一个，再合并
    const vals = ps.map((x) => {
      const on = m.originals[x.oi].own_name;
      if (parsed[x.oi].back) return [null, 'cannot_tell']; // 时间倒退优先于没告知 own_name
      return on === null ? [null, 'person_did_not_say'] : [x.msg.name === on, null];
    });
    const known = [...new Set(vals.filter((v) => v[0] !== null).map((v) => v[0]))];
    const wantOwn = known.length === 1 ? known[0] : null;
    const wantWhy = known.length > 1 ? 'cannot_tell' : vals[0][1];
    if (r.own !== wantOwn || (wantOwn === null && r.own_why !== wantWhy)) bad('own 与原包不符' + where);
    for (let a = 0; a < ps.length; a++) for (let b = a + 1; b < ps.length; b++) {
      const k = ps[a].oi + ',' + ps[b].oi;
      if (!pairs.has(k)) pairs.set(k, []);
      pairs.get(k).push({ r, ma: ps[a].msg, mb: ps[b].msg, d: ps[b].i - ps[a].i });
    }
  }
  // 第 6 节：先逐对查矛盾和叠法；“至少 3 对、跨两个分钟”按整段查：段里每个包，
  // 和其他包共享的完全相同的记录合起来至少 3 条、跨至少两个不同的分钟
  const eq = new Map(); // 原包 -> 与别的包完全相同的共享记录
  for (const [k, list] of pairs) {
    const [a, b] = k.split(',').map(Number);
    const clash = list.some(({ ma, mb }) => relate(ma, mb) === 'clash');
    if (clash) bad('共享的记录互相矛盾 ' + k);
    if (new Set(list.map((x) => x.d)).size > 1) bad('叠法不唯一 ' + k);
    for (const { r, ma, mb } of list)
      for (const o of [a, b]) {
        if (!eq.has(o)) eq.set(o, { same: new Set(), mins: new Set() });
        const e = eq.get(o);
        e.mins.add(Math.floor(toTime(ma.value) / 60000)); // 条件 3：叠住的每一对都算，“不矛盾”的也算
        if (relate(ma, mb) === 'equal') e.same.add(r.id); // 条件 2：只数完全相同的
      }
  }
  for (const [key, set] of stretchOrigs) {
    if (set.size < 2) continue;
    for (const o of set) {
      const mp = eq.get(o);
      if (!mp || mp.same.size < 3) bad(`段 ${key} 里的包 ${m.originals[o].path} 与别的包完全相同的共享记录不足 3 条`);
      else if (mp.mins.size < 2) bad(`段 ${key} 里的包 ${m.originals[o].path} 的共享部分没有跨过两个不同的分钟`);
    }
  }
}

// ---------- 主程序 ----------
function finish(result, asJson) {
  const out = { ok: problems.length === 0, ...result };
  if (problems.length) Object.assign(out, { counts: null, originals: null, media: null, order: null, gaps: null });
  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  out.problems = problems
    .map(({ code, path: p }) => ({ code, ...(p !== undefined ? { path: p } : {}) }))
    .sort((a, b) => cmp(a.code, b.code) || cmp(a.path ?? '', b.path ?? ''));
  if (asJson) console.log(JSON.stringify(out));
  else console.log(out.ok ? `归档没有问题。` : `发现 ${problems.length} 个问题：\n` + problems.map((p) => `  ${p.code} ${p.path ?? ''} ${p.detail}`).join('\n'));
  process.exit(out.ok ? 0 : 1);
}

const args = process.argv.slice(2);
const asJson = args.includes('--json');
const rest = args.filter((a) => a !== '--json');
if (rest.length !== 1 || !fs.existsSync(rest[0]) || !fs.statSync(rest[0]).isDirectory()) {
  console.error('用法：node check.mjs <归档文件夹> [--json]');
  process.exit(2);
}
const ROOT = rest[0];
let result = {};
let manifest = null, records = null;
let layerOk = false;
try { layerOk = fileLayer(ROOT); } catch (e) { problem('file_changed', 'SHA256SUMS', String(e)); } // 最后的保险：不给堆栈
if (layerOk) {
  try { manifest = checkManifest(ROOT); } catch (e) { problem('manifest_wrong', null, String(e)); }
  if (manifest && problems.length === 0) {
    try { parseAll(ROOT, manifest); } catch (e) { problem('records_wrong', null, String(e)); }
    try { records = checkRecords(ROOT, manifest); } catch (e) { problem('records_wrong', null, String(e)); }
  }
  if (records && problems.length === 0) {
    try { Object.assign(result, orderAndGaps(manifest, records)); } catch (e) { problem('records_wrong', null, String(e)); }
    try { checkOriginals(ROOT, manifest, records); } catch (e) { problem('records_wrong', null, String(e)); }
    Object.assign(result, { counts: manifest.counts, originals: manifest.originals.length, media: manifest.media.length });
    result = { counts: result.counts, originals: result.originals, media: result.media, order: result.order, gaps: result.gaps };
  }
}
finish(result, asJson);
