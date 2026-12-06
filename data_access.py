"""Read original records without inventing applicability or parameter defaults."""
import sqlite3
from contextlib import closing
from pathlib import Path

TABLES = {'fx_rates','interest_rates','freight_indices','trade_imports_cn',
          'lpi_benchmarks','tariff_tax_rules','regulatory_timelines',
          'service_fee_schedules','tax_treaty_dividends','repatriation_cases'}

class DataStore:
    def __init__(self, path): self.path=Path(path)

    @staticmethod
    def scope(table, row, direction, market):
        # A treaty partner is not the jurisdiction imposing the withholding tax.
        if table=='interest_rates':
            return row.get('country_region')=={'CN':'CN','US':'US','EU':'Euro Area'}.get(market,'UNMAPPED')
        if table=='lpi_benchmarks': return market=='CN' and row.get('country')=='China'
        if table in {'trade_imports_cn','tariff_tax_rules','regulatory_timelines','tax_treaty_dividends','repatriation_cases'}:
            return direction=='inbound' and market=='CN'
        # FX pairs, freight routes and service scopes lack a complete target-market
        # contract. They remain preserved but cannot be matched by assumption.
        return False

    def search(self, table, direction, market):
        if table not in TABLES: raise ValueError('不支持的数据表')
        if not self.path.is_file(): return {'status':'data_unavailable','items':[],'excluded_count':None}
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
            conn.row_factory=sqlite3.Row
            rows=[dict(r) for r in conn.execute('SELECT * FROM "'+table+'"')]
        items=[]
        for row in rows:
            if not self.scope(table,row,direction,market):continue
            items.append({'record_id':row.get('id',row.get('case_id')),'table':table,
                'jurisdiction':market,'jurisdiction_basis':'原始地区字段或明确的中国入境业务表范围',
                'provenance_source':row.get('provenance_source'),
                'provenance_url':row.get('provenance_url'),
                'data_year':row.get('data_year'),'source_year':row.get('source_year'),
                'year_basis':row.get('year_basis'),'record':row,
                'verification':'原始历史数据；现行性及本案适用条件待核验',
                'automatically_applied':False})
        return {'status':'ok','items':items,'excluded_count':len(rows)-len(items),
                'notice':'未注明保持原值；数据不自动填入模型或业务状态。未匹配不等于无法取得数据。'}
