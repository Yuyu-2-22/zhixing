"""外部能力适配层：大模型接口与知乎命令行。

只用标准库。密钥只在请求时从环境变量读取，不写入任何文件，也不返回给调用方。
任一侧未配置时抛 NotConfigured，绝不模拟结果。
"""
import json
import os
import subprocess
import time
from urllib.parse import urlencode
import urllib.error
import urllib.request

DEFAULT_TIMEOUT = 60.0
MAX_TEXT = 6000


def _env(name):
    value = os.environ.get(name, '')
    return value.strip() if isinstance(value, str) else ''


class NotConfigured(Exception):
    """缺少真实凭证或可执行命令，未发起外部请求。"""


class ProviderError(Exception):
    """已发起外部请求，但上游失败。"""


def _post(url, headers, payload, timeout):
    body = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()[:2000]
    except (urllib.error.URLError, OSError) as error:
        raise ProviderError('外部接口不可达（' + type(error).__name__ + '）') from None


def _scrub(text, secret):
    text = str(text)
    if secret:
        text = text.replace(secret, '[已隐藏]')
    return text[:400]


class LLMProvider:
    """兼容 Anthropic Messages 与 OpenAI Chat Completions 两种请求格式。"""

    def __init__(self, base_url='', api_key='', model='', api_style='anthropic', timeout=DEFAULT_TIMEOUT):
        self.base_url = (base_url or '').rstrip('/')
        self.api_key = api_key or ''
        self.model = model or ''
        self.api_style = api_style if api_style in ('anthropic', 'openai') else 'anthropic'
        self.timeout = timeout if isinstance(timeout, (int, float)) and 1 <= timeout <= 300 else DEFAULT_TIMEOUT

    @property
    def configured(self):
        return bool(self.base_url and self.api_key and self.model)

    def complete(self, system, prompt):
        if not self.configured:
            raise NotConfigured('未配置大模型接口，未发起外部请求')
        if self.api_style == 'openai':
            url = self.base_url + '/v1/chat/completions'
            headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.api_key}
            payload = {'model': self.model, 'max_tokens': 1200, 'messages': [
                {'role': 'system', 'content': system}, {'role': 'user', 'content': prompt}]}
        else:
            url = self.base_url + '/v1/messages'
            headers = {'Content-Type': 'application/json', 'x-api-key': self.api_key,
                       'anthropic-version': '2023-06-01'}
            payload = {'model': self.model, 'max_tokens': 1200, 'system': system,
                       'messages': [{'role': 'user', 'content': prompt}]}
        status, raw = _post(url, headers, payload, self.timeout)
        try:
            data = json.loads(raw.decode('utf-8', 'replace'))
        except ValueError:
            data = None
        if status != 200:
            message = ''
            if isinstance(data, dict):
                error = data.get('error')
                message = error.get('message', '') if isinstance(error, dict) else str(error or '')
            raise ProviderError('外部模型接口返回 ' + str(status) + ('：' + _scrub(message, self.api_key) if message else ''))
        text = self._text(data)
        if not text:
            raise ProviderError('外部模型接口返回空内容')
        return text[:MAX_TEXT]

    @staticmethod
    def _text(data):
        if not isinstance(data, dict):
            return ''
        if isinstance(data.get('content'), list):
            return '\n'.join(part.get('text', '') for part in data['content'] if isinstance(part, dict)).strip()
        choices = data.get('choices')
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            message = choices[0].get('message')
            if isinstance(message, dict) and isinstance(message.get('content'), str):
                return message['content'].strip()
        return ''


