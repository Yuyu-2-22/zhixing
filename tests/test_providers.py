import json, os, sys, tempfile, threading, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import App, Fault
from providers import LLMProvider, ZhihuProvider, ProviderError, NotConfigured, load_providers


class Providers(unittest.TestCase):
    def test_unconfigured_refuses_without_request(self):
        llm=LLMProvider('','','')
        self.assertFalse(llm.configured)
        with self.assertRaises(NotConfigured): llm.complete('s','p')
        zh=(ZhihuProvider())
        self.assertFalse(zh.configured)
        with self.assertRaises(NotConfigured): zh.search('q')

    def test_partial_config_is_unconfigured(self):
        self.assertFalse(LLMProvider('https://x','key','').configured)
        self.assertFalse(LLMProvider('https://x','','m').configured)
        self.assertFalse(LLMProvider('','k','m').configured)

    def test_missing_key_not_in_config_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'providers.local.json'
            p.write_text(json.dumps({'llm':{'base_url':'https://a','model':'m'},'zhihu':{'command':['zh']}}),encoding='utf-8')
            with patch.dict(os.environ,{},clear=True):
                llm,zh=load_providers(json.loads(p.read_text(encoding='utf-8')))
            self.assertEqual(llm.base_url,'https://a'); self.assertEqual(llm.model,'m')
            self.assertFalse(llm.configured)
            self.assertEqual(zh.command,['zh']); self.assertTrue(zh.configured)

    def test_anthropic_parse_and_error(self):
        llm=LLMProvider('https://a','secret-key','m')
        calls=[]
        def fake(url,headers,payload,timeout):
            calls.append((url,headers,payload)); return 200,json.dumps({'content':[{'type':'text','text':'OK'}]}).encode()
        llm._post=fake
        with patch('providers._post',fake): self.assertEqual(llm.complete('sys','q'),'OK')
        url,headers,payload=calls[0]
        self.assertTrue(url.endswith('/v1/messages')); self.assertEqual(headers['x-api-key'],'secret-key')
        self.assertEqual(payload['system'],'sys'); self.assertNotIn('secret-key',json.dumps(payload))

    def test_openai_parse(self):
        llm=LLMProvider('https://a','k','m',api_style='openai')
        def fake(url,headers,payload,timeout):
            self.assertTrue(url.endswith('/v1/chat/completions'))
            self.assertEqual(headers['Authorization'],'Bearer k')
            return 200,json.dumps({'choices':[{'message':{'content':' hi '}}]}).encode()
        with patch('providers._post',fake): self.assertEqual(llm.complete('s','p'),'hi')

    def test_error_hides_secret_and_status(self):
        llm=LLMProvider('https://a','secret-key','m')
        body=json.dumps({'error':{'message':'bad key secret-key'}}).encode()
        with patch('providers._post',lambda *a,**k:(429,body)):
            with self.assertRaises(ProviderError) as e: llm.complete('s','p')
        self.assertIn('429',str(e.exception)); self.assertNotIn('secret-key',str(e.exception))

    def test_empty_content_rejected(self):
        llm=LLMProvider('https://a','k','m')
        with patch('providers._post',lambda *a,**k:(200,b'{"content":[]}')):
            with self.assertRaises(ProviderError): llm.complete('s','p')
        with patch('providers._post',lambda *a,**k:(200,b'not json')):
            with self.assertRaises(ProviderError): llm.complete('s','p')

    def test_zhihu_normalize_filters(self):
        rows=ZhihuProvider.normalize({'items':[
            {'title':'条例','url':'https://z/1','year':'2021','quote':'片段'},
            {'title':'','url':'https://z/2'},
            {'title':'无链接','url':'javascript:alert(1)'},
            'junk']})
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['url'],'https://z/1'); self.assertFalse(rows[0]['verified'])
        self.assertIsNone(rows[1]['url'])
        self.assertEqual(ZhihuProvider.normalize([]),[])

    def test_zhihu_bad_output(self):
        with patch('subprocess.run',lambda *a,**k:__import__('subprocess').CompletedProcess([],0,'not json','')):
            with self.assertRaises(ProviderError): ZhihuProvider(['zh']).search('q')
        with patch('subprocess.run',lambda *a,**k:__import__('subprocess').CompletedProcess([],2,'','boom')):
            with self.assertRaises(ProviderError) as e: ZhihuProvider(['zh']).search('q')
        self.assertIn('2',str(e.exception))

    def test_zhihu_missing_binary(self):
        with patch('subprocess.run',side_effect=FileNotFoundError()):
            with self.assertRaises(ProviderError): ZhihuProvider(['nope']).search('q')


