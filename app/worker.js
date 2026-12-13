// 爆款选题工作台 · Cloudflare Worker
// 静态页面由 assets 提供；这里只负责把 /api/* 转发给 api.monid.ai。
// Key 由用户在页面里填写，随请求头带过来，只做转发，不保存、不记录。

const API = 'https://api.monid.ai';

const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });

async function forward(method, path, key, body) {
  const r = await fetch(API + path, {
    method,
    headers: { authorization: `Bearer ${key}`, 'content-type': 'application/json', 'user-agent': 'viral-topic-workbench/1.0' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  return new Response(text, { status: r.status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
}

// SSRF：拦截内网/私网/回环字面 IP 与 localhost（域名解析到内网的rebinding在Worker内无法预检，见交付说明）
function isPrivateHost(h) {
  h = (h || '').toLowerCase();
  if (h === 'localhost' || h.endsWith('.local') || h === '::1' || h === '[::1]') return true;
  const m = h.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (m) {
    const a = +m[1], b = +m[2];
    return a === 0 || a === 10 || a === 127 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31) || (a === 169 && b === 254) || (a === 100 && b >= 64 && b <= 127);
  }
  const bare = h.replace(/^\[|\]$/g, '');
  if (bare.includes(':')) {
    if (bare === '::1' || bare === '::') return true;
    const f = bare.split(':')[0];
    return /^f[cd]/i.test(f) || /^fe[89ab]/i.test(f);
  }
  return false;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (!url.pathname.startsWith('/api/')) return env.ASSETS.fetch(req);

    // 只接受本站页面发来的请求
    const origin = req.headers.get('origin');
    if (origin && new URL(origin).host !== url.host) return json({ error: 'forbidden' }, 403);

    // 自定义 OpenAI 兼容接口：只读 X-LLM-Key（不校验 Monid Key），流式透传；Key 绝不记录
    if (url.pathname === '/api/llm' && req.method === 'POST') {
      const lk = (req.headers.get('x-llm-key') || '').trim();
      if (!lk || lk.length > 4000) return json({ error: '缺少 Key' }, 400);
      let b;
      try { b = await req.json(); } catch { return json({ error: 'bad json' }, 400); }
      if (typeof b?.baseUrl !== 'string' || typeof b?.model !== 'string' || !Array.isArray(b?.messages)) return json({ error: 'bad request' }, 400);
      let target;
      try { target = new URL(b.baseUrl.replace(/\/+$/, '') + '/chat/completions'); } catch { return json({ error: 'bad url' }, 400); }
      if (target.protocol !== 'https:' || isPrivateHost(target.hostname)) return json({ error: 'forbidden' }, 403);
      let r;
      try {
        const ocRaw = (req.headers.get('x-opencode-session') || '').trim();
        r = await fetch(target.toString(), {
          method: 'POST',
          headers: { authorization: `Bearer ${lk}`, 'content-type': 'application/json', 'user-agent': 'viral-topic-workbench/1.0', 'x-opencode-session': /^[A-Za-z0-9._-]{1,128}$/.test(ocRaw) ? ocRaw : crypto.randomUUID() },
          body: JSON.stringify({ model: b.model, messages: b.messages, stream: !!b.stream }),
        });
      } catch { return json({ error: 'upstream unreachable' }, 502); }
      return new Response(r.body, { status: r.status, headers: { 'content-type': r.headers.get('content-type') || 'text/event-stream', 'cache-control': 'no-store' } });
    }

    // 拉取自定义接口的模型列表（GET {baseUrl}/models）；Key 可选，绝不记录
    if (url.pathname === '/api/llm-models' && req.method === 'GET') {
      const lk = (req.headers.get('x-llm-key') || '').trim().slice(0, 4000);
      let target;
      try { target = new URL((url.searchParams.get('baseUrl') || '').replace(/\/+$/, '') + '/models'); } catch { return json({ error: 'bad url' }, 400); }
      if (target.protocol !== 'https:' || isPrivateHost(target.hostname)) return json({ error: 'forbidden' }, 403);
      const ocRaw = (req.headers.get('x-opencode-session') || '').trim();
      const headers = { 'user-agent': 'viral-topic-workbench/1.0', 'x-opencode-session': /^[A-Za-z0-9._-]{1,128}$/.test(ocRaw) ? ocRaw : crypto.randomUUID() };
      if (lk) headers.authorization = `Bearer ${lk}`;
      let r;
      try { r = await fetch(target.toString(), { headers }); }
      catch { return json({ error: 'upstream unreachable' }, 502); }
      return new Response(r.body, { status: r.status, headers: { 'content-type': r.headers.get('content-type') || 'application/json', 'cache-control': 'no-store' } });
    }

    const key = (req.headers.get('x-monid-key') || '').trim();
    if (!key || key.length > 400) return json({ error: '缺少 Key' }, 400);

    // 开始一次调用：{ provider, endpoint, input }
    if (url.pathname === '/api/start' && req.method === 'POST') {
      let b;
      try { b = await req.json(); } catch { return json({ error: 'bad json' }, 400); }
      if (typeof b?.provider !== 'string' || typeof b?.endpoint !== 'string') return json({ error: 'bad request' }, 400);
      const body = { provider: b.provider, endpoint: b.endpoint };
      if (b.input) body.input = b.input;
      return forward('POST', '/v1/run', key, body);
    }
    // 查询调用状态
    const m = url.pathname.match(/^\/api\/runs\/([A-Za-z0-9_-]{6,64})$/);
    if (m && req.method === 'GET') return forward('GET', `/v1/runs/${m[1]}`, key);
    // 余额
    if (url.pathname === '/api/balance' && req.method === 'GET') return forward('GET', '/v1/wallet/balance', key);
    // 结果太大时 Monid 给的下载链接，只允许 sfs.monid.ai
    if (url.pathname === '/api/file' && req.method === 'GET') {
      let u;
      try { u = new URL(url.searchParams.get('u') || ''); } catch { return json({ error: 'bad url' }, 400); }
      const h = u.hostname;
      if (u.protocol !== 'https:' || !(h === 'sfs.monid.ai' || (h.startsWith('sfs.') && h.endsWith('.monid.ai')))) return json({ error: 'forbidden' }, 403);
      const r = await fetch(u.toString());
      return new Response(r.body, { status: r.status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
    }
    return json({ error: 'not found' }, 404);
  },
};
