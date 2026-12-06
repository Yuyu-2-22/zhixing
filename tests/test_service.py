import json, tempfile, unittest, threading, urllib.request, urllib.error
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import App, Fault, handler, ThreadingHTTPServer
from providers import LLMProvider, ZhihuProvider, ProviderError, none_providers

class StubLLM:
    def __init__(self,text='整理意见',error=None):
        self.configured=True; self.model='stub'; self.text=text; self.error=error; self.calls=[]
    def complete(self,system,prompt):
        self.calls.append(prompt)
        if self.error: raise ProviderError(self.error)
        return self.text

class StubZhihu:
    def __init__(self,items=None,error=None):
        self.configured=True; self.items=items or []; self.error=error; self.calls=[]
    def search(self,question):
        self.calls.append(question)
        if self.error: raise ProviderError(self.error)
        return self.items

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name)
        (root/'cn.json').write_text(json.dumps({'title':'入华条例','issuingAuthority':'国务院','promulgationDate':'2019-01-01','source':{'url':'https://www.gov.cn/'}}),encoding='utf-8')
        (root/'unknown.json').write_text(json.dumps({'title':'外国法条','issuingAuthority':'未知'}),encoding='utf-8')
        self.app=App(':memory:',root,providers=none_providers); self.c=self.app.dispatch('POST','/api/cases',{},None); self.path='/api/cases/'+self.c['id'];self.key=self.c['token']
    def tearDown(self): self.app.db.close();self.tmp.cleanup()
    def call(self,action='',method='GET',body=None):return self.app.dispatch(method,self.path+action,body or {},self.key)
    def test_inbound_default(self):self.assertEqual(self.c['profile']['market'],'CN')
    def test_outbound_requires_market(self):
        with self.assertRaises(Fault):self.app.dispatch('POST','/api/cases',{'direction':'outbound'},None)
    def test_isolation(self):
        self.assertEqual(self.call('/search')['total'],1)
        self.call('', 'PATCH',{'revision':1,'direction':'outbound','market':'US'})
        self.assertEqual(self.call('/search')['total'],0)
        self.assertEqual(self.call('/search')['unknown_jurisdiction_count'],1)
    def test_revision_and_report(self):
        self.call('','PATCH',{'revision':1,'direction':'outbound','market':'SG'})
        self.assertEqual(self.call('/report')['revision'],2)
        self.assertEqual(self.call('/report')['state'],'待核验')
        with self.assertRaises(Fault):self.call('/calculate','POST',{'revision':1})
    def test_missing_parameters(self):self.assertIsNone(self.call('/calculate','POST',{'revision':1})['profit'])
    def test_formula(self):
        d=self.call('/calculate','POST',{'revision':1,'parameters':{'quantity':10,'unit_price':5,'unit_cost':2,'fixed_cost':4}})
        self.assertEqual(d['profit'],26)
        self.assertEqual(self.call()['state'],'待核验')
    def test_nonfinite(self):
        for v in [True,-1,float('nan'),float('inf')]:
            with self.assertRaises(Fault):self.call('/calculate','POST',{'revision':1,'parameters':{'quantity':v}})
    def test_permissions(self):
        with self.assertRaises(Fault):self.app.dispatch('GET',self.path,{},'bad')
        with self.assertRaises(Fault):self.call('/research','POST',{'revision':1,'question':'公开问题'})
    def test_research_unavailable(self):
        d=self.call('/research','POST',{'revision':1,'question':'公开问题','authorized_public_question':True})
        self.assertEqual(d['evidence'],[]); self.assertFalse(d['state_written']);self.assertIsNone(d['legal_conclusion'])
    def test_legacy_inbound(self):
        for action in ['/legacy-market-entry','/legacy-remittance']:
            d=self.call(action,'POST',{'revision':1,'demo':True})
            self.assertFalse(d['state_written'])
    def test_legacy_rejected_outbound(self):
        self.call('','PATCH',{'revision':1,'direction':'outbound','market':'US'})
        with self.assertRaises(Fault):self.call('/legacy-remittance','POST',{'revision':2,'demo':True})
    def test_http_without_socket(self):
        import io
        from unittest.mock import patch
        raw=b'GET '+self.path.encode()+b'/report HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer '+self.key.encode()+b'\r\n\r\n'
        class Connection:
            def makefile(self,*a,**k):return io.BytesIO(raw)
            def sendall(self,data):out.write(data)
        out=io.BytesIO()
        handler(self.app)(Connection(),('127.0.0.1',1),None)
        response=out.getvalue();self.assertIn(b'200 OK',response);self.assertEqual(json.loads(response.split(b'\r\n\r\n')[1])['revision'],1)
    def test_metadata(self):
        item=self.call('/search')['items'][0];self.assertEqual(item['year'],'2019');self.assertEqual(item['jurisdiction'],'CN')
    def test_http(self):
        srv=ThreadingHTTPServer(('127.0.0.1',0),handler(self.app)); t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        base='http://127.0.0.1:'+str(srv.server_port)
        try:
            with urllib.request.urlopen(base+'/health') as r:self.assertEqual(r.status,200)
            with urllib.request.urlopen(base+'/') as r:self.assertIn('知行',r.read().decode())
            with urllib.request.urlopen(base+'/connect.html') as r:self.assertIn('外部能力接入',r.read().decode())
            with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(base+self.path)
            self.assertEqual(e.exception.code,403)
            req=urllib.request.Request(base+self.path+'/report',headers={'Authorization':'Bearer '+self.key})
            with urllib.request.urlopen(req) as r:self.assertEqual(json.load(r)['revision'],1)
        finally:srv.shutdown();srv.server_close();t.join()

if __name__=='__main__':unittest.main()
