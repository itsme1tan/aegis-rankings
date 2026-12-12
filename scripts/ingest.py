#!/usr/bin/env python3
"""Ingest an AEGIS scan inbox folder into the site data.

Usage: python3 scripts/ingest.py /workspace/aegis-inbox/2026-12-11_2307 [more folders...]
       python3 scripts/ingest.py --rebuild      (rebuild index, latest and players from data/)

Safe to rerun. A scan with the same id is replaced, never duplicated.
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


def slugify(name, given=None):
    if given:
        return given
    s = re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-')
    if not s:
        s = 'name-' + hashlib.sha1((name or '').encode('utf-8')).hexdigest()[:8]
    return s


def scan_id_for(folder, export):
    base = os.path.basename(os.path.normpath(folder))
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}_\d{4}', base):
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
    return n


def ingest(folder):
    folder = os.path.abspath(folder)
    exp_path = find_export(folder)
    export = load(exp_path)
    sid = scan_id_for(folder, export)
    for p in export.get('players', []):
        p['slug'] = slugify(p.get('name'), p.get('slug'))
    export.setdefault('scan_id', sid)
    save(os.path.join(SCANS, sid + '.json'), export)
    # scanner per-player history files
    hp = sorted(glob.glob(os.path.join(folder, 'players', '*.json')))
    if hp:
        dst = os.path.join(RAWP, sid)
        shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst)
        for f in hp:
            shutil.copy2(f, dst)
    img_index = load(IMG_INDEX, {})
    n = convert_images(folder, sid, export.get('players', []), img_index)
    save(IMG_INDEX, img_index)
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
        'suspect_temp_gear', 'gear_anomaly', 'is_me')}
    e.update(scan_id=scan['scan_id'], scanned_at=p.get('scanned_at') or scan.get('scanned_at'),
             list_power=lp, profile_power=pp, power=p.get('power'))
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
    add('Rank', a.get('rank'), b.get('rank'), True)
    add('Level', a.get('level'), b.get('level'))
    add('Power (list)', a.get('list_power'), b.get('list_power'))
    add('Power (profile)', a.get('profile_power'), b.get('profile_power'))
    for f in ('class', 'clan', 'clan_position'):
        if a.get(f) and b.get(f) and a[f] != b[f]:
            ch.append({'stat': f.replace('_', ' ').title(), 'from': a[f], 'to': b[f], 'delta': None, 'better': None})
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
        scans.append(s)
    scans.sort(key=lambda s: s['scan_id'])
    index = {'server': scans[-1].get('server', 'AEGIS') if scans else 'AEGIS', 'scans': [{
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
            sh[h.get('slug') or os.path.basename(f)[:-5]] = h
        for p in s.get('players', []):
            slug = p['slug']
            rec = people.setdefault(slug, {'slug': slug, 'name': p.get('name'), 'names': [], 'hist': {}, 'scanner': {}})
            rec['name'] = p.get('name') or rec['name']
            if p.get('name') and p['name'] not in rec['names']:
                rec['names'].append(p['name'])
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
                base = rec['hist'].get(hsid, {})
                merged = dict(base)
                for k, v in he.items():   # prefer the scanner's history values when given
                    if k == 'images':
                        continue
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
        last = rec.get('last') or {}
        sc = rec.get('scanner') or {}
        classes = []
        for h in hist:
            if h.get('class') and (not classes or classes[-1]['class'] != h['class']):
                classes.append({'class': h['class'], 'scan_id': h['scan_id']})
        out = {
            'name': rec['name'], 'slug': slug, 'names_seen': rec['names'],
            'is_me': bool(last.get('is_me')),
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
    for f in os.listdir(PLAYERS):
        if f.endswith('.json') and f not in keep:
            os.remove(os.path.join(PLAYERS, f))
    print(f'rebuilt: {len(scans)} scans, {len(people)} players')


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    for a in args:
        if a != '--rebuild':
            ingest(a)
    rebuild()
