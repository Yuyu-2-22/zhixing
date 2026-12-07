import unittest, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import App, Fault
class CompatTests(unittest.TestCase):
 def setUp(self): self.app=App(':memory:',Path('missing-library'))
 def tearDown(self): self.app.db.close()
 def test_handshake(self): self.assertEqual(self.app.dispatch('GET','/api/health',{},None)['status'],'ok')
 def test_isolation_and_profile(self):
  def session(): return self.app.dispatch('POST','/api/auth/session',{'email':'operator@example.com'},None)['token']
  a,b=session(),session()
  created=self.app.dispatch('POST','/api/enterprises',{'profile':{'nameZh':'示例'}},a)
  url='/api/enterprises/'+created['enterpriseId']
  with self.assertRaises(Fault):self.app.dispatch('GET',url+'/profile',{},b)
  self.assertEqual(self.app.dispatch('PUT',url+'/profile',{'profile':{'nameZh':'修改'}},a)['seq'],2)
  self.assertEqual(self.app.dispatch('POST',url+'/flow/state',{},a)['code'],'S0')
