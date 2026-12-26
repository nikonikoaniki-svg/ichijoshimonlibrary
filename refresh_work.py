"""Refresh a single registered note article using public page metadata only."""
import argparse
import datetime as dt
import json
import re
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
import update

ID = re.compile(r'n[0-9a-f]+', re.I)

def article_id(value):
    m = update.URL.fullmatch(value.strip())
    return m[1].lower() if m else None

def select_work(target, data):
    target = target.strip()
    if not target:
        raise ValueError('作品名、記事IDまたはURLを指定してください')
    key = article_id(target) or (target.lower() if ID.fullmatch(target) else None)
    if key:
        if key not in data:
            raise ValueError('未登録の作品です。新規追加は通常のRSSまたは全件同期を使用してください')
        return data[key]
    if '://' in target or target.startswith('note.com/'):
        raise ValueError('一条詩紋のnote記事URLを指定してください')
    q = update.normalize(target).casefold()
    exact = [w for w in data.values() if update.normalize(w['t']).casefold() == q]
    candidates = exact or [w for w in data.values() if q in update.normalize(w['t']).casefold()]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError('該当作品なし。タイトル変更済みの場合はURLを指定してください')
    print('複数候補があります。次のいずれかのURLを指定してください。')
    for w in candidates[:20]:
        print(' 候補:', json.dumps(w['t'], ensure_ascii=False), w['u'])
    raise ValueError(f'{len(candidates)}件が一致しました。URLで1件に絞ってください')

class Metadata(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.canonical = []
    def handle_starttag(self, tag, attrs):
        a = {k.lower(): v or '' for k, v in attrs}
        if tag == 'link' and 'canonical' in a.get('rel','').lower().split():
            self.canonical.append(a.get('href',''))
        if tag == 'meta':
            key = (a.get('property') or a.get('name') or '').lower()
            value = a.get('content','').strip()
            if key and value:
                self.meta.setdefault(key, []).append(value)

def parse_head(raw, expected):
    # Only use the head. Do not save the page or inspect/paywall body text.
    match = re.search(br'</head\s*>', raw, re.I)
    if not match:
        raise ValueError('公開ページのメタデータを取得できませんでした')
    parser = Metadata()
    parser.feed(raw[:match.start()].decode('utf-8', errors='replace'))
    m = parser.meta
    identities = parser.canonical + m.get('og:url', [])
    if not identities or any(article_id(v) != expected for v in identities):
        raise ValueError('ページの記事IDを確認できません。既存データを保持します')
    titles = set(m.get('og:title', []))
    if len(titles) != 1:
        raise ValueError('公開タイトルを一意に取得できません')
    title = titles.pop()
    # note may append the account's display name to the OGP title.
    title = re.sub(r'\s*[｜|]\s*一条[\s　]*詩紋(?:\s*[｜|]\s*note)?\s*$', '', title).strip()
    if not title or len(title) > 1000 or '\ufffd' in title or any(ord(c)<32 for c in title):
        raise ValueError('タイトルが不正です')
    dates = set()
    for value in m.get('article:published_time', []):
        try:
            date = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
            if date.tzinfo:
                dates.add(date.astimezone(update.JST).strftime('%Y-%m-%dT%H:%M:%S'))
        except ValueError:
            pass
    images = {update.cover_url(v) for v in m.get('og:image', [])}
    images.discard('')
    return {'title':title, 'published_at':next(iter(dates)) if len(dates)==1 else None,
            'cover':next(iter(images)) if len(images)==1 else None}

class SameArticleRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, expected):
        self.expected = expected
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if article_id(newurl) != self.expected:
            raise ValueError('別ページへの転送を拒否しました')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch_metadata(work):
    key = work['id']
    url = f'https://note.com/masteraniki/n/{key}'
    opener = urllib.request.build_opener(SameArticleRedirect(key))
    req = urllib.request.Request(url, headers={'User-Agent':update.COVER_UA, 'Accept':'text/html'})
    with opener.open(req, timeout=20) as response:
        if article_id(response.geturl()) != key or response.status != 200:
            raise ValueError('記事の公開状態を確認できません')
        raw = b''
        while len(raw) < 2_000_000:
            chunk = response.read(16384)
            if not chunk:
                break
            raw += chunk
            if re.search(br'</head\s*>', raw, re.I):
                break
    return parse_head(raw, key)

