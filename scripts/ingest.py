#!/usr/bin/env python3
"""Ingest an AEGIS scan inbox folder into the site data.

Usage: python3 scripts/ingest.py /workspace/aegis-inbox/2026-12-12 [more folders...]
       python3 scripts/ingest.py --rebuild      (rebuild index, latest and players from data/)

Folder names are YYYY-MM-DD (one scan per day) or YYYY-MM-DD_HHMM. Timing always comes from
scanned_at inside the JSON. Safe to rerun: a scan with the same id is replaced, never duplicated.
"""
import glob, hashlib, json, os, re, shutil, sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
SCANS = os.path.join(DATA, 'scans')
RAWP = os.path.join(DATA, 'scanner_history')   # scanner players/<slug>.json, per scan
PLAYERS = os.path.join(DATA, 'players')
IMG = os.path.join(ROOT, 'img')
IMG_INDEX = os.path.join(DATA, 'img_index.json')
KINDS = ['character', 'equip', 'equip_set2', 'train']
ITEM_W = 420   # item popup crops are about 525x570 text screens
PAGES = ['armor', 'accessory']
POSITIONS = ['top-left', 'top-right', 'mid-left', 'mid-right', 'bottom-left', 'bottom-right']
SLOT_RE = re.compile(r'(Secondary Weapon|Weapon|Top|Bottoms|Gloves|Boots)$')
MAX_H = 1100   # px; screenshots are about 630x1000, keep text readable when enlarged
QUALITY = 80


def load(p, default=None):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write('\n')
    os.replace(tmp, p)


# Renamed players: the scanner gives the new name its own slug. Keep the first slug so history,
# images and old links stay on one player. alias slug -> canonical slug.
SLUG_ALIAS = {'bdl-meuperu': 'bdl-megabada', 'teuboga': 'bdl-megabada'}   # BDL MegaBada renamed to BDL MeuPeru (Dec 16) and TEUBOGA (Dec 19)



def is_carried(p):
    return 'carried over' in str(p.get('items_source') or '').lower()


def merge_renamed(players):
    """A renamed player can appear twice in one export: the new name, read in this scan, and the old
    name carried over from an earlier scan. Both map to one slug, so keep one row: the read one if
    there is one, else the first. Names of the dropped rows go to previous_names. Ranks are renumbered."""
    out, at = [], {}
    for p in players:
        s = p['slug']
        if s not in at:
            at[s] = len(out)
            out.append(p)
            continue
        q = out[at[s]]
        keep, drop = (p, q) if (is_carried(q) and not is_carried(p)) else (q, p)
        names = list(keep.get('previous_names') or [])
        for n in [drop.get('name')] + list(drop.get('previous_names') or []):
            if n and n != keep.get('name') and n not in names:
                names.append(n)
        keep = dict(keep)
        if names:
            keep['previous_names'] = names
        out[at[s]] = keep
        print(f"merged renamed player: kept {keep.get('name')}, dropped {drop.get('name')}")
    if len(out) != len(players):
        for i, p in enumerate(out, 1):
            if 'rank' in p:
                p['rank'] = i
    return out

def canon_slug(slug):
    return SLUG_ALIAS.get(slug, slug)


def slugify(name, given=None, rank=None):
    """Use the scanner's slug. Fallback: lowercase a-z0-9 with dashes; a name with no a-z0-9 at all
    becomes name-<first 8 hex of SHA-1 of the UTF-8 name>. No name at all becomes rank-<n>."""
    if given:
        return given
    if not name:
        return f'rank-{rank}' if rank is not None else 'unknown'
    s = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    if not re.search(r'[a-z0-9]', name.lower()):
        s = 'name-' + hashlib.sha1(name.encode('utf-8')).hexdigest()[:8]
    return s


