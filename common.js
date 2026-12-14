// Shared helpers for the AEGIS rankings pages. Plain JS, no build step.
const A = (() => {
  const PT = 'America/Los_Angeles';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const isNum = v => typeof v === 'number' && isFinite(v);
  const fmt = v => isNum(v) ? v.toLocaleString('en-US') : '<span class="dash">&ndash;</span>';
  const nc = 'Not captured';
  const dash = '<span class="dash">&ndash;</span>';
  const show = v => (v === null || v === undefined || v === '') ? dash : esc(v);
  const fmtPT = ts => {
    if (!ts) return 'Unknown time';
    const d = new Date(ts);
    return d.toLocaleString('en-US', {timeZone: PT, month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit'}) + ' PT';
  };
  const fmtDay = ts => ts ? new Date(ts).toLocaleDateString('en-US', {timeZone: PT, month: 'short', day: 'numeric'}) : '';
  async function j(url) {
    const r = await fetch(url, {cache: 'no-cache'});
    if (!r.ok) throw new Error(url + ' ' + r.status);
    return r.json();
  }
  const qs = k => new URLSearchParams(location.search).get(k);

  function hasProfile(p) { return ['level','rankings','train','train_numeric','clan_position'].some(k => p[k] !== null && p[k] !== undefined); }
  // Ranking list power and profile power. Explicit fields win; otherwise the single
  // "power" is profile power when a profile was captured, else ranking list power.
  function norm(p) {
    let lp = p.list_power ?? null, pp = p.profile_power ?? null;
    if (lp === null && pp === null && isNum(p.power)) { if (hasProfile(p)) pp = p.power; else lp = p.power; }
    const best = isNum(p.best_power) ? p.best_power : pp;
    return Object.assign({}, p, {listPower: lp, profilePower: pp, bestPower: best, profile: hasProfile(p)});
  }
  async function loadIndex() { return j('data/index.json'); }
  async function loadScan(index, id) {
    const s = index.scans.find(x => x.id === id) || index.scans[index.scans.length - 1];
    if (!s) return null;
    const d = await j(s.file);
    d.scan_id = s.id;
    d.players = (d.players || []).map(norm);
    return d;
  }
  function prevScanId(index, id) {
    const i = index.scans.findIndex(x => x.id === id);
    return i > 0 ? index.scans[i - 1].id : null;
  }
  // Power change vs previous scan, like for like (list vs list, else profile vs profile)
  function powerChange(p, prev) {
    if (prev) {
      if (isNum(p.profilePower) && isNum(prev.profilePower)) return {d: p.profilePower - prev.profilePower, kind: 'profile'};
      if (isNum(p.listPower) && isNum(prev.listPower)) return {d: p.listPower - prev.listPower, kind: 'list'};
      return null;
    }
    if (isNum(p.prev_power) && isNum(p.power)) return {d: p.power - p.prev_power, kind: 'export'};
    return null;
  }
  const delta = (d, lowBetter) => {
    if (!isNum(d) || d === 0) return isNum(d) ? '<span class="dash">0</span>' : '';
    const good = lowBetter ? d < 0 : d > 0;
    return '<span class="' + (good ? 'up' : 'down') + '">' + (d > 0 ? '+' : '') + d.toLocaleString('en-US') + '</span>';
  };
  // Short list of names: first n, then "+N more"
  const names = (arr, n = 3) => arr.length <= n ? arr.join(', ') : arr.slice(0, n).join(', ') + ' +' + (arr.length - n) + ' more';
  const nm = p => (p && p.name) ? esc(p.name) : '<i class="dash">Name not captured</i>';
  const nmText = p => (p && p.name) ? p.name : 'Name not captured';
  // The scanner's slot is "ring" for every item, so the real slot comes from item_type.
  const SLOT_RE = /(Secondary Weapon|Weapon|Top|Bottoms|Gloves|Boots)$/;
  function slotKey(it) {
    if (it.page_name && it.slot) return it.slot.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
    const t = it.item_type || '';
    if (t.indexOf('Common ') === 0) return t.slice(7);
    const m = SLOT_RE.exec(t);
    return m ? m[1] : (it.page + ':' + it.pos);
  }
  // Drop identical entries (same set, item type, name). The scanner re-reads the last rows when it scrolls.
  function dedupeItems(items) {
    const seen = new Set(), out = [];
    (items || []).forEach(it => {
      const k = [it.page_name || it.set, it.page_name ? it.slot : (it.item_type || it.slot), it.name].join('|');
      if (it.empty) return;
      if (seen.has(k)) return; seen.add(k); out.push(Object.assign({sk: slotKey(it)}, it));
    });
    return {items: out, dropped: (items || []).filter(i => !i.empty).length - out.length};
  }
  const itemsOf = p => dedupeItems(p.items).items;
  function tempGear(p) { return p.suspect_temp_gear === true || (Array.isArray(p.temp_items) && p.temp_items.length > 0); }
  function badges(p) {
    const b = [];
    if (p.is_me) b.push('<span class="badge b-me" title="Your character">ME</span>');
    if (tempGear(p)) b.push('<span class="badge b-temp" title="Possible temporary gear">Temp gear</span>');
    if (p.gear_anomaly && p.gear_anomaly.flag) b.push('<span class="badge b-anom" title="' + esc((p.gear_anomaly.reasons || []).join('; ')) + '">Gear anomaly</span>');
    if (p.equip_sets && p.equip_sets.differs === true) b.push('<span class="badge b-sets" title="Gear set 1 and set 2 differ">Sets differ</span>');
    if (p.class_switch) b.push('<span class="badge b-cls" title="Class changed between scans">Class switch</span>');
    return b.join('');
  }
  function classCell(p) {
    let s = p.class ? esc(p.class) : '';
    if (p.main_class && p.main_class !== p.class) s += (s ? ' ' : '') + '<span class="sub">(main ' + esc(p.main_class) + ')</span>';
    if (p.possible_leveling_alt) s += ' <span class="badge b-alt" title="Possible leveling alt">Alt</span>';
    return s || dash;
  }

  // ---- stat definitions ----
  const GROUPS = [
    ['overview', 'Overview'], ['ranking', 'In-game Ranking'], ['training', 'Training'], ['solitude', 'Solitude Training'],
    ['conquests', 'Conquests'], ['mystique', 'Mystique'], ['potential', 'Potential'], ['cosmic_harmony', 'Cosmic Harmony'],
    ['divine_dragon_descent', 'Divine Dragon Descent'], ['divine_chart', 'Divine Chart']];
  const GLABEL = Object.fromEntries(GROUPS);
  const LEAF = {hunt: 'Hunt', secondary: 'Secondary', pvp: 'PvP', tier: 'Solitude tier', unlocked: 'Pressure Points unlocked', stats: 'Pressure Point stats'};
  const SKIP = new Set(['solitude/realm_stage']);
  const dig = (o, path) => path.reduce((a, k) => (a && typeof a === 'object') ? a[k] : undefined, o);
  const rankNum = v => { const n = parseInt(String(v ?? '').replace(/[^0-9]/g, ''), 10); return isNaN(n) ? null : n; };
  function statDefs(players, opts = {}) {
    const defs = [];
    if (!opts.trainOnly) {
      defs.push({id: 'best_power', group: 'overview', label: 'Best power (highest recorded)', get: p => p.bestPower});
      defs.push({id: 'list_power', group: 'overview', label: 'Power (ranking list)', get: p => p.listPower});
      defs.push({id: 'profile_power', group: 'overview', label: 'Power (profile)', get: p => p.profilePower});
      defs.push({id: 'level', group: 'overview', label: 'Level', get: p => isNum(p.level) ? p.level : null});
      const rk = [];
      players.forEach(p => Object.keys(p.rankings || {}).forEach(k => rk.includes(k) || rk.push(k)));
      rk.forEach(k => defs.push({id: 'rk:' + k, group: 'ranking', label: k + ' rank', lowBetter: true, get: p => rankNum((p.rankings || {})[k])}));
    }
    const seen = new Set();
    function walk(obj, path) {
      for (const [k, v] of Object.entries(obj || {})) {
        const pp = path.concat(k);
        if (v && typeof v === 'object') walk(v, pp);
        else if (isNum(v) || v === null) {
          const id = 'tn:' + pp.join('/');
          if (seen.has(id) || SKIP.has(pp.join('/'))) continue;
          seen.add(id);
          const g = pp[0];
          const label = pp.length === 1 ? (GLABEL[g] || g) : (LEAF[pp[pp.length - 1]] || pp[pp.length - 1]);
          defs.push({id, group: GLABEL[g] ? g : 'other', label, path: pp, get: p => { const x = dig(p.train_numeric, pp); return isNum(x) ? x : null; }});
        }
      }
    }
    players.forEach(p => walk(p.train_numeric, []));
    const order = Object.fromEntries(GROUPS.map((g, i) => [g[0], i]));
    return defs.map((d, i) => Object.assign(d, {i})).sort((a, b) => ((order[a.group] ?? 99) - (order[b.group] ?? 99)) || a.i - b.i);
  }
  // Top N by competition ranking, ties included, nulls skipped
  function leaders(players, def, n = 3) {
    const vals = players.map(p => ({p, v: def.get(p)})).filter(x => isNum(x.v));
    vals.sort((a, b) => def.lowBetter ? a.v - b.v : b.v - a.v);
    let pos = 0;
    vals.forEach((x, i) => { if (i === 0 || x.v !== vals[i - 1].v) pos = i + 1; x.pos = pos; });
    return {rows: vals.filter(x => x.pos <= n), count: vals.length};
  }

  // ---- small SVG line chart ----
  function chart(points, {title, lowBetter = false, w = 300, h = 120} = {}) {
    const pts = points.filter(p => isNum(p.y));
    if (pts.length < 2) return '';
    const pad = {l: 8, r: 8, t: 22, b: 18};
    const ys = pts.map(p => p.y), lo = Math.min(...ys), hi = Math.max(...ys), span = hi - lo || 1;
    const X = i => pad.l + (w - pad.l - pad.r) * (pts.length === 1 ? .5 : i / (pts.length - 1));
    const Y = v => { const t = (v - lo) / span; return pad.t + (h - pad.t - pad.b) * (lowBetter ? t : 1 - t); };
    const d = pts.map((p, i) => (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(p.y).toFixed(1)).join(' ');
    const last = pts[pts.length - 1], first = pts[0];
    return '<svg class="ch" viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc(title) + '">' +
      '<rect x="0" y="0" width="' + w + '" height="' + h + '" rx="8" fill="#0f1524" stroke="#243049"/>' +
      '<text x="8" y="15" fill="#8f9bb3" font-size="11">' + esc(title) + '</text>' +
      '<text x="' + (w - 8) + '" y="15" fill="#f2c14e" font-size="11" text-anchor="end">' + last.y.toLocaleString('en-US') + '</text>' +
      '<path d="' + d + '" fill="none" stroke="#f2c14e" stroke-width="2"/>' +
      pts.map((p, i) => '<circle cx="' + X(i).toFixed(1) + '" cy="' + Y(p.y).toFixed(1) + '" r="2.5" fill="#f2c14e"/>').join('') +
      '<text x="8" y="' + (h - 5) + '" fill="#5d6882" font-size="10">' + esc(first.x) + '</text>' +
      '<text x="' + (w - 8) + '" y="' + (h - 5) + '" fill="#5d6882" font-size="10" text-anchor="end">' + esc(last.x) + '</text></svg>';
  }

  function header(active) {
    const t = [['index.html', 'Rankings', 'rank'], ['leaders.html', 'Leaders', 'lead'], ['upgrades.html', 'Upgrades', 'upg'], ['me.html', 'My Character', 'me']];
    return '<header class="top"><div class="wrap"><a class="brand" href="index.html">AEGIS Top 100<small>MIR4</small></a><nav class="tabs">' +
      t.map(x => '<a href="' + x[0] + '"' + (x[2] === active ? ' class="on"' : '') + '>' + x[1] + '</a>').join('') + '</nav></div></header>';
  }
  const footer = () => '<footer>Data is read from in-game screens on the AEGIS private server, so it may lag or contain reading errors. ' +
    'Ranking list power refreshes at 12:00 server time and can differ from profile power. Fan made, not affiliated with Wemade.</footer>';
  function lightbox() {
    const el = document.createElement('div');
    el.className = 'lb'; el.innerHTML = '<span class="x" aria-label="Close">&#215;</span><img alt="" src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==">';
    document.body.appendChild(el);
    el.addEventListener('click', () => el.classList.remove('on'));
    document.addEventListener('click', e => {
      const im = e.target.closest('img[data-zoom]');
      if (im) { el.querySelector('img').src = im.dataset.zoom; el.classList.add('on'); }
    });
  }
  function scanPicker(index, cur, onChange) {
    if (!index.scans.length) return '';
    const opts = index.scans.slice().reverse().map(s => '<option value="' + esc(s.id) + '"' + (s.id === cur ? ' selected' : '') + '>' +
      esc(new Date(s.scanned_at).toLocaleString('en-US', {timeZone: PT, month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'})) + ' (' + s.players + ')</option>').join('');
    setTimeout(() => { const sel = document.getElementById('scanpick'); if (sel) sel.onchange = () => onChange(sel.value); });
    return '<select id="scanpick" aria-label="Scan">' + opts + '</select>';
  }
  // ---- upgrade feed ----
  const TYPES = {power: 'Power', level: 'Level up', class: 'Class change', item_new: 'New item', item_swap: 'Item swap', enhance: 'Enhance',
    grade: 'Grade change', tier: 'Tier change', stats: 'Stat change'};
  const vtxt = v => v === null || v === undefined || v === '' ? '&ndash;' : (typeof v === 'object' ?
    Object.entries(v).map(([k, x]) => esc(k) + ' ' + esc(x)).join(', ') : esc(v));
  const slotName = s => s ? String(s).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase()) : '';
  function pwLine(e) {
    if (!isNum(e.old_power) && !isNum(e.new_power)) return '';
    const d = isNum(e.old_power) && isNum(e.new_power) ? e.new_power - e.old_power : null;
    return '<br><span class="sub">Item power ' + fmt(e.old_power) + ' &rarr; ' + fmt(e.new_power) + '</span>' +
      (d !== null && d !== 0 ? ' <span class="' + (d > 0 ? 'up' : 'down') + '">(' + (d > 0 ? '+' : '') + d.toLocaleString('en-US') + ')</span>' : '');
  }
  function cropFig(src, label) {
    return '<figure>' + (src ? '<img src="' + esc(src) + '" data-zoom="' + esc(src) + '" alt="' + esc(label) + '">' : '<div class="nocrop">No crop</div>') + '<figcaption>' + label + '</figcaption></figure>';
  }
  function eventHTML(e, opts = {}) {
    const low = e.confidence === 'low';
    const t = e.type;
    let line;
    if (t === 'power') {
      const up = isNum(e.delta) && e.delta > 0;
      line = 'Power ' + fmt(e.old) + ' &rarr; <b>' + fmt(e.new) + '</b> ' + (isNum(e.delta) ? '<span class="' + (up ? 'up' : 'down') + '">(' + (up ? '+' : '') + e.delta.toLocaleString('en-US') + (isNum(e.pct) ? ', ' + (up ? '+' : '') + e.pct + '%' : '') + ')</span>' : '');
    } else if (t === 'level') line = 'Level ' + vtxt(e.old) + ' &rarr; <b>' + vtxt(e.new) + '</b>';
    else if (t === 'class') line = 'Class ' + vtxt(e.old) + ' &rarr; <b>' + vtxt(e.new) + '</b>';
    else if (t === 'item_new') line = slotName(e.slot) + ': new item <b>' + vtxt(e.new) + '</b>';
    else if (t === 'item_swap') line = slotName(e.slot) + ': ' + vtxt(e.old) + ' &rarr; <b>' + vtxt(e.new) + '</b>' + pwLine(e);
    else if (t === 'enhance') line = slotName(e.slot) + ' ' + vtxt(e.item) + ': +' + vtxt(e.old) + ' &rarr; <b>+' + vtxt(e.new) + '</b>';
    else if (t === 'grade' || t === 'tier') line = slotName(e.slot) + ' ' + vtxt(e.item) + ': ' + (t === 'grade' ? 'grade' : 'tier') + ' ' + vtxt(e.old) + ' &rarr; <b>' + vtxt(e.new) + '</b>';
    else if (t === 'stats') line = slotName(e.slot) + ' ' + vtxt(e.item) + ': stats rerolled<br><span class="sub">Before: ' + vtxt(e.old) + '</span><br><span class="sub">After: ' + vtxt(e.new) + '</span>';
    else line = esc(t) + ': ' + vtxt(e.old) + ' &rarr; ' + vtxt(e.new);
    const c = e.crops || {};
    const pics = (c.old || c.new) ? '<div class="crops">' + cropFig(c.old, 'Before') + cropFig(c.new, 'After') + '</div>' : '';
    return '<div class="ev' + (low ? ' low' : '') + '" data-type="' + esc(t) + '"><div class="evh"><span class="badge b-type">' + esc(TYPES[t] || t) + '</span>' +
      (low ? ' <span class="badge b-low" title="The scanner is not sure about this one">Low confidence</span>' : '') +
      (opts.noName ? '' : ' <a class="evn" href="player.html?p=' + encodeURIComponent(e.slug) + '">' + esc(e.player || e.slug) + '</a>') +
      '<span class="evt">' + esc(fmtPT(e.ts)) + '</span></div><div class="evb">' + line + '</div>' + pics + '</div>';
  }
  const loadFeed = () => j('data/feed.json').catch(() => ({events: []}));
  // Carried-over gear: items_source names the scan the gear came from, e.g. "2026-12-12 13:45 (carried over)".
  // It is carried when that source is not this scan (compare by time, within 2 h of the scan start).
  function carriedNote(h, scanStart) {
    const src = h && h.items_source;
    if (!src || typeof src !== 'string') return '';
    const marked = /carried over/i.test(src);
    const m = /^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})/.exec(src);
    if (!m) return '';
    const t = new Date(m[1] + 'T' + m[2] + ':' + m[3] + ':00-08:00');
    const start = new Date(scanStart || h.scanned_at);
    if (!marked && isNaN(start)) return '';
    if (!marked && Math.abs(t - start) < 2 * 3600e3) return '';
    const when = t.toLocaleString('en-US', {timeZone: PT, month: 'short', day: 'numeric'}) + ' ' +
      t.toLocaleString('en-US', {timeZone: PT, hour: 'numeric', minute: '2-digit'}) + ' PT';
    return marked ? 'Profile not read in this scan. Profile and gear from the ' + when + ' scan.' : 'Gear from the ' + when + ' scan.';
  }
  function carriedShort(h, scanStart) { return carriedNote(h, scanStart) ? 'Gear carried over' : ''; }
  // Partial gear read: items_source says so, e.g. "2026-12-13 16:38 (partial: armor top not read, 11 of 12)"
  // or "2026-12-13 16:38 armor only (...); accessories kept from published data".
  function partialNote(h) {
    const src = h && h.items_source;
    if (!src || typeof src !== 'string' || carriedNote(h)) return '';
    if (/\bpartial\b/i.test(src)) return 'Some gear was not read this scan.';
    if (/armor only/i.test(src)) return 'Some gear was not read this scan (armor page only; accessories kept from the earlier scan).';
    return '';
  }
  return {carriedNote, carriedShort, partialNote, TYPES, eventHTML, loadFeed, esc, isNum, fmt, show, nc, dash, fmtPT, fmtDay, j, qs, norm, loadIndex, loadScan, prevScanId, powerChange, delta,
    names, nm, nmText, slotKey, dedupeItems, itemsOf, badges, classCell, tempGear, statDefs, leaders, chart, header, footer, lightbox, scanPicker, GLABEL, GROUPS, dig, rankNum};
})();
