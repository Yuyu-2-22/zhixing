import unittest,json,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from providers import ZhihuHTTPProvider,ProviderError
class HTTPTests(unittest.TestCase):
 def test_normalization(self):
  class Response:
   def __enter__(self):return self
   def __exit__(self,*a):pass
   def read(self,*a):return json.dumps({'Code':0,'Data':{'Items':[{'Title':'公开摘要','Url':'https://www.zhihu.com/question/1','ContentText':'测试摘要'}]}}).encode()
  with patch('providers.urllib.request.urlopen',return_value=Response()) as mock:
   rows=ZhihuHTTPProvider('test-secret').search('公开问题')
   self.assertEqual(len(rows),1);self.assertIsNone(rows[0]['year']);self.assertIsNone(rows[0]['jurisdiction']);self.assertFalse(rows[0]['verified'])
   self.assertIn('X-request-timestamp',mock.call_args.args[0].headers)
 def test_no_credentials(self):self.assertFalse(ZhihuHTTPProvider('').configured)
