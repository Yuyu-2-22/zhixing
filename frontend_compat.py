"""Compatibility API for the user-provided frontend; no legal clearance."""
import json, secrets

def dispatch(app, method, path, body, token, Fault):
    if path == '/api/health' and method == 'GET':
        llm, zhihu = app.provider_set()
        return {'status':'ok','capabilities':{'serverSidePersistence':True,'deterministicEngine':False,'documentParsing':{},'llmConfigured':llm.configured,'zhihuAdapterConfigured':zhihu.configured},'basisVersion':'compat-pending-review'}
    if not (path.startswith('/api/enterprises') or path in ('/api/auth/session','/api/me')): return None
    db=app.db
    db.execute('CREATE TABLE IF NOT EXISTS frontend_sessions(token TEXT PRIMARY KEY, member_id TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS frontend_profiles(id TEXT PRIMARY KEY, owner TEXT, revision INTEGER, profile TEXT)')
    if path=='/api/auth/session' and method=='POST':
        # Anonymous isolated demo session; knowing another email grants no access.
        key=secrets.token_urlsafe(32);mid=secrets.token_hex(12)
        db.execute('INSERT INTO frontend_sessions VALUES (?,?)',(key,mid));db.commit()
        return {'token':key,'member':{'id':mid,'displayName':'演示会话'}}
    session=db.execute('SELECT member_id FROM frontend_sessions WHERE token=?',(token,)).fetchone()
    if not session: raise Fault('无权访问档案',403)
    owner=session[0]
    def items():return [{'id':r['id'],'is_example':False} for r in db.execute('SELECT id FROM frontend_profiles WHERE owner=?',(owner,))]
    if path=='/api/me' and method=='GET':return {'member':{'id':owner,'displayName':'演示会话'},'enterprises':items()}
    if path=='/api/enterprises' and method=='GET':return {'items':items()}
    if path=='/api/enterprises' and method=='POST':
        profile=body.get('profile')
        if not isinstance(profile,dict):raise Fault('需要 profile 对象')
        eid=secrets.token_hex(12)
        db.execute('INSERT INTO frontend_profiles VALUES(?,?,?,?)',(eid,owner,1,json.dumps(profile)));db.commit()
        return {'enterpriseId':eid,'profile':profile,'seq':1}
    parts=path.strip('/').split('/')
    if len(parts)<4:raise Fault('接口不存在',404)
    row=db.execute('SELECT * FROM frontend_profiles WHERE id=? AND owner=?',(parts[2],owner)).fetchone()
    if not row:raise Fault('无权访问档案',403)
    action='/'.join(parts[3:]);revision=row['revision']
    if action=='profile' and method=='GET':return {'profile':json.loads(row['profile']),'seq':revision,'factVersionId':str(revision)}
    if action=='profile' and method=='PUT':
        profile=body.get('profile')
        if not isinstance(profile,dict):raise Fault('需要 profile 对象')
        old=json.loads(row['profile']);changed=[k for k in profile if profile[k]!=old.get(k)]
        revision+=1
        db.execute('UPDATE frontend_profiles SET revision=?,profile=? WHERE id=?',(revision,json.dumps(profile),row['id']));db.commit()
        return {'profile':profile,'seq':revision,'factVersionId':str(revision),'changedLabels':changed}
    if action=='flow/state' and method=='POST':
        return {'code':'S0','label':'待核验：未完成材料解析与业务规则联调','factVersionId':str(revision),'basisVersion':'compat-pending-review','documents':{'hard':[]},'legal_conclusion':None}
    if action=='notifications' and method=='GET':return {'items':[]}
    if action=='zhihu/poll' and method=='POST':return {'status':'not_configured','adapterConfigured':False,'newAnswers':0,'deduped':0}
    raise Fault('此兼容接口尚未实现',501)
