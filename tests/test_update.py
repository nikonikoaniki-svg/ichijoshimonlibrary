import unittest, json, tempfile
from pathlib import Path
from update import merge_rss, validate, ROOT, import_exports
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
