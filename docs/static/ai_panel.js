// AI assistant panel (since 2.0): switch, button, panel, connection, chat.
// Connection (step 6): format OpenAI-compatible or Anthropic; on the
// desktop kept by app.py, in the web and server version in this browser
// (the key in this tab only unless "Remember the key"); a profile can be
// saved to and opened from a file, never with the key.
//
// Loaded only by pages that fill the AI blocks (templates/index.html,
// templates/web.html via templates/ai_assistant.html); the exam page never
// loads it. Talking to the provider: static/ai_client.js.
//
// State on <html> (set first by the small script next to the button, so
// nothing flashes up while loading; CSS shows the parts by it):
//   data-ai           "off" (default) | "on" (Settings -> AI assistant)
//                     | "none" (address with ?ai=0: not even the setting)
//   data-ai-panel     "open" when the panel is shown (default: closed;
//                     switching the assistant on does not open it)
// Remembered in the browser: engipad_ai_enabled ("1"/"0"),
// engipad_ai_panel ("open"/"closed"). The conversation lives in the tab's
// session storage (engipad_ai_chat): it survives "Calculate" (the server
// reloads the page), is gone with the tab, never goes into a file.
// The AI knows EngiPad from static/ai/reference.md (sent with every request).
// Step 3a: the AI reads and changes the workbook only through the tools of
// static/ai_tools.js (only when it asks; all changes of one answer are ONE
// undo step); below its answer the chat says what it did. Answers are
// shown as plain text, never as HTML.
(function () {
  'use strict';

  const ENABLED_KEY = 'engipad_ai_enabled';
  const PANEL_KEY = 'engipad_ai_panel';
  const CHAT_KEY = 'engipad_ai_chat';
  const MAX_KEPT_MESSAGES = 100;
  const MAX_KEPT_CHARS = 200000;
  const MAX_TOOL_CALLS = 10;       // per message: reading and changing together
  // The language reference for the AI (step 4): a text file that the user
  // may improve himself, sent as the system message with every request
  // (the providers have no memory between requests). Fetched once per page.
  const REFERENCE_URL = 'static/ai/reference.md';
  // Only if the reference cannot be loaded: the short form of step 3a.
  const FALLBACK_PROMPT = [
    'You are the AI assistant inside EngiPad, a calculation program for engineers.',
    'The user\'s calculation is a workbook of sheets; every line is an EngiPad statement and is shown as typeset maths.',
    'You can read the workbook (read_workbook) and change it (replace_lines, create_sheet).',
    'Only read or change it when the user\'s request needs it. Read it before changing anything.',
    'Change only what the user asks for and keep the user\'s other lines.',
    'After every change check the returned results for ERROR lines and fix them.',
    'EngiPad syntax in short:',
    '- assignment with a unit after an apostrophe: F = 2\'kN ; A = b*h ; sigma = F/A | MPa (| converts the result).',
    '- units such as m, mm, cm, kN, N, MPa, Pa, kg, s, h, degC, K, W, kW, J, bar, deg.',
    '- x := formula shows the formula only; x =: expression shows the result only.',
    '- text lines in quotes: "Heading" (bold) or \'normal text\'; comments start with #.',
    '- functions: sqrt, sin, cos, tan, ln, log, exp, abs, min, max, round, if(cond, a, b), solve, nsolve, integrate, diff, vec, mat.',
    '- names: F_max, sigma_zul, Greek letters as Unicode (\u03c3); e and I are ordinary names (Euler\'s number: exp(1)).',
    '- write a variable BEFORE a number with unit (m*3\'m/s^2, not 3\'m/s^2*m): after a unit a name is read as a unit.',
    '- indices of vectors start at 1 (v[1]); a value of another sheet: Sheet::name; one statement per line.',
    'Answer in the language of the user\'s last message, briefly, as plain text without Markdown.',
    'After changing the workbook say in one or two sentences what you did.'
  ].join('\n');

  const root = document.documentElement;
  const $ = function (id) { return document.getElementById(id); };
  const toggle = $('ai-enable-toggle');
  const button = $('ai-toggle-btn');
  const panel = $('ai-panel');

  function store(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) { /* not kept -- works for this page view */ }
  }

  function isEnabled() {
    return root.getAttribute('data-ai') === 'on';
  }

  function isOpen() {
    return isEnabled() && root.getAttribute('data-ai-panel') === 'open';
  }

  // The header changes its width without changing its size: let the
  // overflow menu of the input tools measure again (static/editor.js,
  // initToolbarOverflow listens to resize).
  function relayout() {
    window.dispatchEvent(new Event('resize'));
  }

  function showButtonState() {
    if (!button) return;
    const open = isOpen();
    button.setAttribute('aria-expanded', open ? 'true' : 'false');
    button.title = open ? 'Hide the AI assistant' : 'Show the AI assistant';
  }

  function setPanel(open, remember) {
    if (!isEnabled()) open = false;
    if (open) root.setAttribute('data-ai-panel', 'open');
    else root.removeAttribute('data-ai-panel');
    showButtonState();
    if (remember) store(PANEL_KEY, open ? 'open' : 'closed');
    if (open) chat.prepare();
    document.dispatchEvent(new CustomEvent('engipad:ai-panel', { detail: { open: open } }));
    relayout();
  }

  function setEnabled(on) {
    root.setAttribute('data-ai', on ? 'on' : 'off');
    store(ENABLED_KEY, on ? '1' : '0');
    if (!on) chat.stop();
    // switched on: only the button appears, the panel stays closed
    setPanel(false, true);
    document.dispatchEvent(new CustomEvent('engipad:ai-enabled', { detail: { on: on } }));
  }

  // ------------------------------------------------------------ chat panel

  const chat = (function () {
    const client = panel && window.EngiPadAIClient
      ? window.EngiPadAIClient.create(panel.getAttribute('data-transport'), panel.getAttribute('data-token'))
      : null;
    const els = panel ? {
      log: $('ai-chat'), hint: $('ai-hint'), input: $('ai-input'), send: $('ai-send-btn'),
      clear: $('ai-clear-btn'), unavailable: $('ai-unavailable'),
      connBtn: $('ai-connection-btn'), form: $('ai-connection'), format: $('ai-format'),
      url: $('ai-base-url'), key: $('ai-key'), keyState: $('ai-key-state'), keyText: $('ai-key-text'),
      removeKey: $('ai-remove-key-btn'), model: $('ai-model'), modelList: $('ai-model-list'),
      modelsBtn: $('ai-models-btn'), testBtn: $('ai-test-btn'), status: $('ai-connection-status'),
      path: $('ai-path'), remember: $('ai-remember'), rememberRow: $('ai-remember-row'),
      rememberNote: $('ai-remember-note'), profileOpen: $('ai-profile-open-btn'),
      profileSave: $('ai-profile-save-btn'), profileFile: $('ai-profile-file')
    } : null;
    let config = null;        // {profile, has_key, key_hint, path[, remember]} (desktop or this browser)
    let prepared = false;
    let controller = null;    // the running answer
    let history = loadHistory();
    let epoch = 0;            // "Clear" during an answer: drop what still comes

    function loadHistory() {
      try {
        const data = JSON.parse(window.sessionStorage.getItem(CHAT_KEY) || '[]');
        return Array.isArray(data) ? data.filter(function (m) {
          return m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' &&
            (m.report === undefined || Array.isArray(m.report));
        }) : [];
      } catch (e) { return []; }
    }

    // What the provider gets of an earlier answer: its text and, in words,
    // what it did in the workbook (the tool rounds themselves are not kept).
    function forProvider(m) {
      if (m.role !== 'assistant' || !m.report || !m.report.length) return { role: m.role, content: m.content };
      const done = m.report.map(function (r) { return r.text; }).join(' ');
      return { role: 'assistant', content: (m.content ? m.content + '\n\n' : '') + '[Done in the workbook: ' + done + ']' };
    }

    let reference = null;     // Promise of the system message
    function systemPrompt() {
      if (!reference) {
        reference = fetch(REFERENCE_URL, { cache: 'no-cache' })
          .then(function (r) { return r.ok ? r.text() : Promise.reject(new Error(String(r.status))); })
          .then(function (text) { return text.trim() ? text : FALLBACK_PROMPT; })
          .catch(function () { return FALLBACK_PROMPT; });
      }
      return reference;
    }

    let tools = null;
    function availableTools() {
      if (!tools && client && client.evaluate && window.EngiPadAITools && window.EngiPadEditor &&
          window.EngiPadEditor.aiSheets) {
        tools = window.EngiPadAITools.create(client, window.EngiPadEditor);
      }
      return tools;
    }

    function saveHistory() {
      while (history.length > MAX_KEPT_MESSAGES) history.shift();
      let chars = history.reduce(function (n, m) { return n + m.content.length; }, 0);
      while (history.length > 1 && chars > MAX_KEPT_CHARS) chars -= history.shift().content.length;
      try {
        if (history.length) window.sessionStorage.setItem(CHAT_KEY, JSON.stringify(history));
        else window.sessionStorage.removeItem(CHAT_KEY);
      } catch (e) { /* full or blocked: the conversation stays on the page */ }
    }

    function configured() {
      return !!(config && config.profile.base_url && config.profile.model);
    }

    function busy() {
      return controller !== null;
    }

    function addMessage(kind, text) {
      const el = document.createElement('div');
      el.className = 'ai-msg ai-msg-' + kind;
      el.textContent = text;           // never HTML
      els.log.appendChild(el);
      els.log.scrollTop = els.log.scrollHeight;
      return el;
    }

    function showHint() {
      if (!els) return;
      els.hint.hidden = history.length > 0 || !client;
      if (!client) return;
      els.hint.textContent = configured()
        ? 'Connected to ' + config.profile.model + '. Ask a question.'
        : 'Not connected yet. Set up the connection first.';
    }

    // Below an answer: what the AI did in the workbook; a click shows the line.
    function addReport(items) {
      const box = document.createElement('div');
      box.className = 'ai-msg ai-msg-report';
      items.forEach(function (item) {
        const el = document.createElement(item.sheet ? 'button' : 'span');
        el.className = 'ai-report-item';
        el.textContent = item.text;
        if (item.sheet) {
          el.type = 'button';
          el.title = 'Show this line';
          el.addEventListener('click', function () { window.EngiPadEditor.revealLine(item.sheet, item.line || 1); });
        }
        box.appendChild(el);
      });
      els.log.appendChild(box);
      els.log.scrollTop = els.log.scrollHeight;
      return box;
    }

    function render() {
      Array.prototype.slice.call(els.log.querySelectorAll('.ai-msg')).forEach(function (el) { el.remove(); });
      history.forEach(function (m) {
        if (m.content || !m.report || !m.report.length) addMessage(m.role, m.content);
        if (m.report && m.report.length) addReport(m.report);
      });
      showHint();
    }

    function showInputState() {
      if (!els) return;
      const ready = !!client && configured();
      els.input.disabled = !ready;
      els.send.disabled = !ready;
      els.send.textContent = busy() ? 'Stop' : 'Send';
      els.send.classList.toggle('is-stop', busy());
    }

    // --- connection form ---

    function readProfile() {
      return { format: els.format.value, base_url: els.url.value.trim(), model: els.model.value.trim() };
    }

    const PLACEHOLDERS = { openai: 'https://.../v1/', anthropic: 'https://api.anthropic.com/v1/' };
    function showPlaceholder() {
      els.url.placeholder = PLACEHOLDERS[els.format.value] || PLACEHOLDERS.openai;
    }

    function fillForm() {
      const p = config.profile;
      els.format.value = p.format || 'openai';
      showPlaceholder();
      if (client.transport === 'direct') {
        els.rememberRow.hidden = false;
        els.rememberNote.hidden = false;
        els.remember.checked = !!config.remember;
      }
      els.url.value = p.base_url || '';
      els.model.value = p.model || '';
      els.key.value = '';
      els.keyState.hidden = !config.has_key;
      els.keyText.textContent = config.has_key
        ? 'Key saved' + (config.key_hint ? ', ends in ' + config.key_hint : '') + '.'
        : '';
      els.path.textContent = config.path ? 'Stored in ' + config.path : '';
    }

    function setStatus(text, isError) {
      els.status.textContent = text;
      els.status.classList.toggle('is-error', !!isError);
    }

    function showForm(show) {
      els.form.hidden = !show;
      els.connBtn.setAttribute('aria-expanded', show ? 'true' : 'false');
      if (show) setStatus('', false);
    }

    async function guarded(btn, work) {
      btn.disabled = true;
      try { await work(); } catch (e) { setStatus(e.message || String(e), true); } finally { btn.disabled = false; }
    }

    // A profile file: {"engipad_ai_profile": 1, "format", "base_url", "model"}.
    function readProfileFile(text) {
      let data = null;
      try { data = JSON.parse(text); } catch (e) { /* below */ }
      if (!data || typeof data !== 'object' || data.engipad_ai_profile !== 1) {
        throw new Error('This is not an EngiPad AI profile.');
      }
      const format = typeof data.format === 'string' ? data.format : 'openai';
      if (window.EngiPadAIClient.formats.indexOf(format) < 0) throw new Error('Unknown format in the profile.');
      return {
        format: format,
        base_url: window.EngiPadAIClient.checkBaseUrl(typeof data.base_url === 'string' ? data.base_url : ''),
        model: typeof data.model === 'string' ? data.model.trim().slice(0, 200) : ''
      };
    }

    // First time the panel opens: read the saved connection.
    async function prepare() {
      if (!els || prepared) return;
      prepared = true;
      render();
      if (client) systemPrompt();
      if (!client) {
        els.unavailable.hidden = false;
        els.connBtn.hidden = true;
        showInputState();
        return;
      }
      try {
        config = await client.getConfig();
        fillForm();
      } catch (e) {
        config = null;
        showForm(true);
        setStatus(e.message || String(e), true);
      }
      if (config && !configured()) showForm(true);
      showHint();
      showInputState();
    }

    // --- sending ---

    async function send() {
      const text = els.input.value.trim();
      if (!text || busy() || !client || !configured()) return;
      els.input.value = '';
      history.push({ role: 'user', content: text });
      saveHistory();
      addMessage('user', text);
      showHint();
      const answer = addMessage('assistant', '');
      answer.classList.add('is-streaming');
      controller = new AbortController();
      const signal = controller.signal;
      const myEpoch = epoch;
      showInputState();

      const format = window.EngiPadAIClient.format(config.profile.format);
      const toolbox = availableTools();
      const tag = 'ai-' + Date.now().toString(36);          // all changes of this answer: one undo step
      const turn = [{ role: 'system', content: await systemPrompt() }].concat(history.map(forProvider));
      const report = [];
      let reportBox = null;
      let shown = '';
      let used = 0;
      let noted = false;
      function aborted() {
        if (signal.aborted) throw new DOMException('Stopped', 'AbortError');
      }
      try {
        for (;;) {
          const before = shown ? shown + '\n\n' : '';
          const reply = await client.chat(config.profile.format, turn, function (piece, whole) {
            answer.textContent = before + whole;
            els.log.scrollTop = els.log.scrollHeight;
          }, signal, toolbox ? toolbox.definitions : null);
          if (reply.text) shown = before + reply.text;
          answer.textContent = shown;
          if (!reply.toolCalls.length || !toolbox) break;
          if (used + reply.toolCalls.length > MAX_TOOL_CALLS) {
            addMessage('note', 'Stopped: more than ' + MAX_TOOL_CALLS + ' tool calls for one message.');
            noted = true;
            break;
          }
          turn.push(format.assistantTurn(reply.text, reply.toolCalls));
          for (let i = 0; i < reply.toolCalls.length; i++) {
            aborted();
            const call = reply.toolCalls[i];
            const out = await toolbox.run(call.name, call.arguments, tag);
            used++;
            turn.push(format.toolAnswer(call, out.content));
            if (out.report && myEpoch === epoch) {
              report.push(out.report);
              if (reportBox) reportBox.remove();
              reportBox = addReport(report);
              els.log.insertBefore(answer, reportBox);   // the text stays above what was done
            }
          }
          aborted();
        }
      } catch (e) {
        if (myEpoch !== epoch) {
          // cleared meanwhile: nothing to show
        } else if (e && e.name === 'AbortError') {
          addMessage('note', 'Stopped.');
        } else {
          addMessage('error', e && e.message ? e.message : String(e));
        }
        noted = true;
      } finally {
        answer.classList.remove('is-streaming');
        if (!shown) {
          if (report.length || answer.textContent === '') answer.remove();
        }
        if ((shown || report.length) && myEpoch === epoch) {
          const kept = { role: 'assistant', content: shown };
          if (report.length) kept.report = report;
          history.push(kept);
          saveHistory();
        } else if (!noted && myEpoch === epoch) {
          addMessage('note', '(no answer)');
        }
        controller = null;
        showInputState();
        if (isOpen()) els.input.focus();
      }
    }

    function stop() {
      if (controller) controller.abort();
    }

    function clear() {
      epoch++;
      stop();
      history = [];
      saveHistory();
      render();
    }

    function wire() {
      if (!els) return;
      els.send.addEventListener('click', function () { if (busy()) stop(); else send(); });
      els.clear.addEventListener('click', clear);
      // Keys typed here belong to the chat, not to the editor/document.
      els.input.addEventListener('keydown', function (e) {
        e.stopPropagation();
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          send();
        }
      });
      els.form.addEventListener('keydown', function (e) { e.stopPropagation(); });
      els.connBtn.addEventListener('click', function () { showForm(els.form.hidden); });
      els.modelsBtn.addEventListener('click', function () {
        guarded(els.modelsBtn, async function () {
          setStatus('Loading the models ...', false);
          const models = await client.listModels(readProfile(), els.key.value);
          els.modelList.textContent = '';
          models.forEach(function (name) {
            const option = document.createElement('option');
            option.value = name;
            els.modelList.appendChild(option);
          });
          setStatus(models.length === 1 ? '1 model found.' : models.length + ' models found.', false);
        });
      });
      els.testBtn.addEventListener('click', function () {
        guarded(els.testBtn, async function () {
          setStatus('Testing ...', false);
          const answer = await client.test(readProfile(), els.key.value);
          setStatus('The connection works. Answer: ' + (answer || '(empty)'), false);
        });
      });
      els.form.addEventListener('submit', function (e) {
        e.preventDefault();
        guarded($('ai-save-btn'), async function () {
          config = await client.saveConfig(readProfile(), els.key.value, false, els.remember.checked);
          fillForm();
          setStatus('Saved.', false);
          showHint();
          showInputState();
          if (configured()) {
            showForm(false);
            els.input.focus();
          }
        });
      });
      els.format.addEventListener('change', showPlaceholder);
      // A profile as a file (step 6c): format, address, model -- never the key.
      els.profileSave.addEventListener('click', function () {
        try {
          const p = readProfile();
          const data = { engipad_ai_profile: 1, format: p.format,
                         base_url: window.EngiPadAIClient.checkBaseUrl(p.base_url), model: p.model };
          const blob = new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' });
          const link = document.createElement('a');
          link.href = URL.createObjectURL(blob);
          link.download = 'engipad-ai-profile.json';
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
          setStatus('Profile saved as a file (without the key).', false);
        } catch (e) { setStatus(e.message || String(e), true); }
      });
      els.profileOpen.addEventListener('click', function () {
        els.profileFile.value = '';
        els.profileFile.click();
      });
      els.profileFile.addEventListener('change', function () {
        const file = els.profileFile.files && els.profileFile.files[0];
        if (!file) return;
        file.text().then(function (text) {
          const p = readProfileFile(text);
          els.format.value = p.format;
          showPlaceholder();
          els.url.value = p.base_url;
          els.model.value = p.model;
          els.key.value = '';
          const moved = !config || config.profile.base_url !== p.base_url;
          // nothing is saved yet: the user sees the address first
          setStatus('Profile opened, not saved yet. Address: ' + p.base_url + ' -- check it' +
                    (moved ? ', enter the key for it' : '') + ' and press Save.', false);
          els.url.focus();
        }).catch(function (e) { setStatus(e.message || String(e), true); });
      });
      els.removeKey.addEventListener('click', function () {
        guarded(els.removeKey, async function () {
          config = await client.saveConfig(config.profile, '', true, els.remember.checked);
          fillForm();
          setStatus('The key was removed.', false);
        });
      });
    }

    wire();
    return { prepare: prepare, stop: stop, send: send, clear: clear };
  })();

  // ?ai=0 (e.g. a Moodle question): no setting, no button, no panel.
  if (root.getAttribute('data-ai') === 'none') return;
  if (!root.hasAttribute('data-ai')) root.setAttribute('data-ai', 'off');

  if (toggle) {
    toggle.checked = isEnabled();
    toggle.addEventListener('change', function () { setEnabled(toggle.checked); });
  }
  if (button) {
    button.addEventListener('click', function () { setPanel(!isOpen(), true); });
  }
  const closeButton = $('ai-close-btn');
  if (closeButton) {
    closeButton.addEventListener('click', function () {
      setPanel(false, true);
      if (button) button.focus();
    });
  }
  showButtonState();
  if (isOpen()) chat.prepare();

  window.EngiPadAI = { isEnabled: isEnabled, isOpen: isOpen, setPanel: setPanel };
})();
