"""Local integration service; Python standard library only."""
import importlib.util
import json
import math
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone

ROOT = Path(__file__).parent
VERSION = '0.1.0'

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'models' / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

market = load('market-entry-model.py')
remittance = load('remittance-loss-model.py')
MARKET = {'qty','price','cb_fixed','cb_var','gt_fixed','gt_extra','gt_var','gt_delay','cb_status','gt_status'}
REM = {'可分配利润','拟分红金额','滞留天数','年基准天数','资金成本率','存款收益率','汇率年波动率','汇率敞口天数','VaR置信水平z','补税基数','补税率','返工次数','单次返工费','单次返工费情景下限','单次返工费情景上限','补税概率','补税概率情景下限','补税概率情景上限'}

class Invalid(ValueError):
    def __init__(self, field, message):
        self.field = field
        super().__init__(message)

def calculate(kind, body):
    if not isinstance(body, dict) or set(body) - {'parameters','demo'}:
        raise Invalid('body', '只接受 parameters 和 demo')
    demo = body.get('demo', False)
    if not isinstance(demo, bool): raise Invalid('demo','必须为布尔值')
    values = body.get('parameters', {})
    if not isinstance(values, dict): raise Invalid('parameters','必须为对象')
    allowed = MARKET if kind == 'market-entry' else REM
    for key, value in values.items():
        if key not in allowed: raise Invalid(key,'不支持的参数')
        if key.endswith('_status'):
            if value not in ['满足','不满足','待核实','未知']: raise Invalid(key,'准入状态无效')
        elif value is None and key in ['单次返工费','补税概率']:
            pass
        elif isinstance(value, bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value < 0:
            raise Invalid(key,'必须为非负有限数值')
        elif ('概率' in key or key in ['补税率','资金成本率','存款收益率']) and value > 1:
            raise Invalid(key,'比例须在 0 到 1 之间')
    required = allowed - ({'gt_delay'} if kind == 'market-entry' else {'单次返工费','补税概率'})
    if not demo:
        for key in sorted(required):
            if key not in values: raise Invalid(key,'必填；示例参数仅在 demo=true 时启用')
    warnings = []
    if kind == 'market-entry':
        params = market.scenario_params(market.load_params()) if demo else {'gt_delay':0}
        params.update(values)
        params['monetize_delay'] = False
        result = market.evaluate(params)
        # Only confirmed schemes may be recommended.
        for s in result['schemes'].values(): s['eligible'] = s['status'] == '满足'
        candidates = [s for s in result['schemes'].values() if s['eligible']]
        result['recommended'] = max(candidates,key=lambda s:s['profit'])['label'] if candidates else None
        status = 'success' if candidates else 'needs_information'
        if any(s['status'] in ['待核实','未知'] for s in result['schemes'].values()): warnings.append('准入待确认；经济性比较不等于准入通过')
        warnings.append('当前接口采用线性成本；等待期不计入成本，暂不支持等待期资金化')
    else:
        params = remittance.load_params() if demo else {}
        if not demo and values.get('年基准天数',0) <= 0: raise Invalid('年基准天数','必须大于零')
        if '返工次数' in values and values['返工次数'] % 1: raise Invalid('返工次数','必须为整数')
        result = remittance.evaluate(params,values)
        status = 'blocked' if result['conflict'] > 0.005 else 'success'
        if status == 'blocked': warnings.append('分红金额超限；计算仅供预览，不能解除业务阻塞')
        if any(x['点估计'] is None for x in result['scenario_expected']):
            warnings.append('返工费或补税概率缺失；点估计保留 null')
            if status != 'blocked': status = 'needs_information'
        warnings.append('成本、情景损失和风险量不得加总为实际损失')
    return {'status':status,'model_version':VERSION,'calculated_at':datetime.now(timezone.utc).isoformat(),'currency':'CNY','period':'首年' if kind == 'market-entry' else '一次性','input_snapshot':body,'data_attribute':'合成演示及来源待核验参数' if demo else '调用方输入，未经来源核验','warnings':warnings,'result':result}

class Handler(BaseHTTPRequestHandler):
    def reply(self, code, data):
        raw = json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin','*')
        self.send_header('Access-Control-Allow-Headers','Content-Type')
        self.send_header('Access-Control-Allow-Methods','POST, GET, OPTIONS')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers(); self.wfile.write(raw)
    def do_OPTIONS(self): self.reply(200,{})
    def do_GET(self): self.reply(200,{'status':'ok','version':VERSION}) if self.path == '/health' else self.reply(404,{'error':'not_found'})
    def do_POST(self):
        if self.path not in ['/api/quant/market-entry','/api/quant/remittance']:
            self.reply(404,{'error':'not_found'}); return
        try:
            length = int(self.headers.get('Content-Length','0'))
            if length <= 0 or length > 65536: raise Invalid('body','请求大小无效')
            body = json.loads(self.rfile.read(length))
            self.reply(200,calculate(self.path.rsplit('/',1)[1],body))
        except (ValueError,TypeError,KeyError) as e:
            self.reply(422,{'status':'invalid_input','errors':[{'field':getattr(e,'field','parameters'),'message':str(e)}]})
        except Exception:
            self.reply(500,{'status':'error','message':'计算失败，请检查服务日志'})

if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(); parser.add_argument('--port',type=int,default=8765)
    args=parser.parse_args()
    print(f'Quant API: http://127.0.0.1:{args.port}')
    ThreadingHTTPServer(('127.0.0.1',args.port),Handler).serve_forever()