def scan_id_for(folder, export):
    base = os.path.basename(os.path.normpath(folder))
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}_\d{4}', base):
        return base
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', base):
        # Same day, later export: keep the earlier scan of that day and store this one as <day>_<HHMM>.
        prev = load(os.path.join(SCANS, base + '.json'))
        ts = export.get('scanned_at')
        if prev and ts and prev.get('scanned_at') != ts:
            for f in glob.glob(os.path.join(SCANS, base + '_*.json')):
                if (load(f) or {}).get('scanned_at') == ts:
                    return os.path.basename(f)[:-5]
            return datetime.fromisoformat(ts).strftime('%Y-%m-%d_%H%M')
        return base
    ts = export.get('scanned_at')
    if ts:
        d = datetime.fromisoformat(ts)
        return d.strftime('%Y-%m-%d_%H%M')
    raise SystemExit('cannot work out a scan id for ' + folder)


def find_export(folder):
    for name in ('aegis_top100.json', 'aegis_top50.json', 'aegis_scan.json'):
        p = os.path.join(folder, name)
        if os.path.exists(p):
            return p
    js = [p for p in glob.glob(os.path.join(folder, '*.json'))]
    js = [p for p in js if 'players' in (load(p, {}) or {})]
    if js:
        return js[0]
    raise SystemExit('no scan JSON with a players array in ' + folder)


def fpath(folder, rel):
    """Find a file named in the export. The scanner export can arrive with Windows style names, where the
    folder is part of the file name (items\\x.png, players\\x.json) instead of a real subfolder."""
    if not rel:
        return None
    base = os.path.basename(rel.replace('\\', '/'))
    sub = os.path.dirname(rel.replace('\\', '/'))
    cands = [os.path.join(folder, rel), os.path.join(folder, rel.replace('/', '\\')),
             os.path.join(folder, base), os.path.join(folder, 'scans', base)]
    if sub:
        cands += [os.path.join(folder, sub, base), os.path.join(folder, sub + '\\' + base)]
    return next((c for c in cands if os.path.exists(c)), None)


def slot_key(it):
    """Real slot. New exports have slot = weapon, secondary_weapon, necklace and so on (with page_name).
    Old exports had slot 'ring' for every item, so the slot came from item_type."""
    if it.get('page_name') and it.get('slot'):
        return it['slot'].replace('_', ' ').title()
    t = it.get('item_type') or ''
    if t.startswith('Common '):
        return t[7:]
    m = SLOT_RE.search(t)
    return m.group(1) if m else f"{it.get('page')}:{it.get('pos')}"


def dedupe_items(items):
    """Drop identical entries (same set, item type and name), keeping the first. Returns (items, dropped)."""
    seen, out = set(), []
    for it in items or []:
        if it.get('empty'):
            continue            # empty ring slot, nothing to show
        k = (it.get('page_name') or it.get('set'), it.get('slot') if it.get('page_name') else it.get('item_type'), it.get('name'))
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out, len([i for i in (items or []) if not i.get('empty')]) - len(out)


def has_profile(p):
    return any(p.get(k) is not None for k in ('level', 'rankings', 'train', 'train_numeric', 'clan_position'))


def powers(p):
    """Return (list_power, profile_power). Explicit fields win. Otherwise the single
    'power' is treated as profile power when a profile was captured, else list power."""
    lp = p.get('list_power')
    pp = p.get('profile_power')
    if lp is None and pp is None and p.get('power') is not None:
        if has_profile(p):
            pp = p['power']
        else:
            lp = p['power']
    return lp, pp


