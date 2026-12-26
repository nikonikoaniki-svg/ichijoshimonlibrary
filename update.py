"""Build the standalone catalogue from public metadata. Python 3.11+, no packages."""
import argparse, datetime as dt, os, time, urllib.error, urllib.parse, email.utils, html, json, re, unicodedata, urllib.request, xml.etree.ElementTree as ET, zipfile
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parent
RSS='https://note.com/masteraniki/rss'
URL=re.compile(r'https://note\.com/masteraniki/n/(n[0-9a-f]+)(?:[/?#].*)?$',re.I)
WP='{http://wordpress.org/export/1.2/}'
CONTENT='{http://purl.org/rss/1.0/modules/content/}encoded'
JST=dt.timezone(dt.timedelta(hours=9))
ADULT=('深淵の悦び','禁断の愛と服従','支配のルージュ','無垢の終焉','若き帝王とメイドの微熱','淫紋','禁忌のクリスマス','秘密のアカウント','主への目覚め','春の嵐、絹の檻','妄想調教','妄想手帖','黒頁館','仮面の下で','返せない鍵','名前で呼ばれた夜')
REVIEW=('雨宿りの館','夫の知らない美容室','メンバーシップ','成人向け','官能','R18','R-18','18禁')
FIELDS=('id','t','u','d','c','s','k','m','n','p','a','published_at')
def load(path,default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default
def normalize(t): return unicodedata.normalize('NFKC',t)
def severity(t,s,body=''):
    x=normalize(t+' '+s)
    if any(normalize(a) in x for a in ADULT) or re.search(r'成人向け|官能小説|R[- ]?18|18禁|閲覧注意',x,re.I): return 'adult'
    if any(normalize(a) in x for a in REVIEW) or re.search(r'成人向け|官能小説|R[- ]?18|18禁|閲覧注意',normalize(body),re.I): return 'review'
    return 'general'
def classify(t,existing):
    x=normalize(t)
    pairs=[('眠れぬ千の物語','ショートショート'),('眠れぬ夜の物語','ショートショート'),('眠れぬ夜のショートショート','ショートショート'),('54字の物語','54字の物語'),('LAST ZERO','LAST ZERO'),('LASTZERO','LAST ZERO'),('ラストゼロ','LAST ZERO'),('しあわせ僧','ことば遊び'),('写真で一句','俳句'),('思いのままに、わくわく川柳','川柳'),('川柳','川柳'),('一条詩紋の童話館','童話'),('一条詩紋のアプリ横丁','ゲーム・アプリ')]
    for s,c in pairs:
        if normalize(s).lower() in x.lower():
            if c=='ショートショート':s='眠れぬ千の物語'
            if c=='LAST ZERO':s='LAST ZERO'
            if s=='しあわせ僧':s='しあわせ僧の今日のひとこと'
            if s=='写真で一句':s='写真で一句 のびのび俳句'
            if c=='54字の物語' and '謎解き' in x:c='謎解き・クイズ'
            return c,s
    for a in ADULT:
        if normalize(a) in x:return '成人向け',a
    for s,c in sorted(existing.items(),key=lambda p:-len(p[0])):
        if s not in ('その他','公開前要確認') and normalize(s) in x:return c,s
    if 'なぞなぞ' in x or '謎解き' in x:return '謎解き・クイズ','その他'
    return 'その他・未分類','その他'
def record(id,t,d,body,old,series,rss=False):
    if old:
        w=dict(old);w.update(t=t,d=d)
        # A title renumbered on note must also be renumbered in series sorting.
        if t != old['t']:
            num=re.search(r'(?:#|第)\s*(\d+)',normalize(t))
            w['n']=int(num[1]) if num else None
        # Repair the previously unrecognised compact LASTZERO spelling.
        if w['c']=='その他・未分類' and w['s']=='その他' and re.search(r'LAST\s*ZERO',normalize(t),re.I):
            w['c'],w['s']='LAST ZERO','LAST ZERO'
        if w['c']=='公開前要確認':
            w['c']='成人向け' if severity(t,w['s'])=='adult' else 'その他・未分類'
        a=severity(t,w['s'],body)
        if w.get('a') in ('adult','review') and a=='general':a=w['a']
        if old['c']=='公開前要確認' and a=='general':a='review'
        w['a']=a
        if not rss and a!='adult':
            plain=html.unescape(re.sub(r'<[^>]*>','',body))
            if plain:w['m']=max(1,round(len(plain)/500))
        return w
    c,s=classify(t,series)
    a=severity(t,s,body)
    if rss and a=='general' and s not in ('眠れぬ千の物語','54字の物語','LAST ZERO','しあわせ僧の今日のひとこと','一条詩紋の童話館','写真で一句 のびのび俳句','思いのままに、わくわく川柳','透明な猫'):a='review' # 既知の一般向けシリーズ以外は確認まで注意
    if a=='adult':c='成人向け'
    num=re.search(r'(?:#|第)\s*(\d+)',normalize(t))
    plain=html.unescape(re.sub(r'<[^>]*>','',body))
    return dict(id=id,t=t,u=f'https://note.com/masteraniki/n/{id}',d=d,c=c,s=s,k=[],m=max(1,round(len(plain)/500)) if plain and not rss else None,n=int(num[1]) if num else None,p=bool(re.search(r'有料|メンバーシップ限定',t)),a=a)
def read_items(path):
    if path.suffix.lower()=='.zip':
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.endswith('.xml'):
                    yield from ET.fromstring(z.read(n)).findall('./channel/item')
    else:yield from ET.parse(path).getroot().findall('./channel/item')
def import_exports(paths,old):
    series={w['s']:w['c'] for w in old.values() if w['c']!='公開前要確認'}
    result={}; seen=0; drafts=0
    for path in paths:
        for item in read_items(path):
            seen+=1
            if item.findtext(WP+'status')!='publish' or item.findtext(WP+'post_type')!='post':
                drafts+=1;continue
            match=URL.fullmatch(item.findtext('link',''))
            if not match:raise ValueError('公開記事のURLが不正です')
            id=match[1]
            if id in result:raise ValueError('重複ID: '+id)
            result[id]=record(id,item.findtext('title',''),item.findtext(WP+'post_date','')[:10],item.findtext(CONTENT,'') or '',old.get(id),series)
            result[id]['published_at']=item.findtext(WP+'post_date','').replace(' ','T')
    if not result:raise ValueError('公開記事がありません')
    print(f'XML: {seen}件中、公開 {len(result)}件、除外 {drafts}件')
    return result
def merge_rss(raw,old):
    root=ET.fromstring(raw)
    items=root.findall('./channel/item')
    if not items:raise ValueError('RSSに記事がありません')
    series={w['s']:w['c'] for w in old.values()}
    result=dict(old);added=0;valid=0
    for i in items:
        match=URL.fullmatch(i.findtext('link','').strip())
        if not match:continue
        valid+=1;id=match[1]
        if id in result:
            if not result[id].get('published_at'):
                result[id]['published_at']=email.utils.parsedate_to_datetime(i.findtext('pubDate','')).astimezone(JST).strftime('%Y-%m-%dT%H:%M:%S')
            continue
        t=i.findtext('title','').strip()
        date=email.utils.parsedate_to_datetime(i.findtext('pubDate',''))
        if not t or date.tzinfo is None:raise ValueError('RSSのタイトルまたは日時が不正')
        result[id]=record(id,t,date.astimezone(JST).date().isoformat(),i.findtext('description','') or '',None,series,True)
        result[id]['published_at']=date.astimezone(JST).strftime('%Y-%m-%dT%H:%M:%S')
        added+=1
    if not valid:raise ValueError('対象アカウントの記事がRSSにありません')
    print(f'RSS: 対象 {valid}件、新規 {added}件、総数 {len(result)}件')
    return result
def validate(w):
    if set(w)!=set(FIELDS) or not URL.fullmatch(w['u']) or w['u'].split('/')[-1]!=w['id'] or not w['t'] or w['a'] not in ('general','adult','review'):raise ValueError('データ形式不正: '+str(w.get('id')))
    dt.date.fromisoformat(w['d'])
def write_atomic(path,content):
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(content,encoding='utf-8');tmp.replace(path)

# Covers are cached in generated index.html, not in works.json. This keeps the
# existing author-management app and catalogue schema compatible.
COVER_TAG='<script id="cover-data" type="application/json">'
COVER_MEDIA='{http://search.yahoo.com/mrss/}thumbnail'
COVER_LIMIT=32
COVER_UA='ShimonLibrary/3.0 (public catalogue cover metadata)'
def cover_url(value):
    if not isinstance(value,str) or not value or len(value)>2048:return ''
    if any(ord(c)<32 or c in '<>"\'' for c in value):return ''
    try:
        p=urllib.parse.urlsplit(value)
        if p.scheme!='https' or p.netloc!='assets.st-note.com':return ''
        if not p.path.startswith(('/img/','/production/uploads/images/')):return ''
    except ValueError:return ''
    return value
def previous_covers(path):
    if not path.exists():return {}
    try:
        content=path.read_text(encoding='utf-8')
        raw=content.split(COVER_TAG,1)[1].split('</script>',1)[0]
        d=json.loads(raw)
        if not isinstance(d,dict):return {}
        result={}
        for id,value in d.items():
            if not re.fullmatch(r'n[0-9a-f]+',id) or not isinstance(value,dict):continue
            stamp=value.get('checked')
            if not isinstance(stamp,str):continue
            try:dt.date.fromisoformat(stamp)
            except ValueError:continue
            result[id]={'url':cover_url(value.get('url')),'checked':stamp,'retry':bool(value.get('retry',False))}
        return result
    except (ValueError,IndexError,OSError):return {}
def rss_cover_map(raw):
    result={}
    for item in ET.fromstring(raw).findall('./channel/item'):
        match=URL.fullmatch(item.findtext('link','').strip())
        if not match:continue
        thumb=item.find(COVER_MEDIA)
        if thumb is None:continue
        url=cover_url((thumb.get('url') or thumb.text or '').strip())
        if url:result[match[1]]=url
    return result
class CoverMeta(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.url=''
    def handle_starttag(self,tag,attrs):
        if tag.lower()!='meta':return
        a=dict(attrs)
        if (a.get('property') or a.get('name') or '').lower()=='og:image':
            self.url=self.url or cover_url(a.get('content'))
def page_cover(url):
    if not URL.fullmatch(url):raise ValueError('invalid note link')
    req=urllib.request.Request(url,headers={'User-Agent':COVER_UA,'Accept':'text/html'})
    with urllib.request.urlopen(req,timeout=8) as r:
        if not URL.fullmatch(r.geturl()) or URL.fullmatch(r.geturl())[1]!=URL.fullmatch(url)[1]:
            raise ValueError('redirect outside article')
        parser=CoverMeta()
        # Read only metadata from the beginning of the page; never save body.
        raw=b''
        while len(raw)<1024*1024:
            chunk=r.read(16384)
            if not chunk:break
            raw+=chunk
            if b'</head>' in raw.lower():break
        head=raw.decode('utf-8',errors='replace').split('</head>',1)[0]
        parser.feed(head)
        return parser.url
def refresh_covers(data,cache,raw=None,fetch_pages=False):
    today=dt.datetime.now(JST).date()
    eligible={i:w for i,w in data.items() if w.get('a')=='general'}
    cache={i:v for i,v in cache.items() if i in eligible}
    stamp=today.isoformat()
    if raw is not None:
        try:
            for id,url in rss_cover_map(raw).items():
                if id in eligible:cache[id]={'url':url,'checked':stamp,'retry':False}
        except (ET.ParseError,ValueError):print('Cover RSS parse failed; keeping cached images')
    if fetch_pages:
        def stale(i):
            if i not in cache:return True
            v=cache[i]
            return (today-dt.date.fromisoformat(v['checked'])).days >= (1 if v.get('retry') else 30)
        ordered=sorted(eligible,key=lambda i:(eligible[i]['d'],eligible[i].get('published_at') or '',i),reverse=True)
        pending=[i for i in ordered if stale(i)]
        for i in pending[:COVER_LIMIT]:
            try:
                url=page_cover(eligible[i]['u'])
                cache[i]={'url':url,'checked':stamp,'retry':False}
            except urllib.error.HTTPError as e:
                if e.code in (403,429):
                    print('Cover lookup paused: HTTP',e.code);break
                cache[i]={'url':cache.get(i,{}).get('url',''),'checked':stamp,'retry':True}
            except (OSError,ValueError,TimeoutError):
                cache[i]={'url':cache.get(i,{}).get('url',''),'checked':stamp,'retry':True}
            time.sleep(.35)
        print(f'Cover catalogue: {sum(bool(v["url"]) for v in cache.values())} images; {len(eligible)} general articles')
    return cache

def build(data,cover_raw=None,fetch_cover_pages=False,cover_cache=None):
    overrides=load(ROOT/'overrides.json',{})
    for id,patch in overrides.items():
        if id in data:
            if not set(patch)<= {'a','c','s','k','m','n','p'}:raise ValueError('編集不可のキー')
            data[id].update(patch)
    times=load(ROOT/'published_times.json',{})
    for w in data.values():
        w['published_at']=w.get('published_at') or times.get(w['id'],'').replace(' ','T') or None
        if w['published_at']:
            dt.datetime.fromisoformat(w['published_at'])
        validate(w)
    ordered=sorted(data.values(),key=lambda w:(w['d'],w.get('published_at') or '',w['id']),reverse=True)
    serial=json.dumps(ordered,ensure_ascii=False,separators=(',',':'))
    safe=serial.replace('<','\\u003c')
    template=(ROOT/'template.html').read_text(encoding='utf-8')
    if template.count('__WORK_DATA__')!=1:raise ValueError('テンプレート不正')
    rendered=template.replace('__WORK_DATA__',safe)
    if '__COVER_DATA__' in template:
        cache=refresh_covers(data,previous_covers(ROOT/'index.html') if cover_cache is None else cover_cache,cover_raw,fetch_cover_pages)
        cover_serial=json.dumps(cache,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
        rendered=rendered.replace('__COVER_DATA__',cover_serial)
    write_atomic(ROOT/'works.json',serial+'\n')
    write_atomic(ROOT/'index.html',rendered)
def main():
    p=argparse.ArgumentParser();group=p.add_mutually_exclusive_group();group.add_argument('--exports',nargs='+',type=Path);group.add_argument('--rss',action='store_true');group.add_argument('--rss-file',type=Path);args=p.parse_args()
    old={w['id']:w for w in load(ROOT/'works.json',[])}
    cover_raw=None
    if args.exports: data=import_exports(args.exports,old)
    elif args.rss or args.rss_file:
        if args.rss_file:raw=args.rss_file.read_bytes()
        else:
            with urllib.request.urlopen(urllib.request.Request(RSS,headers={'User-Agent':'ShimonLibrary/2.0'}),timeout=30) as r:
                raw=r.read(5_000_001)
            if len(raw)>5_000_000:raise ValueError('RSSが大きすぎます')
        data=merge_rss(raw,old)
        cover_raw=raw
    else:data=old
    if not data:raise ValueError('データが空です')
    # Only the ordinary GitHub Actions build fetches older public page covers;
    # local builds and tests stay offline. RSS data is used on its own pass.
    fetch_pages=os.environ.get('GITHUB_ACTIONS')=='true' and not (args.rss or args.rss_file or args.exports)
    if fetch_pages and os.environ.get('GITHUB_EVENT_NAME')=='push':
        try:
            with urllib.request.urlopen(urllib.request.Request(RSS,headers={'User-Agent':COVER_UA}),timeout=8) as r:
                cover_raw=r.read(5_000_001)
                if len(cover_raw)>5_000_000:cover_raw=None
        except OSError:print('Cover RSS unavailable; using page metadata')
    build(data,cover_raw,fetch_pages)
if __name__=='__main__': main()
