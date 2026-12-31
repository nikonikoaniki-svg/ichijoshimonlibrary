import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import refresh_work as r
import update

A='n000000000001'
B='n000000000002'
def work(id,title):
    return dict(id=id,t=title,u=f'https://note.com/masteraniki/n/{id}',d='2026-12-01',c='童話',s='一条詩紋の童話館',k=['友情'],m=3,n=1,p=False,a='general',published_at='2026-12-01T08:00:00')
def head(id,title,extras=''):
    return f'<head><link rel="canonical" href="https://note.com/masteraniki/n/{id}"><meta property="og:title" content="{title}">{extras}</head><body>ignored</body>'.encode()
class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.a=work(A,'一条詩紋の童話館 #1 テスト')
        self.b=work(B,'一条詩紋の童話館 #2 テスト')
        self.data={A:self.a,B:self.b}
    def test_select(self):
        self.assertEqual(r.select_work(self.a['u']+'?x=1',self.data),self.a)
        self.assertEqual(r.select_work(A,self.data),self.a)
        self.assertEqual(r.select_work('＃1 テスト',self.data),self.a)
        with self.assertRaises(ValueError):r.select_work('テスト',self.data)
        with self.assertRaises(ValueError):r.select_work('https://note.com/other/n/'+A,self.data)
    def test_head(self):
        m=r.parse_head(head(A,'新タイトル｜一条　詩紋','<meta property="article:published_time" content="2026-12-02T00:00:00Z"><meta property="og:image" content="https://assets.st-note.com/img/new.png">'),A)
        self.assertEqual(m,{'title':'新タイトル','published_at':'2026-12-02T09:00:00','cover':'https://assets.st-note.com/img/new.png'})
    def test_bad_page(self):
        for raw in [head(B,'別作品'),b'<head><meta property="og:title" content="login"></head>',b'<head>']:
            with self.assertRaises(ValueError):r.parse_head(raw,A)
        self.assertIsNone(r.parse_head(head(A,'題','<meta property="og:image" content="https://evil.example/img/cover.png">'),A)['cover'])
    def test_manual_and_cover(self):
        meta={'title':'新タイトル #7','published_at':None,'cover':None}
        old={'url':'https://assets.st-note.com/img/old.png','checked':'2026-12-01','retry':False}
        n,c=r.propose(self.a,meta,old,{'n':1,'k':['友情']})
        self.assertEqual(n['n'],1);self.assertEqual(n['m'],3);self.assertEqual(n['published_at'],self.a['published_at']);self.assertEqual(c,old)
    def test_warning(self):
        meta={'title':'成人向け #2','published_at':None,'cover':'https://assets.st-note.com/img/new.png'}
        n,c=r.propose(self.a,meta,None,{})
        self.assertEqual(n['a'],'adult');self.assertIsNone(c)
        with self.assertRaises(ValueError):r.propose(self.a,meta,None,{'a':'general'})
    def test_preview_apply_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'works.json').write_text(json.dumps(list(self.data.values())),encoding='utf-8')
            (root/'template.html').write_text('<script id="data" type="application/json">__WORK_DATA__</script><script id="cover-data" type="application/json">__COVER_DATA__</script>')
            update_original=(root/'works.json').read_bytes()
            meta={'title':'改稿 #7','published_at':None,'cover':'https://assets.st-note.com/img/new.png'}
            with patch.object(update,'ROOT',root):
                self.assertFalse(r.run(A,False,lambda w:meta))
                self.assertEqual((root/'works.json').read_bytes(),update_original)
                with self.assertRaises(ValueError):r.run(A,True,lambda w: r.parse_head(head(B,'別作品'),A))
                self.assertEqual((root/'works.json').read_bytes(),update_original)
                self.assertTrue(r.run(A,True,lambda w:meta))
                rows={w['id']:w for w in update.load(root/'works.json',[])}
                self.assertEqual(rows[A]['t'],'改稿 #7');self.assertEqual(rows[A]['n'],7)
                self.assertEqual(rows[B],self.b)
                self.assertEqual(update.previous_covers(root/'index.html')[A]['url'],meta['cover'])
                saved=(root/'works.json').read_bytes()
                self.assertFalse(r.run(A,True,lambda w:meta))
                self.assertEqual(saved,(root/'works.json').read_bytes())