def convert_images(folder, scan_id, players, img_index):
    try:
        from PIL import Image
    except ImportError:
        print('Pillow missing, images skipped')
        return 0
    n = 0
    for p in players:
        slug = p['slug']
        imgs = p.get('images') or {}
        for kind in KINDS:
            src = imgs.get(kind)
            cands = []
            if src:
                cands += [os.path.join(folder, src), os.path.join(folder, os.path.basename(src))]
            cands.append(os.path.join(folder, f'{slug}_{kind}.png'))
            src = next((c for c in cands if os.path.exists(c)), None)
            if not src:
                continue
            have = img_index.get(slug, {}).get(kind)
            if have and have['scan_id'] > scan_id:
                continue   # a newer scan already provided this picture
            out = os.path.join(IMG, slug, kind + '.webp')
            os.makedirs(os.path.dirname(out), exist_ok=True)
            im = Image.open(src).convert('RGB')
            if im.height > MAX_H:
                im = im.resize((round(im.width * MAX_H / im.height), MAX_H), Image.LANCZOS)
            im.save(out, 'WEBP', quality=QUALITY, method=6)
            img_index.setdefault(slug, {})[kind] = {
                'path': f'img/{slug}/{kind}.webp', 'scan_id': scan_id, 'w': im.width, 'h': im.height}
            n += 1
        # item popup crops: the item's own crop field, else the <slug>_item_<page>_<pos>.png convention
        items = [it for it in (p.get('items') or []) if not it.get('empty')]
        have_items = img_index.get(slug, {}).get('items', {})
        if items and not any(v['scan_id'] > scan_id for v in have_items.values()):
            shutil.rmtree(os.path.join(IMG, slug, 'items'), ignore_errors=True)
            img_index.setdefault(slug, {})['items'] = {}
            for it in items:
                pg = it.get('page_name') or it.get('page')
                if isinstance(pg, int):
                    pg = {1: 'armor', 2: 'accessories'}.get(pg)
                if not pg or not it.get('pos'):
                    continue
                src = fpath(folder, it.get('crop')) or fpath(folder, f"{slug}_item_{pg}_{it['pos']}.png")
                if not src:
                    continue
                key = f"{pg}_{it['pos']}"
                out = os.path.join(IMG, slug, 'items', key + '.webp')
                os.makedirs(os.path.dirname(out), exist_ok=True)
                im = Image.open(src).convert('RGB')
                if im.width > ITEM_W:
                    im = im.resize((ITEM_W, round(im.height * ITEM_W / im.width)), Image.LANCZOS)
                im.save(out, 'WEBP', quality=78, method=6)
                img_index[slug]['items'][key] = {'path': f'img/{slug}/items/{key}.webp', 'scan_id': scan_id}
                n += 1
    return n


def keep_crop(e, side, published):
    """Crop already on the site for this event and side, if any."""
    saved = os.path.join(IMG, '_feed', f"{e.get('id')}_{side}.webp")
    if os.path.exists(saved):
        return f"img/_feed/{e.get('id')}_{side}.webp"
    prev = ((published.get(e.get('id')) or {}).get('crops') or {}).get(side)
    if prev and os.path.exists(os.path.join(ROOT, prev)):
        return prev
    return None


def ingest_feed(folder):
    src = os.path.join(folder, 'aegis_feed.json')
    feed = load(src)
    if feed is None:
        print('no aegis_feed.json, feed unchanged')
        return 0
    try:
        from PIL import Image
    except ImportError:
        Image = None
    # never delete crops that are already saved: img/_feed is kept as is, and an event whose crop the
    # export leaves out keeps the crop already published (last build wiped 30 older crops this way)
    os.makedirs(os.path.join(IMG, '_feed'), exist_ok=True)
    published = {e.get('id'): e for e in (load(os.path.join(DATA, 'feed.json'), {}) or {}).get('events', [])}
    n = 0
    kept = 0
    for e in feed.get('events', []):
        # renamed player: point new events at the canonical slug so they link to the same player page.
        # The event's player name is left as the export has it.
        if e.get('slug') in SLUG_ALIAS:
            e['slug'] = SLUG_ALIAS[e['slug']]
        crops = e.get('crops') or {}
        for side in ('old', 'new'):
            rel = crops.get(side)
            if not rel:
                crops[side] = keep_crop(e, side, published)
                kept += bool(crops[side])
                continue
            s = fpath(folder, rel)
            if not s or Image is None:
                crops[side] = keep_crop(e, side, published)
                kept += bool(crops[side])
                continue
            out = os.path.join(IMG, '_feed', f"{e['id']}_{side}.webp")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            im = Image.open(s).convert('RGB')
            if im.width > ITEM_W:
                im = im.resize((ITEM_W, round(im.height * ITEM_W / im.width)), Image.LANCZOS)
            im.save(out, 'WEBP', quality=78, method=6)
            crops[side] = f"img/_feed/{e['id']}_{side}.webp"
            n += 1
        if 'crops' in e or crops:
            e['crops'] = crops
    save(os.path.join(DATA, 'feed.json'), feed)
    print(f'feed: {len(feed.get("events", []))} events, {n} crops, {kept} kept from before')
    return n


