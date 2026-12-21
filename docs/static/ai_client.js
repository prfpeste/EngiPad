// AI assistant: talking to the provider (since 2.0, steps 2 and 6).
//
// Two parts, so that more can be added without touching the panel:
//   format     how a conversation is written for the provider (also tool
//              calls and their answers) and how its streamed answer is
//              read. The panel and the tools keep the conversation in ONE
//              shape (OpenAI's: system/user/assistant with tool_calls/tool);
//              a format turns it into its own request (request()) and reads
//              the answer back into {text, toolCalls} (read()):
//                openai     OpenAI-compatible chat completions (Google
//                           Gemini, OpenAI, Ollama, LM Studio ...)
//                anthropic  Anthropic Messages API (Claude)
//   transport  how the request travels:
//                proxy   the local desktop: app.py adds address, model and
//                        key (ai_proxy.py) and relays the stream; the key
//                        never comes to the browser.
//                direct  web and server version: the user's own key, kept
//                        in this browser (this tab only unless "Remember
//                        the key"), the request goes straight from the
//                        browser to the provider. Works only where the
//                        provider allows requests from web pages (CORS).
// window.EngiPadAIClient.create(transport, token) -> client or null.
(function () {
  'use strict';

  const ANTHROPIC_VERSION = '2023-06-01';
  const ANTHROPIC_MAX_TOKENS = 8192;     // required by Anthropic (as in ai_proxy.py)
  const RETRY_STATUS = [503, 529];       // overloaded: two more tries (as in ai_proxy.py)
  const RETRY_DELAYS_MS = [3000, 10000];
  const LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]', '::1'];

  // ------------------------------------------- the conversation, one shape

  function assistantTurn(text, calls) {
    return {
      role: 'assistant', content: text || null,
      tool_calls: calls.map(function (c) {
        const out = { id: c.id, type: 'function', function: { name: c.name, arguments: c.arguments || '{}' } };
        if (c.extra) out.extra_content = c.extra;
        return out;
      })
    };
  }

  function toolAnswer(call, content) {
    return { role: 'tool', tool_call_id: call.id, content: content };
  }

  function parseArguments(text) {
    try {
      const value = JSON.parse(text || '{}');
      return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
    } catch (e) { return {}; }
  }

  // ---------------------------------------------------------------- formats

  const FORMATS = {
    openai: {
      label: 'OpenAI-compatible',
      chatPath: 'chat/completions',
      modelsPath: 'models',
      headers: function (key) {
        return key ? { Authorization: 'Bearer ' + key } : {};
      },
      // The conversation as it is: OpenAI's own shape.
      request: function (messages, tools) {
        const body = { messages: messages };
        if (tools && tools.length) body.tools = tools;
        return body;
      },
      streamBody: function (model, request) {
        return Object.assign({ model: model, stream: true }, request);
      },
      testBody: function (model) {
        return { model: model, stream: false, messages: [{ role: 'user', content: 'Reply with the single word OK.' }] };
      },
      testAnswer: function (data) {
        return data.choices[0].message.content || '';
      },
      // One "data:" line of the stream -> new text, collect tool calls.
      // Tool calls come in pieces: index, id and name first, the
      // arguments (JSON text) in parts; some providers send all at once.
      read: function (data, calls) {
        if (data && data.error) throw new Error(errorText(data.error));
        const choice = data && data.choices && data.choices[0];
        const delta = choice && (choice.delta || choice.message);
        if (!delta) return '';
        (delta.tool_calls || []).forEach(function (piece, position) {
          const index = typeof piece.index === 'number' ? piece.index : position;
          const call = calls[index] || (calls[index] = { id: '', name: '', arguments: '' });
          if (piece.id) call.id = piece.id;
          const fn = piece.function || {};
          if (fn.name) call.name = fn.name;
          if (typeof fn.arguments === 'string') call.arguments += fn.arguments;
          else if (fn.arguments && typeof fn.arguments === 'object') call.arguments += JSON.stringify(fn.arguments);
          // Provider additions that must go back unchanged with the call:
          // Gemini 3 signs its "thinking" (extra_content.google.thought_signature)
          // and refuses the next request without it.
          if (piece.extra_content && typeof piece.extra_content === 'object') {
            call.extra = mergeExtra(call.extra || {}, piece.extra_content);
          }
        });
        return typeof delta.content === 'string' ? delta.content : '';
      },
      assistantTurn: assistantTurn,
      toolAnswer: toolAnswer
    },

    anthropic: {
      label: 'Anthropic',
      chatPath: 'messages',
      modelsPath: 'models?limit=1000',
      headers: function (key) {
        const h = { 'anthropic-version': ANTHROPIC_VERSION };
        if (key) h['x-api-key'] = key;
        return h;
      },
      // System text apart; tool calls are tool_use blocks of the assistant,
      // their answers tool_result blocks of the next user turn; turns of
      // the same role in a row become one.
      request: function (messages, tools) {
        const system = [];
        const out = [];
        function add(role, blocks) {
          if (!blocks.length) return;
          const last = out[out.length - 1];
          if (last && last.role === role) last.content = last.content.concat(blocks);
          else out.push({ role: role, content: blocks });
        }
        messages.forEach(function (m) {
          if (m.role === 'system') {
            if (m.content) system.push(m.content);
          } else if (m.role === 'user') {
            add('user', m.content ? [{ type: 'text', text: m.content }] : []);
          } else if (m.role === 'assistant') {
            const blocks = m.content ? [{ type: 'text', text: m.content }] : [];
            (m.tool_calls || []).forEach(function (c) {
              blocks.push({ type: 'tool_use', id: c.id, name: c.function.name, input: parseArguments(c.function.arguments) });
            });
            add('assistant', blocks);
          } else if (m.role === 'tool') {
            add('user', [{ type: 'tool_result', tool_use_id: m.tool_call_id, content: m.content || '' }]);
          }
        });
        const body = { messages: out };
        if (system.length) body.system = system.join('\n\n');
        if (tools && tools.length) {
          body.tools = tools.map(function (t) {
            return { name: t.function.name, description: t.function.description || '', input_schema: t.function.parameters || { type: 'object', properties: {} } };
          });
        }
        return body;
      },
      streamBody: function (model, request) {
        return Object.assign({ model: model, stream: true, max_tokens: ANTHROPIC_MAX_TOKENS }, request);
      },
      testBody: function (model) {
        return { model: model, max_tokens: 16, messages: [{ role: 'user', content: 'Reply with the single word OK.' }] };
      },
      testAnswer: function (data) {
        return (data.content || []).filter(function (b) { return b.type === 'text'; })
          .map(function (b) { return b.text; }).join('');
      },
      // Events: content_block_start (text or tool_use with id and name),
      // content_block_delta (text_delta or input_json_delta: the tool's
      // input as JSON text in parts), error.
      read: function (data, calls) {
        if (!data) return '';
        if (data.type === 'error') throw new Error(errorText(data.error));
        if (data.type === 'content_block_start' && data.content_block) {
          const block = data.content_block;
          if (block.type === 'tool_use') {
            const input = block.input && Object.keys(block.input).length ? JSON.stringify(block.input) : '';
            calls[data.index] = { id: block.id || '', name: block.name || '', arguments: input };
            return '';
          }
          return block.type === 'text' && typeof block.text === 'string' ? block.text : '';
        }
        if (data.type === 'content_block_delta' && data.delta) {
          if (data.delta.type === 'text_delta') return data.delta.text || '';
          if (data.delta.type === 'input_json_delta' && calls[data.index]) {
            calls[data.index].arguments += data.delta.partial_json || '';
          }
        }
        return '';
      },
      assistantTurn: assistantTurn,
      toolAnswer: toolAnswer
    }
  };

  function formatOf(name) {
    return FORMATS[name] || FORMATS.openai;
  }

  function mergeExtra(into, more) {
    Object.keys(more).forEach(function (key) {
      const value = more[key];
      if (value && typeof value === 'object' && !Array.isArray(value) && into[key] && typeof into[key] === 'object') {
        into[key] = mergeExtra(into[key], value);
      } else {
        into[key] = value;
      }
    });
    return into;
  }

  function errorText(error) {
    if (Array.isArray(error)) error = error[0] && (error[0].error || error[0]);
    if (error && error.error && typeof error.error.message === 'string') error = error.error;
    if (error && typeof error.message === 'string') return error.message;
    return typeof error === 'string' ? error : 'The provider sent an error.';
  }

  // Server-sent events: "data: {...}" lines ("event:" lines are skipped,
  // the data carries its type), "data: [DONE]" at the end (OpenAI).
  // -> {text, toolCalls: [{id, name, arguments}]}
  async function readStream(response, format, onText) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let text = '';
    const calls = [];
    function result() {
      const toolCalls = calls.filter(Boolean).filter(function (c) { return c.name; });
      toolCalls.forEach(function (c, i) { if (!c.id) c.id = 'call_' + Date.now().toString(36) + '_' + i; });
      return { text: text, toolCalls: toolCalls };
    }
    function handle(line) {
      line = line.replace(/\r$/, '');
      if (!line.startsWith('data:')) return false;
      const payload = line.slice(5).trim();
      if (payload === '[DONE]') return true;
      if (!payload) return false;
      let data;
      try { data = JSON.parse(payload); } catch (e) { return false; }   // keep-alive or partial noise
      const piece = format.read(data, calls);
      if (piece) {
        text += piece;
        onText(piece, text);
      }
      return false;
    }
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 1);
        if (handle(line)) { try { await reader.cancel(); } catch (e) { /* done anyway */ } return result(); }
      }
    }
    buffer += decoder.decode();
    if (buffer) handle(buffer);
    return result();
  }

  async function jsonOrError(response) {
    let data = null;
    try { data = await response.json(); } catch (e) { /* not JSON */ }
    if (!response.ok) {
      const message = data && data.error ? data.error : ('Error ' + response.status + '.');
      throw new Error(message);
    }
    return data || {};
  }

  // The workbook as the AI reads it (core/ai_view.py): in the web version
  // the Python of the page calculates it (static/web/web_shell.js), on a
  // server or the desktop the route ai/evaluate.
  function evaluator(token) {
    return async function (request, signal) {
      const shell = window.EngiPadShell;
      if (shell && typeof shell.aiEvaluate === 'function') return shell.aiEvaluate(request);
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['X-EngiPad-Token'] = token;
      const response = await fetch('ai/evaluate', {
        method: 'POST', headers: headers, cache: 'no-store', signal: signal, body: JSON.stringify(request)
      });
      return (await jsonOrError(response)).text || '';
    };
  }

  // ------------------------------------------------------- transport: proxy

  function proxyClient(token) {
    function send(path, body, signal) {
      const options = {
        method: body === undefined ? 'GET' : 'POST',
        headers: { 'X-EngiPad-Token': token },
        cache: 'no-store',
        signal: signal
      };
      if (body !== undefined) {
        options.headers['Content-Type'] = 'application/json';
        options.body = JSON.stringify(body);
      }
      return fetch('ai/' + path, options);   // relative: like the rest of the page
    }
    return {
      transport: 'proxy',
      // {profile, has_key, key_hint, path, formats}
      getConfig: async function () { return jsonOrError(await send('config')); },
      saveConfig: async function (profile, key, removeKey) {
        return jsonOrError(await send('config', { profile: profile, key: key || '', remove_key: !!removeKey }));
      },
      listModels: async function (profile, key) {
        return (await jsonOrError(await send('models', { profile: profile, key: key || '' }))).models || [];
      },
      test: async function (profile, key) {
        return (await jsonOrError(await send('test', { profile: profile, key: key || '' }))).answer || '';
      },
      // messages: the conversation (one shape); tools: definitions or null;
      // onText(piece, whole) while it streams. -> {text, toolCalls}
      // The desktop adds model and key and relays the stream unchanged.
      chat: async function (formatName, messages, onText, signal, tools) {
        const format = formatOf(formatName);
        const response = await send('chat', format.request(messages, tools), signal);
        if (!response.ok) await jsonOrError(response);
        return readStream(response, format, onText);
      },
      evaluate: evaluator(token)
    };
  }

  // ------------------------------------------------------ transport: direct

  const PROFILE_KEY = 'engipad_ai_profile';   // localStorage: format, address, model (no key)
  const KEY_KEY = 'engipad_ai_key';           // sessionStorage (this tab) or localStorage ("remember")

  function storage(kind) {
    try { return kind === 'local' ? window.localStorage : window.sessionStorage; } catch (e) { return null; }
  }

  function readJson(kind, name) {
    const s = storage(kind);
    try { return s ? JSON.parse(s.getItem(name) || 'null') : null; } catch (e) { return null; }
  }

  function writeJson(kind, name, value) {
    const s = storage(kind);
    if (!s) return;
    try {
      if (value === null) s.removeItem(name);
      else s.setItem(name, JSON.stringify(value));
    } catch (e) { /* full or blocked: kept for this page view only */ }
  }

  // The same rules as ai_proxy.check_base_url: https://, http:// only on
  // this computer; ends with "/".
  function checkBaseUrl(text) {
    const url = (text || '').trim();
    if (!url) throw new Error('Enter the address of the provider.');
    if (url.length > 500 || /\s/.test(url)) throw new Error('The address is not valid.');
    let parts;
    try { parts = new URL(url); } catch (e) { throw new Error('The address is not valid.'); }
    if ((parts.protocol !== 'https:' && parts.protocol !== 'http:') || !parts.hostname) {
      throw new Error('The address must start with https://.');
    }
    if (parts.username || parts.password) throw new Error('The address must not contain a user name or password.');
    if (parts.search || parts.hash || /[?#]/.test(url)) throw new Error('The address must not contain ? or #.');
    if (parts.protocol === 'http:' && LOCAL_HOSTS.indexOf(parts.hostname.toLowerCase()) < 0) {
      throw new Error('Use https:// (http:// only for a model on this computer, e.g. http://localhost:11434/v1/).');
    }
    return url.endsWith('/') ? url : url + '/';
  }

  function checkModel(text, need) {
    const model = (text || '').trim();
    if (!model) {
      if (need) throw new Error('Choose a model.');
      return '';
    }
    if (model.length > 200 || /[\s\x00-\x1f]/.test(model)) throw new Error('The model name is not valid.');
    return model;
  }

  function checkKey(text) {
    const key = (text || '').trim();
    if (key.length > 500 || /[\s\x00-\x1f]/.test(key)) throw new Error('The key is not valid (no spaces or line breaks).');
    return key;
  }

  function checkProfile(profile, needModel) {
    const p = profile || {};
    if (p.format && !FORMATS[p.format]) throw new Error('Unknown format.');
    return { format: p.format || 'openai', base_url: checkBaseUrl(p.base_url), model: checkModel(p.model, needModel) };
  }

  function keyHint(key) {
    return key && key.length >= 12 ? '\u2026' + key.slice(-4) : '';
  }

  const HINTS = {
    401: ' Check the key.', 403: ' Check the key.', 404: ' Check the address and the model.',
    429: ' Too many requests or the quota is used up.',
    503: ' The provider is overloaded right now. Try again in a moment or choose another model (Connection).',
    529: ' The provider is overloaded right now. Try again in a moment or choose another model (Connection).'
  };

  const BLOCKED = 'The provider cannot be reached from this page. Either the address is wrong, this ' +
    'computer is offline, or the provider does not allow requests straight from a web page (CORS). ' +
    'The desktop version of EngiPad sends the requests itself and has no such limit.';

  function wait(ms, signal) {
    return new Promise(function (resolve, reject) {
      const timer = setTimeout(resolve, ms);
      if (signal) signal.addEventListener('abort', function () {
        clearTimeout(timer);
        reject(new DOMException('Stopped', 'AbortError'));
      }, { once: true });
    });
  }

  function directClient() {
    function saved() {
      const raw = readJson('local', PROFILE_KEY) || {};
      const profile = {
        format: FORMATS[raw.format] ? raw.format : 'openai',
        base_url: typeof raw.base_url === 'string' ? raw.base_url : '',
        model: typeof raw.model === 'string' ? raw.model : ''
      };
      const inTab = readJson('session', KEY_KEY);
      const kept = readJson('local', KEY_KEY);
      const entry = inTab || kept;
      // a key belongs to its address
      const key = entry && typeof entry.key === 'string' && entry.base_url === profile.base_url ? entry.key : '';
      return { profile: profile, key: key, remember: !!(kept && kept.key && kept.base_url === profile.base_url) };
    }

    function publicView(s) {
      return {
        profile: s.profile, has_key: !!s.key, key_hint: keyHint(s.key), remember: s.remember,
        path: s.key ? (s.remember ? 'The key is kept in this browser.' : 'The key is kept in this tab only.') : '',
        formats: Object.keys(FORMATS), transport: 'direct'
      };
    }

    // A typed key wins; otherwise the saved key, but only for the saved address.
    function connection(profile, typedKey, needModel) {
      const clean = checkProfile(profile, needModel);
      const typed = checkKey(typedKey);
      if (typed) return Object.assign({ key: typed }, clean);
      const s = saved();
      return Object.assign({ key: s.profile.base_url === clean.base_url ? s.key : '' }, clean);
    }

    async function openOnce(conn, path, body, signal) {
      const format = formatOf(conn.format);
      const headers = Object.assign({ Accept: 'application/json, text/event-stream' }, format.headers(conn.key));
      if (conn.format === 'anthropic') headers['anthropic-dangerous-direct-browser-access'] = 'true';
      const options = {
        method: body === undefined ? 'GET' : 'POST', headers: headers, signal: signal,
        cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer'
      };
      if (body !== undefined) {
        headers['Content-Type'] = 'application/json';
        options.body = JSON.stringify(body);
      }
      let response;
      try {
        response = await fetch(conn.base_url + path, options);
      } catch (e) {
        if (e && e.name === 'AbortError') throw e;
        throw new Error(BLOCKED);
      }
      if (response.ok) return response;
      let detail = '';
      try { detail = errorText(await response.json()); } catch (e) { /* no JSON */ }
      if (detail === 'The provider sent an error.') detail = '';
      const error = new Error('The provider answered ' + response.status + '.' + (HINTS[response.status] || '') +
                              (detail ? ' (' + detail.slice(0, 300) + ')' : ''));
      error.status = response.status;
      throw error;
    }

    async function open(conn, path, body, signal) {
      for (let i = 0; ; i++) {
        try {
          return await openOnce(conn, path, body, signal);
        } catch (e) {
          if (RETRY_STATUS.indexOf(e.status) < 0 || i >= RETRY_DELAYS_MS.length) throw e;
          await wait(RETRY_DELAYS_MS[i], signal);
        }
      }
    }

    return {
      transport: 'direct',
      getConfig: async function () { return publicView(saved()); },
      // remember: keep the key in this browser (localStorage) instead of
      // this tab only (sessionStorage). A new address drops the key.
      saveConfig: async function (profile, key, removeKey, remember) {
        const clean = checkProfile(profile, false);
        const old = saved();
        let newKey = checkKey(key);
        if (!newKey) newKey = removeKey || clean.base_url !== old.profile.base_url ? '' : old.key;
        const keep = remember === undefined ? old.remember : !!remember;
        writeJson('local', PROFILE_KEY, clean);
        const entry = newKey ? { base_url: clean.base_url, key: newKey } : null;
        writeJson('session', KEY_KEY, entry);
        writeJson('local', KEY_KEY, entry && keep ? entry : null);
        return publicView(saved());
      },
      listModels: async function (profile, key) {
        const conn = connection(profile, key, false);
        const response = await open(conn, formatOf(conn.format).modelsPath);
        let data = null;
        try { data = await response.json(); } catch (e) { /* below */ }
        if (!data || !Array.isArray(data.data)) throw new Error('The provider sent no model list.');
        const names = {};
        data.data.forEach(function (item) {
          const name = item && typeof item.id === 'string' ? item.id : '';
          if (name) names[name.indexOf('models/') === 0 ? name.slice(7) : name] = true;
        });
        return Object.keys(names).sort();
      },
      test: async function (profile, key) {
        const conn = connection(profile, key, true);
        const format = formatOf(conn.format);
        const response = await open(conn, format.chatPath, format.testBody(conn.model));
        try { return String(format.testAnswer(await response.json())).trim(); }
        catch (e) { throw new Error('The provider\'s answer was not understood.'); }
      },
      chat: async function (formatName, messages, onText, signal, tools) {
        const s = saved();
        if (!s.profile.base_url || !s.profile.model) throw new Error('Set up the connection first (Connection).');
        const conn = connection(s.profile, '', true);
        const format = formatOf(conn.format);
        const body = format.streamBody(conn.model, format.request(messages, tools));
        const response = await open(conn, format.chatPath, body, signal);
        return readStream(response, format, onText);
      },
      evaluate: evaluator('')
    };
  }

  window.EngiPadAIClient = {
    formats: Object.keys(FORMATS),
    format: formatOf,
    label: function (name) { return formatOf(name).label; },
    checkBaseUrl: checkBaseUrl,
    create: function (transport, token) {
      if (transport === 'proxy' && token) return proxyClient(token);
      if (transport === 'direct' && typeof fetch === 'function' && window.ReadableStream) return directClient();
      return null;
    }
  };
})();
