"""Local cross-border workbench. No third party dependencies."""
import os
import argparse, hashlib, json, math, sqlite3, secrets, threading, importlib.util
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from data_access import DataStore
from frontend_compat import dispatch as frontend_dispatch
from providers import NotConfigured, ProviderError, load_providers

ROOT = Path(__file__).resolve().parent
MARKETS = {'CN':'中国', 'US':'美国', 'GB':'英国', 'EU':'欧盟', 'SG':'新加坡', 'JP':'日本'}
NODES = ['确认交易与目标市场','核对主体与交易安排','核对目标法域要求','核对合同与交付','核对收付款与成本','整理证据与待办']
SYSTEM_PROMPT = '你是跨境业务资料整理助手。只依据给定证据作答，标注不确定处，不给合规结论，不编造来源。'

class Fault(ValueError):
    def __init__(self, message, status=422): self.status=status; super().__init__(message)

class App:
    def __init__(self, db, library, data_path=None, providers=None):
        self.db=sqlite3.connect(db, check_same_thread=False); self.db.row_factory=sqlite3.Row
        self.lock=threading.RLock(); self.library=Path(library); self.catalog=[]
        self.data_store=DataStore(data_path or ROOT/'backend-data/database.sqlite')
        self.providers=providers
        self.provider_config=self.read_config()
        self.db.execute('CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, token TEXT, revision INTEGER, data TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY, case_id TEXT, revision INTEGER, data TEXT)')
        for p in sorted(self.library.rglob('*.json')):
            try: obj=json.loads(p.read_text(encoding='utf-8-sig'))
            except (ValueError, OSError): continue
            if not isinstance(obj,dict) or not obj.get('title'): continue
            # Jurisdiction follows identified issuing authority, never title keywords.
            authority=obj.get('issuingAuthority','')
            jurisdiction='CN' if isinstance(authority,str) and any(x in authority for x in ['全国人民代表大会','国务院','最高人民法院','最高人民检察院']) else None
            source=obj.get('source'); date=obj.get('promulgationDate')
            self.catalog.append({'id':hashlib.sha256(str(p.relative_to(self.library)).encode()).hexdigest()[:20], 'title':obj['title'],'jurisdiction':jurisdiction,'year':date[:4] if isinstance(date,str) and len(date)>=4 and date[:4].isdigit() else None,'source':source,'path':p.relative_to(self.library).as_posix(),'verification':'原始资料，现行性与业务适用性待核验'})

    def case(self, cid, token):
        row=self.db.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
        if not row or not secrets.compare_digest(row['token'],token or ''): raise Fault('无权访问档案',403)
        return row, json.loads(row['data'])

    def snapshot(self,row,data):
        return {'id':row['id'],'revision':row['revision'],'profile':data,'state':'待核验','nodes':[{'title':n,'status':'待核验'} for n in NODES], 'legal_conclusion':None}

    def profile(self, body):
        direction=body.get('direction','inbound'); market=body.get('market','CN' if direction=='inbound' else None)
        if direction not in ('inbound','outbound') or market not in MARKETS: raise Fault('请选择业务方向和目标法域')
        if direction=='inbound' and market!='CN' or direction=='outbound' and market=='CN': raise Fault('方向与目标法域不一致')
        name=body.get('name','')
        if not isinstance(name,str) or len(name)>200: raise Fault('企业名称无效')
        return {'name':name,'direction':direction,'market':market}

    @staticmethod
    def read_config():
        path=ROOT/'providers.local.json'
        try: data=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError): return {}
        return data if isinstance(data,dict) else {}

    def provider_set(self):
        if self.providers is not None: return self.providers()
        return load_providers(self.provider_config)

    def research(self,row,data,question):
        """外部能力只做检索与整理，不写业务状态，不给法律结论。"""
        llm,zhihu=self.provider_set()
        base={'revision':row['revision'],'question':question,'evidence':[],'analysis':None,'suggestions':[],
              'legal_conclusion':None,'state_written':False,'verified':False,'errors':[]}
        evidence=[]
        if zhihu.configured:
            try: evidence=zhihu.search(question)
            except ProviderError as e: base['errors'].append({'provider':'zhihu','message':str(e)})
        else: base['errors'].append({'provider':'zhihu','message':'未配置知乎命令行，未发起外部请求'})
        base['evidence']=evidence
        if not llm.configured:
            return dict(base,status='provider_unavailable',notice='未配置大模型接口，未发起外部请求；证据列表仅来自已配置的检索源')
        if not evidence: base['errors'].append({'provider':'llm','message':'无外部证据；仅允许提示证据不足'})
        prompt=self.research_prompt(data,question,evidence)
        try: base['analysis']=llm.complete(SYSTEM_PROMPT,prompt)
        except ProviderError as e:
            return dict(base,status='provider_error',notice=str(e))
        return dict(base,status='ok',notice='模型生成的整理意见，仅供人工参考；证据未经核对原文，不构成法律结论')

    @staticmethod
    def research_prompt(data,question,evidence):
        lines=['业务方向：'+data['direction'],'目标法域：'+data['market'],'公开问题：'+question,'','可用外部证据：']
        if evidence:
            for i,e in enumerate(evidence,1): lines.append(f"{i}. {e['title']}（{e.get('url') or '无链接'}）")
        else: lines.append('（无）')
        lines+=['','要求：只用上述证据回答；证据不足处明确写“证据不足”；不得给出法律通过或合规结论；不得编造来源。']
        return '\n'.join(lines)

    def dispatch(self,method,path,body,token):
        with self.lock:
            return self._dispatch(method,path,body,token)

    def _dispatch(self,method,path,body,token):
        url=urlsplit(path); parts=url.path.strip('/').split('/'); query=parse_qs(url.query)
        compat=frontend_dispatch(self,method,url.path,body,token,Fault)
        if compat is not None: return compat
        if method=='GET' and url.path=='/health':
            llm,zhihu=self.provider_set()
            return {'status':'ok','catalog_count':len(self.catalog),'provider_configured':llm.configured,
                    'llm_configured':llm.configured,'llm_model_set':bool(llm.model),
                    'zhihu_cli_configured':zhihu.configured}
        if method=='POST' and url.path=='/api/cases':
            data=self.profile(body); cid=secrets.token_hex(12); key=secrets.token_urlsafe(32)
            self.db.execute('INSERT INTO cases VALUES(?,?,?,?)',(cid,key,1,json.dumps(data))); self.db.commit()
            row,data=self.case(cid,key); return dict(self.snapshot(row,data),token=key)
        if len(parts)<3 or parts[:2]!=['api','cases']: raise Fault('接口不存在',404)
        row,data=self.case(parts[2],token); action=parts[3] if len(parts)==4 else ''
        if method=='GET' and not action: return self.snapshot(row,data)
        if method=='GET' and action=='data':
            try: result=self.data_store.search(query.get('table',['interest_rates'])[0],data['direction'],data['market'])
            except ValueError as e: raise Fault(str(e))
            return dict(result,revision=row['revision'],direction=data['direction'],market=data['market'])
        if method=='PATCH' and not action:
            self.check_revision(row,body); data=self.profile(body)
            self.db.execute('UPDATE cases SET data=?,revision=revision+1 WHERE id=?',(json.dumps(data),row['id'])); self.db.commit()
            return self.snapshot(*self.case(row['id'],token))
        if method=='GET' and action=='search':
            q=query.get('q',[''])[0].strip().lower()
            matches=[x for x in self.catalog if x['jurisdiction']==data['market'] and (not q or q in x['title'].lower())]
            return {'revision':row['revision'],'market':data['market'],'items':matches[:80],'total':len(matches),'unknown_jurisdiction_count':sum(x['jurisdiction'] is None for x in self.catalog),'notice':'未知法域资料不进入目标法域结果；无匹配不代表没有相关法律','official_directory':self.directory(data['market'])}
        if method=='POST' and action=='calculate':
            self.check_revision(row,body); p=body.get('parameters',{})
            if not isinstance(p,dict): raise Fault('parameters 必须为对象')
            required=['quantity','unit_price','unit_cost','fixed_cost']; missing=[k for k in required if p.get(k) is None]
            for k,v in p.items():
                if k not in required or isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0: raise Fault('参数须为非负有限数值')
            value=None if missing else p['quantity']*(p['unit_price']-p['unit_cost'])-p['fixed_cost']
            if value is not None and not math.isfinite(value): raise Fault('结果超出数值范围')
            return {'revision':row['revision'],'status':'不可计算' if missing else '已计算','missing':missing,'profit':value,'formula':'quantity * (unit_price - unit_cost) - fixed_cost','notice':'单位与币种须由调用方统一；未包含税费、准入或法律判断；不写业务状态'}
        if method=='POST' and action in ('legacy-market-entry','legacy-remittance'):
            self.check_revision(row,body)
            if data['direction']!='inbound': raise Fault('入华专用模型不适用于出海')
            spec=importlib.util.spec_from_file_location('legacy_quant',ROOT/'legacy/quant-api/server.py')
            mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            result=mod.calculate(action.removeprefix('legacy-'),{'parameters':body.get('parameters',{}),'demo':body.get('demo',False)})
            return {'revision':row['revision'],'legacy_result':result,'state_written':False}
        if method=='POST' and action=='research':
            self.check_revision(row,body)
            question=body.get('question','')
            if body.get('authorized_public_question') is not True: raise Fault('仅查询用户明确授权的公开问题',403)
            if not isinstance(question,str) or not question.strip() or len(question)>2000: raise Fault('公开问题长度须为 1～2,000 字')
            return self.research(row,data,question.strip())
        if method=='GET' and action=='report':
            return dict(self.snapshot(row,data), evidence=[], recommendations=[{'node':n,'action':'补充本案资料并核验目标法域依据','basis':[],'verified':False} for n in NODES],notice='当前版本待办报告；不含法律通过结论，旧版档案报告不参与当前业务')
        raise Fault('接口不存在',404)

    @staticmethod
    def check_revision(row,body):
        if type(body.get('revision')) is not int or body['revision']!=row['revision']: raise Fault('事实版本已变化，请刷新',409)

    @staticmethod
    def directory(market):
        sites={'CN':[('中国政府网','https://www.gov.cn/')],'US':[('美国政府门户','https://www.usa.gov/')],'GB':[('英国政府门户','https://www.gov.uk/')],'EU':[('欧盟法律门户','https://eur-lex.europa.eu/')],'SG':[('新加坡政府门户','https://www.gov.sg/')],'JP':[('日本法令检索','https://elaws.e-gov.go.jp/')]}
        return [{'title':t,'url':u,'jurisdiction':market,'year':None,'verification':'官方入口目录；本次未联网核验正文'} for t,u in sites[market]]