def ingest(folder):
    folder = os.path.abspath(folder)
    exp_path = find_export(folder)
    export = load(exp_path)
    sid = scan_id_for(folder, export)
    for p in export.get('players', []):
        p['slug'] = canon_slug(slugify(p.get('name'), p.get('slug'), p.get('rank')))
    export['players'] = merge_renamed(export.get('players', []))
    export.setdefault('scan_id', sid)
    save(os.path.join(SCANS, sid + '.json'), export)
    # scanner per-player history files
    hp = sorted(glob.glob(os.path.join(folder, 'players', '*.json')) + glob.glob(os.path.join(folder, 'players\\*.json')))
    if hp:
        dst = os.path.join(RAWP, sid)
        shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst)
        for f in hp:
            shutil.copy2(f, os.path.join(dst, os.path.basename(f.replace('\\', '/'))))
    img_index = load(IMG_INDEX, {})
    n = convert_images(folder, sid, export.get('players', []), img_index)
    save(IMG_INDEX, img_index)
    ingest_feed(folder)
    print(f'scan {sid}: {len(export.get("players", []))} players, {len(hp)} history files, {n} images')
    return sid


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


GROUP_LABEL = {'training': 'Training', 'solitude': 'Solitude', 'conquests': 'Conquests', 'mystique': 'Mystique',
               'potential': 'Potential', 'cosmic_harmony': 'Cosmic Harmony',
               'divine_dragon_descent': 'Divine Dragon Descent', 'divine_chart': 'Divine Chart'}


def flat_train(tn, prefix=''):
    out = {}
    if not isinstance(tn, dict):
        return out
    for k, v in tn.items():
        key = f'{prefix}{k}'
        if isinstance(v, dict):
            out.update(flat_train(v, GROUP_LABEL.get(key, key) + ': '))
        elif num(v) is not None:
            out[key] = v
    return out


def entry_from_scan(p, scan):
    lp, pp = powers(p)
    e = {k: p.get(k) for k in (
        'rank', 'level', 'class', 'main_class', 'class_switch', 'possible_leveling_alt', 'clan',
        'clan_position', 'alias', 'rankings', 'train', 'train_numeric', 'equip_sets', 'temp_items',
        'suspect_temp_gear', 'gear_anomaly', 'is_me', 'best_power', 'best_power_at', 'last_seen_rank',
        'last_seen_rank_date', 'page_power', 'ring_pages', 'items_source', 'items_partial_scan')}
    items, dropped = dedupe_items(p.get('items'))
    gear = [{'set': it.get('page_name') or it.get('set'), 'slot': slot_key(it), 'name': it.get('name'), 'enhance': it.get('enhance'),
             'power': it.get('power')} for it in items]
    e.update(scan_id=scan['scan_id'], scanned_at=p.get('scanned_at') or scan.get('scanned_at'),
             read_at=p.get('read_at'), list_power=lp, profile_power=pp, power=p.get('power'),
             items=items or None, items_deduped=dropped, gear=gear or None)
    return e


