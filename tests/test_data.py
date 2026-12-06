import hashlib, sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import App, Fault, ROOT
from data_access import DataStore

class DataTests(unittest.TestCase):
    def setUp(self):
        self.path=ROOT/'backend-data/database.sqlite'
        self.app=App(':memory:',ROOT/'no-library',self.path)
        self.c=self.app.dispatch('POST','/api/cases',{},None)
        self.url='/api/cases/'+self.c['id'];self.key=self.c['token']
    def tearDown(self):self.app.db.close()
    def call(self,tail):return self.app.dispatch('GET',self.url+tail,{},self.key)
    def outbound(self,market):self.app.dispatch('PATCH',self.url,{'revision':1,'direction':'outbound','market':market},self.key)
    def test_database_integrity(self):
        with closing(sqlite3.connect(self.path)) as c:self.assertEqual(c.execute('pragma integrity_check').fetchone()[0],'ok')
    def test_inbound_tax(self):
        d=self.call('/data?table=tariff_tax_rules');self.assertEqual(len(d['items']),4)
        self.assertTrue(all(not r['automatically_applied'] for r in d['items']))
    def test_outbound_no_china_defaults(self):
        self.outbound('US')
        for table in ['tariff_tax_rules','regulatory_timelines','tax_treaty_dividends','repatriation_cases','service_fee_schedules','freight_indices']:
            self.assertEqual(self.call('/data?table='+table)['items'],[])
    def test_us_interest(self):
        self.outbound('US');d=self.call('/data?table=interest_rates')
        self.assertGreater(len(d['items']),0)
        self.assertTrue(all(r['record']['country_region']=='US' for r in d['items']))
        self.assertEqual(d['revision'],2)
    def test_unknown_target_no_guess(self):
        self.outbound('SG');self.assertEqual(self.call('/data?table=interest_rates')['items'],[])
    def test_provenance_preserved(self):
        row=self.call('/data?table=tax_treaty_dividends')['items'][0]
        self.assertEqual(row['data_year'],'未注明');self.assertEqual(row['provenance_url'],row['record']['provenance_url'])
    def test_readonly(self):
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.call('/data?table=interest_rates')
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)
    def test_permissions(self):
        with self.assertRaises(Fault):self.app.dispatch('GET',self.url+'/data',{},'bad')
    def test_table_allowlist(self):
        with self.assertRaises(Fault):self.call('/data?table=sqlite_master')
    def test_no_state_write(self):
        self.call('/data?table=interest_rates')
        self.assertEqual(self.call('')['state'],'待核验')

if __name__=='__main__':unittest.main()