class ZhihuProvider:
    """调用知乎命令行取结构化结果。命令契约：<command...> "<question>"，stdout 输出 JSON。"""

    def __init__(self, command=None, timeout=DEFAULT_TIMEOUT):
        self.command = [str(part) for part in command if str(part).strip()] if isinstance(command, list) else []
        self.timeout = timeout if isinstance(timeout, (int, float)) and 1 <= timeout <= 300 else DEFAULT_TIMEOUT

    @property
    def configured(self):
        return bool(self.command)

    def search(self, question):
        if not self.configured:
            raise NotConfigured('未配置知乎命令行，未发起外部请求')
        try:
            done = subprocess.run(self.command + [question], capture_output=True, timeout=self.timeout, text=True,
                                  encoding='utf-8', errors='replace')
        except FileNotFoundError:
            raise ProviderError('知乎命令行不可执行：' + self.command[0]) from None
        except subprocess.TimeoutExpired:
            raise ProviderError('知乎命令行超时（' + str(int(self.timeout)) + ' 秒）') from None
        except OSError as error:
            raise ProviderError('知乎命令行启动失败（' + type(error).__name__ + '）') from None
        if done.returncode != 0:
            detail = (done.stderr or '').strip()[:200] or '无错误输出'
            raise ProviderError('知乎命令行退出码 ' + str(done.returncode) + '：' + detail)
        try:
            data = json.loads(done.stdout or '')
        except ValueError:
            raise ProviderError('知乎命令行输出不是 JSON，无法核对') from None
        return self.normalize(data)

    @staticmethod
    def normalize(data):
        if isinstance(data, dict):
            rows = data.get('items') or data.get('results') or data.get('data') or []
        else:
            rows = data
        if not isinstance(rows, list):
            raise ProviderError('知乎命令行输出结构无法识别')
        evidence = []
        for row in rows[:20]:
            if not isinstance(row, dict):
                continue
            title = row.get('title') or row.get('name')
            if not isinstance(title, str) or not title.strip():
                continue
            url = row.get('url') or row.get('link')
            evidence.append({
                'title': title.strip()[:300],
                'url': url.strip()[:800] if isinstance(url, str) and url.strip().startswith(('http://', 'https://')) else None,
                'source': '知乎命令行',
                'year': str(row.get('year'))[:4] if row.get('year') else None,
                'quote': str(row.get('quote') or row.get('excerpt') or '')[:400] or None,
                'verified': False,
                'notice': '外部检索结果，未经人工核对原文',
            })
        return evidence


class ZhihuHTTPProvider:
    """Official public-content search; server-side secret only."""
    def __init__(self, secret): self.secret=secret
    @property
    def configured(self): return bool(self.secret)
    def search(self, question):
        if not self.configured: raise NotConfigured('未配置知乎授权')
        url='https://developer.zhihu.com/api/v1/content/zhihu_search?'+urlencode({'Query':question,'Count':5})
        request=urllib.request.Request(url,headers={'Authorization':'Bearer '+self.secret,'X-Request-Timestamp':str(int(time.time())),'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request,timeout=45) as response: data=json.loads(response.read(2000000))
        except urllib.error.HTTPError as e: raise ProviderError('知乎搜索返回 HTTP '+str(e.code)) from None
        except (urllib.error.URLError,OSError,ValueError): raise ProviderError('知乎搜索不可达或响应无效') from None
        if not isinstance(data,dict) or data.get('Code')!=0:raise ProviderError('知乎搜索业务请求失败')
        payload=data.get('Data',{});rows=payload.get('Items') if isinstance(payload,dict) else None
        if not isinstance(rows,list):raise ProviderError('知乎搜索响应结构无效')
        mapped=[]
        for row in rows:
            if not isinstance(row,dict):continue
            mapped.append({'title':row.get('Title'),'url':row.get('Url'),'excerpt':row.get('ContentText'),'year':None})
        evidence=ZhihuProvider.normalize(mapped)
        for item in evidence:
            item['source']='知乎开放平台搜索';item['jurisdiction']=None
            item['notice']='社区检索摘要；年份与适用法域未核验，不构成法律依据'
        return evidence


def none_providers():
    return LLMProvider(), ZhihuProvider()


def load_providers(config=None):
    """环境变量优先，其次工作目录下的 providers.local.json；不含密钥则视为未配置。"""
    config = config if isinstance(config, dict) else {}
    llm_cfg = config.get('llm') if isinstance(config.get('llm'), dict) else {}
    zhihu_cfg = config.get('zhihu') if isinstance(config.get('zhihu'), dict) else {}
    command = zhihu_cfg.get('command')
    if not (isinstance(command, list) and command) and _env('ZHIHU_CLI_COMMAND'):
        command = _env('ZHIHU_CLI_COMMAND').split()
    llm = LLMProvider(
        base_url=_env('LLM_BASE_URL') or _env('ANTHROPIC_BASE_URL') or llm_cfg.get('base_url', ''),
        api_key=_env('LLM_API_KEY') or _env('ANTHROPIC_API_KEY'),
        model=_env('LLM_MODEL') or _env('ANTHROPIC_MODEL') or llm_cfg.get('model', ''),
        api_style=_env('LLM_API_STYLE') or llm_cfg.get('api_style', 'anthropic'),
        timeout=llm_cfg.get('timeout', DEFAULT_TIMEOUT),
    )
    return llm, (ZhihuHTTPProvider(_env('ZHIHU_ACCESS_SECRET')) if _env('ZHIHU_ACCESS_SECRET') else ZhihuProvider(command, zhihu_cfg.get('timeout', DEFAULT_TIMEOUT)))
