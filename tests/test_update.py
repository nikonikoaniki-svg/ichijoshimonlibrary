import unittest, json, tempfile
from pathlib import Path
from update import merge_rss, validate, ROOT, import_exports, record, classify, previous_covers
class Tests(unittest.TestCase):
    def setUp(self):
        self.old={w['id']:w for w in json.loads((ROOT/'works.json').read_text())}
    def test_catalogue(self):
        self.assertEqual(len(self.old),len(set(self.old)))
        self.assertGreaterEqual(len(self.old),1532)
        for w in self.old.values():validate(w)
    def test_rss(self):
        id=next(iter(self.old))
        raw=f'''<rss><channel><item><title>変更されない</title><link>https://note.com/masteraniki/n/{id}</link><pubDate>Fri, 18 Dec 2026 18:00:00 +0900</pubDate></item><item><title>眠れぬ千の物語 #9999 テスト</title><link>https://note.com/masteraniki/n/n00000000000000000001</link><pubDate>Fri, 18 Dec 2026 18:00:00 +0900</pubDate></item><item><title>成人向け テスト</title><link>https://note.com/masteraniki/n/n00000000000000000002</link><pubDate>Fri, 18 Dec 2026 18:00:00 +0900</pubDate></item></channel></rss>'''.encode()
        result=merge_rss(raw,self.old)
        self.assertEqual(result[id],self.old[id])
        self.assertEqual(len(result),len(self.old)+2)
        self.assertEqual(result['n00000000000000000001']['a'],'general')
        self.assertEqual(result['n00000000000000000002']['a'],'adult')
        self.assertEqual(len(merge_rss(raw,result)),len(result))
    def test_full_sync_metadata(self):
        old=dict(id='n123',t='一条詩紋の童話館 #13 羊の行列',u='https://note.com/masteraniki/n/n123',d='2026-12-02',c='童話',s='一条詩紋の童話館',k=['動物'],m=None,n=13,p=False,a='general')
        new=record('n123','一条詩紋の童話館 #14 羊の行列','2026-12-02','<p>'+'あ'*1000+'</p>',old,{})
        self.assertEqual((new['n'],new['m'],new['k']),(14,2,['動物']))
        self.assertIsNone(record('n123','羊の行列','2026-12-02','',old,{})['n'])
        self.assertEqual(classify('LASTZERO #14',{}),('LAST ZERO','LAST ZERO'))
    def test_cache_and_embedded_data(self):
        page=(ROOT/'index.html').read_text()
        embedded=json.loads(page.split('<script id="data" type="application/json">',1)[1].split('</script>',1)[0])
        self.assertEqual(embedded,list(self.old.values()))
        for i in previous_covers(ROOT/'index.html'):
            self.assertIn(i,self.old)
            self.assertEqual(self.old[i]['a'],'general')
    def test_failure(self):
        for raw in (b'error',b'<rss><channel/></rss>'):
            with self.assertRaises(Exception):merge_rss(raw,self.old)
    def test_render(self):
        page=(ROOT/'index.html').read_text()
        self.assertNotIn('__WORK_DATA__',page)
        self.assertIn('warningDialog',page)
        self.assertIn('data-open',page)
        self.assertIn('shimon-fav-v1',page)
if __name__=='__main__':unittest.main()