def propose(work, metadata, cache_entry, override):
    new = dict(work)
    new['t'] = metadata['title']
    if new['t'] != work['t'] and 'n' not in override:
        number = re.search(r'(?:#|第)\s*(\d+)', update.normalize(new['t']))
        new['n'] = int(number[1]) if number else None
    if metadata['published_at']:
        new['published_at'] = metadata['published_at']
        new['d'] = new['published_at'][:10]
    # Never silently downgrade an existing warning or change manual overrides.
    rank = {'general':0,'review':1,'adult':2}
    detected = update.severity(new['t'], new['s'])
    if rank[detected] > rank[new['a']]:
        if 'a' in override:
            raise ValueError('新しい題名に閲覧注意の可能性があります。手動設定を確認してから更新してください')
        new['a'] = detected
    new.update(override)
    new_cover = cache_entry
    if new['a'] != 'general':
        new_cover = None
    elif metadata['cover'] and metadata['cover'] != (cache_entry or {}).get('url'):
        new_cover = {'url':metadata['cover'], 'checked':dt.datetime.now(update.JST).date().isoformat(), 'retry':False}
    update.validate(new)
    return new, new_cover

def run(target, apply=False, fetch=fetch_metadata):
    rows = update.load(update.ROOT/'works.json', [])
    data = {w['id']:w for w in rows}
    if not rows or len(data)!=len(rows):
        raise ValueError('蔵書データが不正です')
    work = select_work(target, data)
    # Existing source catalogue and generated cover cache are the baseline.
    cache = update.previous_covers(update.ROOT/'index.html')
    override = update.load(update.ROOT/'overrides.json', {}).get(work['id'], {})
    if not set(override) <= {'a','c','s','k','m','n','p'}:
        raise ValueError('手動設定に不正な項目があります')
    metadata = fetch(work)
    new, new_cover = propose(work, metadata, cache.get(work['id']), override)
    print('対象:', work['u'])
    labels={'t':'タイトル','n':'話数','published_at':'公開日時','d':'公開日','a':'閲覧注意区分'}
    changes=[]
    for field in new:
        if work[field] != new[field]:
            changes.append((labels.get(field,field),work[field],new[field]))
    old_url=(cache.get(work['id']) or {}).get('url') or None
    new_url=(new_cover or {}).get('url') or None
    if old_url != new_url:
        changes.append(('見出し画像URL',old_url,new_url))
    for label, before, after in changes:
        print(f'{label}: {json.dumps(before,ensure_ascii=False)} → {json.dumps(after,ensure_ascii=False)}')
    if not metadata['published_at']:
        print('公開日時は取得できなかったため保持しました')
    if not metadata['cover'] and new['a']=='general':
        print('有効な画像URLを取得できなかったため従来の画像情報を保持しました')
    if not changes:
        print('変更なし。データは書き換えません')
        return False
    if not apply:
        print('差分確認のみ。公開データは変更していません')
        return False
    data[work['id']] = new
    if new_cover is None:
        cache.pop(work['id'],None)
    else:
        cache[work['id']] = new_cover
    update.build(data,cover_cache=cache)
    print('指定作品の最新情報を反映しました')
    return True

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target',help='登録済み作品名、記事ID、note URL')
    parser.add_argument('--apply',action='store_true',help='差分を保存。省略時は確認のみ')
    args=parser.parse_args()
    try:
        run(args.target,args.apply)
    except (ValueError,OSError,urllib.error.URLError) as e:
        parser.exit(1,f'更新を中止: {e}\n')
if __name__=='__main__':
    main()
