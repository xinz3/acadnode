import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
from acadnode import private_web, agenda
from acadnode.records import Records


class AgendaTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'test.sqlite3'
        with sqlite3.connect(self.db) as conn:
            conn.execute('CREATE TABLE snapshots(id INTEGER PRIMARY KEY, as_of TEXT, payload TEXT, imported_at TEXT)')
        def start(server):
            self.port = server.server_port
            server.allowed_hosts = {f'127.0.0.1:{self.port}'}
            server.server_close = lambda: None
            thread = Thread(target=original, args=(server,0.02), daemon=True)
            thread.start()
            self.addCleanup(server.socket.close)
            self.addCleanup(server.shutdown)
        original = ThreadingHTTPServer.serve_forever
        with patch.object(ThreadingHTTPServer,'serve_forever',start):
            private_web.serve(self.db,0)

    def call(self, method, path, data=None, expected=200):
        conn = HTTPConnection('127.0.0.1', self.port, timeout=3)
        self.addCleanup(conn.close)
        conn.request(method,path,json.dumps(data) if data else None,
                     {'X-AcadNode':'planner','Content-Type':'application/json'})
        response = conn.getresponse()
        self.assertEqual(response.status,expected)
        return json.loads(response.read()) if path.startswith('/api/') else response.read().decode()

    def test_home_and_crud(self):
        for url,marker in [('/', 'Add Deadline'),('/fees','Invoices'),('/results','Results &amp; GPA')]:
            self.assertIn(marker,self.call('GET',url))
        for kind, fields, changes in [
            ('deadlines',dict(category='QUIZ',due_at='2087-02-12T23:55',weight_pct=0),dict(status='done')),
            ('classes',dict(mode='campus',session_date='2087-02-12',start_time='19:00',end_time='22:00',location_or_url='Room 1'),dict(mode='zoom',location_or_url='https://example.zoom.us/j/123'))]:
            url = '/api/'+kind
            item = self.call('POST',url,dict(fields,title='Example',module_code='TEST'),201)
            path = url+'/'+str(item['id'])
            self.assertEqual(self.call('GET',url),[item])
            if kind=='deadlines':
                self.assertEqual(item['due_at'],'2087-02-12T23:55:00+08:00')
            self.call('PATCH',path,changes)
            self.assertEqual(self.call('GET',path),dict(item,**changes))
            self.call('DELETE',path)
            self.assertEqual(self.call('GET',url),[])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute('PRAGMA journal_mode').fetchone()[0],'wal')
            self.assertEqual(conn.execute('SELECT count(*) FROM snapshots').fetchone()[0],0)

    def test_validation(self):
        self.call('POST','/api/deadlines',dict(module_code='TEST',title='Example',weight_pct=101,due_at='2087-02-12T23:55'),400)
        self.call('POST','/api/classes',dict(module_code='TEST',title='Example',session_date='2087-01-01',start_time='22:00',end_time='19:00',mode='campus',location_or_url='Room 1'),400)

    def test_psea_readonly(self):
        html=self.call('GET','/fees')
        self.assertNotIn('PSEA (NS)',html)
        self.assertIn('Net Out-of-Pocket Paid',html)
        self.assertNotIn('psea-form',html)
        conn=HTTPConnection('127.0.0.1',self.port,timeout=3)
        self.addCleanup(conn.close)
        conn.request('PATCH','/api/fees/psea','{"applied":100}',{'X-AcadNode':'planner','Content-Type':'application/json'})
        self.assertEqual(conn.getresponse().status,404)

    def test_account_credit(self):
        receipt="""Official Receipt
Receipt Number : TEST123
Receipt Date : 01/01/2086
Excess Payment 12.34 - 12.34
Total Amount Paid 12.34
Paid by : S$12.34
Amount S$ 12.34"""
        row=private_web.fees.parse(receipt)
        self.assertEqual(row[1:6],('','Excess Payment','2086-01-01',1234,0))
        for bad in [receipt.replace('Excess Payment','Unknown'),receipt.replace('Paid by : S$12.34','Paid by : S$12.35')]:
            with self.assertRaises(ValueError):
                private_web.fees.parse(bad)

    def test_school_library(self):
        root=self.db.parent/'school'
        folder=root/'y1-s1'/'Module'
        folder.mkdir(parents=True)
        def request(method,query,body=None):
            conn=HTTPConnection('127.0.0.1',self.port,timeout=4)
            self.addCleanup(conn.close)
            headers={'Origin':f'https://127.0.0.1:{self.port}','X-AcadNode':'files','Content-Type':'application/octet-stream'}
            conn.request(method,'/files'+query,body,headers)
            res=conn.getresponse()
            return res.status,res.getheader('Content-Disposition',''),res.read()
        with patch.object(private_web.school_files,'ROOT',root):
            self.assertIn(b'y1-s1',request('GET','')[2])
            self.assertIn(b'Module',request('GET','?browse=y1-s1')[2])
            self.assertNotIn(b'class="folder-back"',request('GET','')[2])
            self.assertIn(b'folder-back" href="/files"',request('GET','?path=y1-s1')[2])
            self.assertIn(b'folder-back" href="/files?path=y1-s1"',request('GET','?path=y1-s1/Module')[2])
            path='y1-s1/Module/Study%20guide.pdf'
            data=b'%PDF-1.7\n'
            self.assertEqual(request('POST','?upload='+path,data)[0],201)
            self.assertEqual(request('POST','?upload='+path,b'other')[0],409)
            self.assertIn(b'Preview',request('GET','?browse=y1-s1/Module')[2])
            for action,disposition in [('view','inline'),('download','attachment')]:
                status,kind,content=request('GET','?'+action+'='+path)
                self.assertEqual((status,content),(200,data))
                self.assertTrue(kind.startswith(disposition))
            self.assertEqual(list(folder.iterdir()),[folder/'Study guide.pdf'])

    def test_confirmed_refund(self):
        with sqlite3.connect(self.db) as conn:
            conn.executemany('INSERT INTO fees VALUES(?,?,?,?,?,?,?,?)',[
              ('a','2086-01','Course fees','2086-01-01',80000,1200,0,'Paid'),
              ('b','','Excess Payment','2086-01-02',10000,0,0,'Paid'),
              ('c','','Excess Payment','2086-01-03',20000,0,0,'Paid')])
            conn.execute("INSERT INTO confirmed_ns_refund VALUES(1,'b')")
        page=self.call('GET','/fees')
        self.assertIn('S$700.00',page)
        self.assertIn('>-S$100.00</strong>',page)
        self.assertIn('badge green">Credit / Refund</span>',page)
        self.assertIn('>S$800.00</strong>',page)
        self.assertNotIn('>-S$200.00',page)
        self.assertIn('<p>After -S$100 PSEA &amp; S$12 SkillsFuture</p>',page)
        from xml.etree import ElementTree as ET
        fragment=page.split('<div class="archive">')[1].split('</section>')[0].rsplit('</div>',1)[0]
        cards=ET.fromstring('<root>'+fragment+'</root>')
        self.assertEqual(len(cards),3)
        for card in cards:
            self.assertEqual([x.tag for x in card],['div','div'])
            self.assertEqual([x.tag for x in card[0]],['b','span'])
            self.assertEqual(card[1][-1].tag,'strong')
        notes=cards.findall('.//span[@title]')
        self.assertEqual([n.get('title') for n in notes if 'green' in n.get('class')],['NS PSEA Top-up: S$100.00'])
        self.assertCountEqual([n.get('title') for n in notes],
                              ['NS PSEA Top-up: S$100.00','SkillsFuture Credit: S$12.00'])

    def test_fee_order(self):
        with sqlite3.connect(self.db) as conn:
            conn.executemany('INSERT INTO fees VALUES(?,?,?,?,?,?,?,?)',[
              ('a','2085-01','Course fees','2085-02-03',100,0,0,'Paid'),
              ('b','','Excess Payment','2084-09-11',100,0,0,'Paid'),
              ('c','2084-07','Course fees','2084-04-10',100,0,0,'Paid')])
        page=self.call('GET','/fees')
        self.assertLess(page.index('2085-02-03'),page.index('2084-09-11'))
        self.assertLess(page.index('2084-09-11'),page.index('2084-04-10'))

    def test_display_only(self):
        lib=private_web.school_files
        titles=lib.module_titles({'terms':[{'modules':[{'code':'AAA100','title':'A & B'}]}],
                                  'enrollments':[{'code':'BBB100','title':'<Now>'}]})
        self.assertEqual(lib.display_folder('aaa100',titles),'AAA100 · A &amp; B')
        self.assertEqual(lib.display_folder('BBB100',titles),'BBB100 · &lt;Now&gt;')
        self.assertEqual(lib.display_folder('planning',titles),'planning')
        self.assertIn('Year 3 · Sem 2',lib.display_folder('y3-s2',titles,True))
        self.assertEqual(lib.link(['y3-s2','aaa100']),'/files?path=y3-s2/aaa100')

    def test_library_alias_and_scoped_filter(self):
        lib=private_web.school_files
        titles=lib.module_titles(None)
        self.assertEqual(lib.display_folder('SDE101',titles),'SDE101 · Essential English Skills for Academic Success')
        self.assertEqual(lib.display_folder('CDO303',titles),'CDO303 · Impact Startup Challenge in Singapore')
        root=self.db.parent/'school'
        with patch.object(lib,'ROOT',root):
            for slug in ('y3-s1','y2-s2'):
                (root/slug/'planning').mkdir(parents=True)
                with lib.directory([slug]) as fd:
                    page=lib.listing(fd,[slug],titles)
                self.assertEqual('planning' in page,slug!='y3-s1')
                self.assertTrue((root/slug/'planning').is_dir())

    def test_home_summary(self):
        html=self.call('GET','/')
        self.assertNotIn('nearest',html.lower())
        row=html.split('<section class="summary">')[1].split('</section>')[0]
        self.assertEqual(row.count('class="kpi-label"'),2)
        self.assertLess(row.index('Up next'),row.index('Academic standing'))
        self.assertIn('id="tasks"',html)

    def test_folder_order_and_labels(self):
        lib=private_web.school_files
        root=self.db.parent/'school'
        root.mkdir()
        order=['y10-s1','y4-s2','y4-s1','y3-s2','y1-s1','other','acadnode-inbox']
        for slug in reversed(order):
            (root/slug).mkdir()
        titles=lib.module_titles(None)
        with patch.object(lib,'ROOT',root):
            with lib.directory([]) as fd:
                page=lib.listing(fd,[],titles)
            positions=[page.index('?path='+slug+'"') for slug in order]
            self.assertEqual(positions,sorted(positions))
            self.assertIn('Year 10 · Sem 1',page)
            self.assertNotIn('Parent folder',page)
            for code in ('GSP165','GSP171','GSP177','GSP185'):
                name=code+' - 2.5cu'
                (root/'y4-s1'/name).mkdir()
                self.assertEqual(lib.display_folder(name,titles),code+' · '+titles[code.lower()][1])
            with lib.directory(['y4-s1']) as fd:
                sub=lib.listing(fd,['y4-s1'],titles)
            self.assertIn('class="parent-link" href="/files"',sub)
            self.assertIn('?path=y4-s1/GSP165%20-%202.5cu',sub)
            self.assertIn('GSP165 · The Law and You',sub)