def diff_entries(a, b):
    """Human readable changes from history entry a to b."""
    ch = []
    def add(label, x, y, better_low=False):
        if x is None or y is None or x == y:
            return
        d = y - x if num(x) is not None and num(y) is not None else None
        ch.append({'stat': label, 'from': x, 'to': y, 'delta': d,
                   'better': None if d is None else ((d < 0) if better_low else (d > 0))})
    if a.get('last_seen_rank_date') != b.get('last_seen_rank_date'):
        add('In-game rank', a.get('last_seen_rank'), b.get('last_seen_rank'), True)
    add('Best power', a.get('best_power'), b.get('best_power'))
    add('Level', a.get('level'), b.get('level'))
    add('Power (list)', a.get('list_power'), b.get('list_power'))
    add('Power (profile)', a.get('profile_power'), b.get('profile_power'))
    for f in ('class', 'clan', 'clan_position'):
        if a.get(f) and b.get(f) and a[f] != b[f]:
            ch.append({'stat': f.replace('_', ' ').title(), 'from': a[f], 'to': b[f], 'delta': None, 'better': None})
    ga = {(g['set'], g['slot']): g for g in a.get('gear') or []}
    for g in b.get('gear') or []:
        o = ga.get((g['set'], g['slot']))
        if not o:
            continue
        if o.get('name') != g.get('name'):
            ch.append({'stat': 'Gear ' + g['slot'], 'from': o.get('name'), 'to': g.get('name'), 'delta': None, 'better': None})
        else:
            add(f"Gear {g['slot']} enhance ({g['name']})", o.get('enhance'), g.get('enhance'))
            add(f"Gear {g['slot']} power ({g['name']})", o.get('power'), g.get('power'))
    ta, tb = flat_train(a.get('train_numeric')), flat_train(b.get('train_numeric'))
    for k in sorted(set(ta) & set(tb)):
        add(k, ta[k], tb[k])
    return ch