def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def run_request(self):
            try:
                if self.command=='GET' and urlsplit(self.path).path in ('/','/original-demo.html','/connect.html'):
                    names={'/':'index.html','/original-demo.html':'original-demo.html','/connect.html':'connect.html'}
                    p=ROOT/'static'/names[urlsplit(self.path).path]; raw=p.read_bytes(); content='text/html; charset=utf-8'; code=200
                else:
                    if self.headers.get('Origin') and self.headers['Origin'] not in ('http://'+self.headers.get('Host',''),'https://'+self.headers.get('Host','')): raise Fault('拒绝跨站请求',403)
                    size=int(self.headers.get('Content-Length','0'))
                    if size<0 or size>65536: raise Fault('请求过大',413)
                    body=json.loads(self.rfile.read(size)) if size else {}
                    if not isinstance(body,dict): raise Fault('请求须为对象')
                    result=app.dispatch(self.command,self.path,body,self.headers.get('Authorization','').removeprefix('Bearer '))
                    raw=json.dumps(result,ensure_ascii=False,allow_nan=False).encode(); content='application/json; charset=utf-8'; code=200
            except (Fault,ValueError,TypeError) as e:
                code=getattr(e,'status',422); raw=json.dumps({'error':str(e)},ensure_ascii=False).encode(); content='application/json; charset=utf-8'
            self.send_response(code); self.send_header('Content-Type',content); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(raw)
        do_GET=do_POST=do_PATCH=do_PUT=run_request
    return Handler

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=int(os.environ.get('PORT','8765'))); p.add_argument('--host',default=os.environ.get('HOST','127.0.0.1')); args=p.parse_args()
    app=App(ROOT/'cases.sqlite',ROOT/'library'); print(f'http://127.0.0.1:{args.port}',flush=True)
    ThreadingHTTPServer((args.host,args.port),handler(app)).serve_forever()