class Research(unittest.TestCase):
    def setUp(self):
        from tests.test_service import StubLLM, StubZhihu
        self.StubLLM=StubLLM; self.StubZhihu=StubZhihu
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)

    def tearDown(self): self.app.db.close(); self.tmp.cleanup()

    def make(self,llm,zhihu):
        self.app=App(':memory:',self.root,providers=lambda:(llm,zhihu))
        c=self.app.dispatch('POST','/api/cases',{},None)
        self.path='/api/cases/'+c['id']; self.key=c['token']; return c

    def ask(self,**extra):
        body={'revision':1,'question':'新加坡进口是否需要许可','authorized_public_question':True}; body.update(extra)
        return self.app.dispatch('POST',self.path+'/research',body,self.key)

    def test_both_configured(self):
        c=self.make(self.StubLLM(),self.StubZhihu([{'title':'许可目录','url':'https://z/1','verified':False}]))
        d=self.ask()
        self.assertEqual(d['status'],'ok'); self.assertEqual(d['analysis'],'整理意见')
        self.assertEqual(len(d['evidence']),1); self.assertFalse(d['evidence'][0]['verified'])
        self.assertIsNone(d['legal_conclusion']); self.assertFalse(d['state_written'])
        self.assertEqual(d['errors'],[])
        self.assertIn('新加坡进口是否需要许可',self.app.providers()[0].calls[-1])

    def test_llm_unconfigured(self):
        llm=LLMProvider(); self.make(llm,self.StubZhihu([{'title':'t','url':None}]))
        d=self.ask(); self.assertEqual(d['status'],'provider_unavailable')
        self.assertEqual(len(d['evidence']),1); self.assertEqual(llm.configured,False)

    def test_llm_error_reported(self):
        self.make(self.StubLLM(error='外部模型接口返回 429'),self.StubZhihu([]))
        d=self.ask(); self.assertEqual(d['status'],'provider_error'); self.assertIn('429',d['notice'])
        self.assertIsNone(d['analysis']); self.assertFalse(d['state_written'])

    def test_zhihu_error_keeps_going(self):
        self.make(self.StubLLM(),self.StubZhihu(error='知乎命令行超时（60 秒）'))
        d=self.ask(); self.assertEqual(d['status'],'ok'); self.assertEqual(d['evidence'],[])
        self.assertEqual(d['errors'][0]['provider'],'zhihu')

    def test_authorization_required(self):
        self.make(self.StubLLM(),self.StubZhihu([]))
        with self.assertRaises(Fault): self.ask(authorized_public_question=False)
        with self.assertRaises(Fault): self.ask(authorized_public_question='true')
        with self.assertRaises(Fault): self.ask(question='   ')
        with self.assertRaises(Fault): self.ask(revision=99)
        self.assertEqual(self.app.providers()[0].calls,[])

    def test_health_reports_state(self):
        self.make(self.StubLLM(),ZhihuProvider(['zh']))
        h=self.app.dispatch('GET','/health',{},None)
        self.assertTrue(h['llm_configured']); self.assertTrue(h['zhihu_cli_configured']); self.assertTrue(h['llm_model_set']); self.assertNotIn('llm_model',h)


if __name__=='__main__': unittest.main()
