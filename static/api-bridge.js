/* 知行 · 前端接入桥
 *
 * 作用：把三入口原型从纯本地原型接到后端，而不改动原有视觉与业务引擎代码。
 * 做法：等原型脚本初始化完成后，覆盖 persist / restore，并劫持回流相关动作。
 *
 * 设计约束：
 * - 后端不可达时自动退回离线模式，原型行为完全不变（不阻塞演示）。
 * - 在线模式下，档案落库、回流走服务端真实轮询；未配置知乎凭证时显示 not_configured，
 *   绝不伪造回答。
 * - 服务端返回的结论（calcId / 事实版本 / 状态）为权威值；前端计算仅作即时预览。
 */
(function () {
  'use strict';

  var API = (window.ZHIXING_API_BASE || '').replace(/\/$/, '');
  var TOKEN_KEY = 'zhixing-token';
  var bridge = {
    online: false,
    token: null,
    member: null,
    enterprises: [],
    activeEnterpriseId: null,
    capabilities: null,
    idMap: {},          // 前端本地 id -> 服务端 enterprise_id
    serverState: null,  // 最近一次服务端状态
    lastError: null
  };
  window.ZhixingBridge = bridge;

  function readToken() {
    try { return localStorage.getItem(TOKEN_KEY); } catch (e) { return null; }
  }
  function writeToken(value) {
    try { if (value) localStorage.setItem(TOKEN_KEY, value); } catch (e) { /* ignore */ }
  }

  function request(method, path, payload) {
    return new Promise(function (resolve, reject) {
      var xhr = new XMLHttpRequest();
      xhr.open(method, API + path, true);
      xhr.setRequestHeader('Content-Type', 'application/json');
      if (bridge.token) xhr.setRequestHeader('Authorization', 'Bearer ' + bridge.token);
      xhr.timeout = 20000;
      xhr.onload = function () {
        var body = null;
        try { body = JSON.parse(xhr.responseText || 'null'); } catch (e) { body = null; }
        if (xhr.status >= 200 && xhr.status < 300) return resolve(body);
        var err = new Error((body && body.error && body.error.message) || ('HTTP ' + xhr.status));
        err.status = xhr.status;
        err.code = body && body.error && body.error.code;
        err.detail = body && body.error && body.error.detail;
        reject(err);
      };
      xhr.onerror = function () { reject(new Error('network_error')); };
      xhr.ontimeout = function () { reject(new Error('timeout')); };
      xhr.send(method === 'GET' ? null : JSON.stringify(payload || {}));
    });
  }
  bridge.request = request;

  function banner(text, kind) {
    var host = document.getElementById('zx-bridge-banner');
    if (!host) {
      host = document.createElement('div');
      host.id = 'zx-bridge-banner';
      host.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:9999;padding:8px 14px;' +
        'font:13px/1.5 system-ui,sans-serif;text-align:center;';
      document.body.appendChild(host);
    }
    host.style.background = kind === 'bad' ? '#fdecea' : kind === 'warn' ? '#fff6e5' : '#e8f1ff';
    host.style.color = kind === 'bad' ? '#8a1c13' : kind === 'warn' ? '#7a5200' : '#123a6b';
    host.style.borderTop = '1px solid ' +
      (kind === 'bad' ? '#f2b8b2' : kind === 'warn' ? '#f0d79a' : '#b9d4ff');
    host.textContent = text;
  }
  bridge.banner = banner;

  /* ---------- 档案与服务端互转 ---------- */

  function toServerProfile(company) {
    var out = {};
    Object.keys(company).forEach(function (key) {
      if (key === 'id' || key === 'demoReplies' || key === 'demoTasks') return;
      out[key] = company[key];
    });
    return out;
  }

  function fromServerProfile(profile, enterpriseId, localId) {
    var company = JSON.parse(JSON.stringify(profile || {}));
    company.id = localId || ('srv-' + enterpriseId);
    company.demoReplies = [];
    company.demoTasks = [];
    bridge.idMap[company.id] = enterpriseId;
    return company;
  }
  bridge.enterpriseIdFor = function (localId) { return bridge.idMap[localId] || null; };

  /* ---------- 在线模式下的持久化 ---------- */

  function installPersistence(ctx) {
    ctx.onPersist = function () {
      if (!bridge.online) { ctx.onPersist = null; return null; }
      var state = ctx.getState();
      var company = state.companies.filter(function (c) { return c.id === state.activeId; })[0];
      if (!company) return '';
      var eid = bridge.idMap[company.id];
      var payload = { profile: toServerProfile(company) };
      var call = eid
        ? request('PUT', '/api/enterprises/' + eid + '/profile', payload)
        : request('POST', '/api/enterprises', payload);
      call.then(function (result) {
        if (!eid && result && result.enterpriseId) {
          bridge.idMap[company.id] = result.enterpriseId;
          eid = result.enterpriseId;
          bridge.activeEnterpriseId = eid;
        }
        var changed = (result && result.changedLabels) || [];
        if (changed.length) {
          banner('已保存到服务端（事实版本第 ' + result.seq + ' 版）：关键字段「' +
            changed.join('、') + '」变更，依赖旧版本的结论已失效（S4），需重新核验。', 'warn');
        }
        return refreshServerState();
      }).catch(function (err) {
        if (err.status === 422) {
          banner('服务端校验未通过：' + err.message +
            (err.detail ? '（字段：' + Object.keys(err.detail).join('、') + '）' : ''), 'bad');
        } else {
          banner('服务端写入失败：' + err.message + '（本地状态保留，未写入服务端）', 'bad');
        }
      });
      return '';
    };
  }

  function refreshServerState() {
    var eid = bridge.activeEnterpriseId;
    if (!bridge.online || !eid) return Promise.resolve(null);
    return request('POST', '/api/enterprises/' + eid + '/flow/state', {})
      .then(function (state) {
        bridge.serverState = state;
        var hard = (state.documents && state.documents.hard) || [];
        var text = '在线模式 · 服务端状态 ' + state.code + ' ' + state.label +
          '（事实版本 ' + state.factVersionId + '，口径 ' + state.basisVersion + '）';
        if (hard.length) text += ' · 硬冲突 ' + hard.length + ' 项，社区经验不能解除';
        banner(text, state.code === 'S5' ? 'info' : 'warn');
        return state;
      })
      .catch(function () { return null; });
  }
  bridge.refreshServerState = refreshServerState;

  /* ---------- 初始化：握手、取企业、接入 ---------- */

  function bootstrap(ctx) {
    return request('GET', '/api/health', null).then(function (health) {
      bridge.capabilities = health.capabilities;
      bridge.token = readToken();
      var known = bridge.token ? request('GET', '/api/me', null).catch(function () {
        bridge.token = null; writeToken(null); return null;
      }) : Promise.resolve(null);
      return known.then(function (me) {
        if (me && me.enterprises && me.enterprises.length) {
          bridge.member = me.member;
          bridge.enterprises = me.enterprises;
          return { member: me.member, enterprises: me.enterprises };
        }
        return openSession();
      });
    }).then(function (session) {
      if (!session) throw new Error('no_session');
      bridge.member = session.member;
      bridge.token = session.token || bridge.token;
      if (session.token) writeToken(session.token);
      return loadEnterprises();
    }).then(function (list) {
      bridge.online = true;
      adoptEnterprises(ctx, list);
      installPersistence(ctx);
      hookReflow(ctx);
      describeCapabilities();
      return true;
    }).catch(function (err) {
      bridge.online = false;
      banner('离线模式：未连接后端（' + (err.message || err) + '）。这是原型数据，不会写入服务端。', 'warn');
      return false;
    });
  }

  // 没有令牌时用示例身份开会话；生产环境应替换为真实登录
  function openSession() {
    return request('POST', '/api/auth/session', {
      email: 'operator@example.com', displayName: '示例经办人'
    }).then(function (session) {
      bridge.token = session.token;
      writeToken(session.token);
      return { member: session.member, token: session.token };
    });
  }

  function loadEnterprises() {
    return request('GET', '/api/enterprises').then(function (data) {
      bridge.enterprises = data.items || [];
      if (!bridge.enterprises.length) {
        return request('POST', '/api/enterprises', {
          profile: {
            nameZh: '我的企业（待补充）', nameEn: '', entityType: '', industry: '',
            regCapital: '', currency: 'CNY', region: '', city: '',
            shareholders: [{ name: '', type: '境外法人', country: '', ratio: '' }],
            mainBusiness: '', bizModel: '', stage: ''
          }, role: 'cn_operator'
        }).then(function (created) {
          return request('GET', '/api/enterprises')
            .then(function (again) { return again.items || []; });
        });
      }
      return bridge.enterprises;
    });
  }

  // 用服务端企业替换前端企业列表（服务端为事实来源）
  var profileCache = {};
  function adoptEnterprises(ctx, list) {
    var state = ctx.getState();
    var wanted = [];
    list.forEach(function (item) { wanted.push(item.id); });
    var loads = wanted.map(function (eid) {
      return request('GET', '/api/enterprises/' + eid + '/profile')
        .then(function (data) {
          profileCache[eid] = data;
          return data;
        }).catch(function () { return null; });
    });
    return Promise.all(loads).then(function (profiles) {
      var companies = [];
      profiles.forEach(function (data, index) {
        if (!data) return;
        var enterprise = list[index];
        var localId = 'srv-' + enterprise.id;
        var company = fromServerProfile(data.profile, enterprise.id, localId);
        company.id = localId;
        bridge.idMap[localId] = enterprise.id;
        if (enterprise.is_example) company.isExample = true;
        companies.push(company);
      });
      if (!companies.length) return;
      state.companies = companies;
      state.activeId = companies[0].id;
      bridge.activeEnterpriseId = bridge.idMap[companies[0].id];
      if (typeof ctx.render === 'function') ctx.render();
    });
  }

  function describeCapabilities() {
    var caps = bridge.capabilities || {};
    var parts = ['在线模式 · 服务端已接管档案存储与结论计算'];
    parts.push(caps.zhihuAdapterConfigured
      ? '知乎接口已配置'
      : '知乎接口未配置：轮询将返回 not_configured，不生成任何回答');
    parts.push(caps.llmConfigured ? '表达层已接入模型' : '未配置模型：表达层使用确定性模板');
    var parse = caps.documentParsing || {};
    parts.push('文件解析 ' + Object.keys(parse).filter(function (k) { return parse[k]; }).join('/'));
    banner(parts.join(' · '), 'info');
  }

  /* ---------- 回流：改用服务端真实端点 ---------- */

  function hookReflow(ctx) {
    ctx.interceptAction = function (act, btn, company) {
      var eid = bridge.activeEnterpriseId;
      if (!bridge.online || !eid) return false;

      if (act === 'simulate-reply') {
        request('POST', '/api/enterprises/' + eid + '/zhihu/poll', { force: true })
          .then(function (result) {
            if (result.status === 'no_tracking') {
              banner('尚未绑定已发布问题：请先在脱敏求助中确认脱敏稿并发布，再绑定问题链接。' +
                '（服务端不会自行发帖）', 'warn');
            } else if (!result.adapterConfigured) {
              banner('知乎接口未配置，本轮未获取任何回答；已保留上次成功结果，未伪造数据。' +
                '可用「手工导入经验」作为降级通道。', 'warn');
            } else {
              banner('轮询完成：新增 ' + result.newAnswers + ' 条，去重 ' + result.deduped + ' 条。',
                'info');
            }
            return pullNotifications(ctx, eid);
          }).catch(function (err) {
            banner('轮询失败：' + err.message + '（未生成任何回答）', 'bad');
          });
        return true;
      }

      if (act === 'adopt-reply' || act === 'dismiss-reply') {
        var localId = btn.getAttribute('data-reply');
        var mapping = (bridge.notificationMap || {})[localId];
        if (!mapping) {
          // 服务端没有这条消息（来自离线模拟），交回原型处理
          return false;
        }
        var path = '/api/enterprises/' + eid + '/notifications/' + mapping + '/' +
          (act === 'adopt-reply' ? 'adopt' : 'dismiss');
        request('POST', path, {}).then(function (result) {
          if (act === 'adopt-reply' && result.blocksPreaudit === false) {
            banner('已生成服务端待办（' + result.taskId + '）。该待办来源于社区线索，不参与预审判定。',
              'info');
          }
          return pullNotifications(ctx, eid);
        }).catch(function (err) {
          banner('操作失败：' + err.message, 'bad');
        });
        return true;
      }

      return false;
    };
  }

  // 拉取服务端消息并映射为前端可用的 demoReplies 结构（仅展示层）
  bridge.notificationMap = {};
  function pullNotifications(ctx, eid) {
    return request('GET', '/api/enterprises/' + eid + '/notifications', null)
      .then(function (data) {
        var state = ctx.getState();
        var company = state.companies.filter(function (c) { return c.id === state.activeId; })[0];
        if (!company) return;
        bridge.notificationMap = {};
        company.demoReplies = (data.items || []).map(function (item) {
          var localId = 'srv-' + item.id;
          bridge.notificationMap[localId] = item.id;
          return {
            id: localId,
            question: '问题 ' + item.answer.questionId + ' · 第 ' + item.answer.version + ' 版',
            text: item.answer.content,
            summary: item.summary + '（适用性：' + item.applicability + '）',
            status: item.status === 'new' ? 'new' : item.status === 'adopted' ? 'adopted' : 'dismissed',
            t: item.createdAt,
            serverId: item.id,
            layer: item.evidenceLayer
          };
        });
        if (typeof ctx.render === 'function') ctx.render();
      }).catch(function () { /* 消息拉取失败不阻塞主流程 */ });
  }
  bridge.pullNotifications = pullNotifications;

  /* ---------- 对外暴露给原型脚本 ---------- */

  function exposeHooks() {
    if (!window.ZhixingApp) return false;
    window.ZhixingApp.persist = function () { return ''; };
    return true;
  }

  function start() {
    var attempts = 0;
    var timer = setInterval(function () {
      attempts += 1;
      var ctx = window.ZhixingApp;
      if (ctx && ctx.getState) {
        clearInterval(timer);
        exposeHooks();
        bootstrap(ctx).then(function (ok) {
          if (ok) {
            banner('在线模式 · 档案与服务端同步：' + bridge.enterprises.length +
              ' 家企业。示例企业为虚构数据。', 'info');
          }
        });
      } else if (attempts > 100) {
        clearInterval(timer);
      }
    }, 50);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