def rebuild():
    scans = []
    for f in sorted(glob.glob(os.path.join(SCANS, '*.json'))):
        s = load(f)
        sid = os.path.basename(f)[:-5]
        s['scan_id'] = sid
        for q in s.get('players', []):
            q['slug'] = canon_slug(q.get('slug'))
        s['players'] = merge_renamed(s.get('players', []))
        scans.append(s)
    scans.sort(key=lambda s: s['scan_id'])
    index = {'server': scans[-1].get('server', 'AEGIS') if scans else 'AEGIS', 'order': 'best_power', 'scans': [{
        'id': s['scan_id'], 'scanned_at': s.get('scanned_at'), 'players': len(s.get('players', [])),
        'has_me': any(p.get('is_me') for p in s.get('players', [])),
        'file': f'data/scans/{s["scan_id"]}.json'} for s in scans]}
    index['latest'] = scans[-1]['scan_id'] if scans else None
    save(os.path.join(DATA, 'index.json'), index)
    if scans:
        save(os.path.join(DATA, 'latest.json'), scans[-1])

    img_index = load(IMG_INDEX, {})
    people = {}
    for s in scans:
        sid = s['scan_id']
        sh = {}
        for f in glob.glob(os.path.join(RAWP, sid, '*.json')):
            h = load(f) or {}
            sh[canon_slug(h.get('slug') or os.path.basename(f)[:-5])] = h
        for p in s.get('players', []):
            slug = p['slug']
            rec = people.setdefault(slug, {'slug': slug, 'name': p.get('name'), 'names': [], 'hist': {}, 'scanner': {}})
            rec['name'] = p.get('name') or rec['name']
            if p.get('name') and p['name'] not in rec['names']:
                rec['names'].append(p['name'])
            for prev in p.get('previous_names') or []:
                if prev not in rec['names']:
                    rec['names'].insert(0, prev)
            e = entry_from_scan(p, s)
            rec['hist'][sid] = e
            rec['last'] = p
        for slug, h in sh.items():
            rec = people.setdefault(slug, {'slug': slug, 'name': h.get('name'), 'names': [], 'hist': {}, 'scanner': {}})
            rec['scanner'] = h
            for he in h.get('history') or []:
                hsid = he.get('scan_id')
                if not hsid:
                    continue
                if hsid in rec['hist']:
                    continue     # the export itself is newer than the scanner's single-entry history files
                # the scanner names a scan by day (2026-12-13) while our id can carry a time (2026-12-13_1025):
                # same scanned_at means the same scan, so don't add it twice
                # (players read in the later 4:48 PM run carry that run's start, 16:48:39, which is our read_at)
                if he.get('scanned_at') and any(he.get('scanned_at') in (x.get('scanned_at'), x.get('read_at')) for x in rec['hist'].values()):
                    continue
                # a resumed scan (Dec 15: started 8:20, resumed 8:59) has scanned_at = resume time on the site,
                # while the scanner history keeps the original start; the profile read_at is the same read
                if he.get('read_at') and any(he.get('read_at') == x.get('read_at') for x in rec['hist'].values()):
                    continue
                base = {}
                merged = dict(base)
                for k, v in he.items():   # prefer the scanner's history values when given
                    if k in ('images', 'items', 'gear', 'items_deduped'):
                        continue   # ours are deduped; images come from img_index
                    if v is not None or k not in merged:
                        merged[k] = v
                if 'list_power' not in merged or ('power' in he and base == {}):
                    lp, pp = powers(he)
                    merged.setdefault('list_power', lp)
                    merged.setdefault('profile_power', pp)
                merged['scan_id'] = hsid
                rec['hist'][hsid] = merged

    os.makedirs(PLAYERS, exist_ok=True)
    keep = set()
    for slug, rec in people.items():
        hist = [rec['hist'][k] for k in sorted(rec['hist'])]
        changes = []
        for a, b in zip(hist, hist[1:]):
            c = diff_entries(a, b)
            if c:
                changes.append({'from_scan': a['scan_id'], 'to_scan': b['scan_id'],
                                'scanned_at': b.get('scanned_at'), 'changes': c})
        bp = None
        for h in hist:
            for v, at in ((h.get('best_power'), h.get('best_power_at')), (h.get('profile_power'), h.get('read_at') or h.get('scanned_at'))):
                if isinstance(v, (int, float)) and (bp is None or v > bp[0]):
                    bp = (v, at)
        last = rec.get('last') or {}
        sc = rec.get('scanner') or {}
        classes = []
        for h in hist:
            if h.get('class') and (not classes or classes[-1]['class'] != h['class']):
                classes.append({'class': h['class'], 'scan_id': h['scan_id']})
        for h in hist[:-1]:          # full item details only for the newest scan; the scan files keep the rest
            h.pop('items', None)
        out = {
            'name': rec['name'], 'slug': slug, 'names_seen': rec['names'],
            'is_me': bool(last.get('is_me')),
            'best_power': bp[0] if bp else None, 'best_power_at': bp[1] if bp else None,
            'main_class': last.get('main_class', sc.get('main_class')),
            'class_switch': last.get('class_switch', sc.get('class_switch')),
            'possible_leveling_alt': last.get('possible_leveling_alt', sc.get('possible_leveling_alt')),
            'gear_anomaly': last.get('gear_anomaly', sc.get('gear_anomaly')),
            'class_history': classes,
            'images': img_index.get(slug, {}),
            'history': hist,
            'changes': changes,
            'scanner_changes': sc.get('changes') or [],
        }
        save(os.path.join(PLAYERS, slug + '.json'), out)
        keep.add(slug + '.json')
    for alias, canon in SLUG_ALIAS.items():
        if canon + '.json' in keep:
            save(os.path.join(PLAYERS, alias + '.json'), {'redirect': canon})
            keep.add(alias + '.json')
    for f in os.listdir(PLAYERS):
        if f.endswith('.json') and f not in keep:
            os.remove(os.path.join(PLAYERS, f))
    # drop pictures of players that are in no scan any more (e.g. a removed sample)
    for slug in list(img_index):
        if slug not in people:
            del img_index[slug]
    save(IMG_INDEX, img_index)
    if os.path.isdir(IMG):
        for d in os.listdir(IMG):
            if d not in people and not d.startswith('_'):
                shutil.rmtree(os.path.join(IMG, d), ignore_errors=True)
    print(f'rebuilt: {len(scans)} scans, {len(people)} players')


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    for a in args:
        if a != '--rebuild':
            ingest(a)
    rebuild()
