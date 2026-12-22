const codeTextarea = document.getElementById('code-textarea');
const fileInput = document.getElementById('file-input');

// Options a shell may set BEFORE this file is loaded
// (window.ENGIPAD_EDITOR_OPTIONS = {...}); without them everything works
// as it always did.
//   fixedSheets: true   sheets cannot be added, renamed or deleted
//   localBackup: false  no automatic backup in the browser and no restore
//                       from it, no ?example= (the shell keeps the state)
//   documentOnly: true  no text editor: one always writes in the document
//                       (static/docview.js), nothing can bring the editor in
//   startText: '...'    what an empty document shows
const EDITOR_OPTIONS = Object.assign(
  { fixedSheets: false, localBackup: true, documentOnly: false, startText: 'Click here to start writing.' },
  window.ENGIPAD_EDITOR_OPTIONS || {}
);

// --- Icons: fetch SVG files and embed them INLINE (not as <img>), so
// that stroke="currentColor" follows the button's text color (hover,
// "active" state, a future dark mode -- all via CSS, without having to
// maintain a second icon file per state).
function loadIcons() {
  document.querySelectorAll('[data-icon]').forEach(function (el) {
    const name = el.getAttribute('data-icon');
    fetch('static/icons/' + name + '.svg') // relative: also works in the web version
      .then(function (res) { return res.ok ? res.text() : Promise.reject(res.status); })
      .then(function (svg) { el.innerHTML = svg; })
      .catch(function () { /* icon missing -- button stays empty, not a hard error */ });
  });
}

// --- Dropdowns ---
function closeAllDropdowns(except) {
  document.querySelectorAll('[data-dropdown]').forEach(function (dd) {
    // a menu inside the overflow menu keeps the overflow menu open
    if (dd !== except && !(except && dd.contains(except))) dd.removeAttribute('data-open');
  });
}

function positionDropdown(dd) {
  const panel = dd.querySelector('[data-panel]');
  if (!panel) return;

  // On narrow windows, CSS (media query) takes over full bottom-sheet
  // positioning -- don't interfere with that here.
  if (window.matchMedia('(max-width: 760px)').matches) return;
  // Inside the overflow menu the CSS opens it to the left.
  if (dd.parentElement && dd.parentElement.closest('.toolbar-more-panel')) return;

  panel.style.left = '';
  panel.style.right = '';

  requestAnimationFrame(function () {
    const rect = panel.getBoundingClientRect();
    const col = dd.closest('.col');
    const boundary = col ? col.getBoundingClientRect().right : window.innerWidth;
    if (rect.right > boundary - 8) {
      panel.style.left = 'auto';
      panel.style.right = '0';
    }
  });
}

function initDropdowns() {
  document.querySelectorAll('[data-dropdown]').forEach(function (dd) {
    const trigger = dd.querySelector('[data-trigger]');
    if (!trigger) return;

    trigger.addEventListener('click', function (e) {
      e.stopPropagation();
      const isOpen = dd.hasAttribute('data-open');
      closeAllDropdowns(dd);
      if (isOpen) {
        dd.removeAttribute('data-open');
      } else {
        dd.setAttribute('data-open', '');
        positionDropdown(dd);
      }
    });

    // Clicks INSIDE the panel (labels, input fields, text, ...) must not
    // bubble up to the global document click listener below -- otherwise
    // the panel would close itself the instant you click into it (e.g.
    // when focusing the rounding-precision text field). Buttons that
    // should deliberately close the panel (e.g. inserting a symbol)
    // still call closeAllDropdowns() explicitly themselves, which is
    // unaffected by this.
    const panel = dd.querySelector('[data-panel]');
    if (panel) {
      panel.addEventListener('click', function (e) {
        e.stopPropagation();
      });
    }
  });

  document.addEventListener('click', function () {
    closeAllDropdowns(null);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeAllDropdowns(null);
  });
}

// --- Toolbar overflow ("More" menu) ---
//
// The input toolbar (header, left; the tools on the right of the header
// keep their room) can get narrower than its buttons (a narrow Moodle
// column, a small window). Then the buttons marked data-collapsible move,
// starting from the right, into the panel of the "More" button
// ([data-toolbar-more], menu icon), one below the other, in their order.
// New, Open, Save, Undo, Redo and Calculate are not collapsible and stay.
// The moved elements are the original buttons/menus, so all their
// handlers keep working; when there is room again they move back.
function initToolbarOverflow() {
  const more = document.querySelector('[data-toolbar-more]');
  if (!more) return;
  const toolbar = more.parentElement;
  const header = toolbar.closest('.app-header');
  const panel = more.querySelector('[data-panel]');
  const items = Array.prototype.slice.call(toolbar.querySelectorAll(':scope > [data-collapsible]'));
  if (!header || !panel || !items.length) return;
  // a marker at each item's place in the toolbar, to put it back there
  const homes = items.map(function (item) {
    const mark = document.createComment('toolbar slot');
    item.parentNode.insertBefore(mark, item);
    return mark;
  });
  let collapsed = -1;

  function available() {
    const cs = window.getComputedStyle(header);
    const gap = parseFloat(cs.columnGap) || 0;
    let width = header.clientWidth - (parseFloat(cs.paddingLeft) || 0) - (parseFloat(cs.paddingRight) || 0);
    // only what shares the row with the toolbar takes its room (on phones
    // the tools on the right have a row of their own, static/main.css)
    const top = toolbar.getBoundingClientRect().top;
    Array.prototype.forEach.call(header.children, function (child) {
      const r = child.getBoundingClientRect();
      if (child !== toolbar && Math.abs(r.top - top) < r.height / 2) width -= r.width + gap;
    });
    return width;
  }

  function isShown(el) {
    return el.nodeType === 1 && !el.hidden && window.getComputedStyle(el).display !== 'none';
  }

  // No divider at the end of the visible buttons or next to another one.
  function tidyDividers() {
    const children = Array.prototype.slice.call(toolbar.children);
    children.forEach(function (el) {
      if (el.classList.contains('tool-divider')) el.style.display = '';
    });
    children.forEach(function (el, i) {
      if (!el.classList.contains('tool-divider')) return;
      let next = null;
      for (let j = i + 1; j < children.length; j++) {
        if (isShown(children[j]) && children[j] !== more) { next = children[j]; break; }
      }
      if (!next || next.classList.contains('tool-divider')) el.style.display = 'none';
    });
  }

  function layout() {
    items.forEach(function (item, i) { homes[i].parentNode.insertBefore(item, homes[i].nextSibling); });
    more.hidden = true;
    tidyDividers();
    let count = 0;
    const room = available();
    if (toolbar.scrollWidth > room + 0.5) {
      more.hidden = false;
      for (let i = items.length - 1; i >= 0 && toolbar.scrollWidth > room + 0.5; i--) {
        panel.insertBefore(items[i], panel.firstChild);
        count++;
        tidyDividers();
      }
    }
    if (count !== collapsed) {
      if (collapsed >= 0) closeAllDropdowns(null); // a menu that moved would be misplaced
      collapsed = count;
    }
  }

  // A button in the menu that does not open a menu itself closes it.
  panel.addEventListener('click', function (e) {
    const btn = e.target.closest('.tool-btn');
    if (btn && !btn.hasAttribute('data-trigger')) closeAllDropdowns(null);
  });

  let pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () { pending = false; layout(); });
  }
  if (window.ResizeObserver) new ResizeObserver(schedule).observe(header);
  window.addEventListener('resize', schedule);
  layout();
}

// --- New calculation ---
//
// Replaces the whole file (all sheets) by one empty sheet. It is an undo
// step (Undo brings the calculation back); pictures stay loaded until the
// next save, like when their lines are deleted.
function newCalculation() {
  flushHistory();
  syncActiveSheet();
  const hasContent = sheets.length > 1 || sheets.some(function (sh) { return sh.code.trim() !== ''; });
  if (hasContent && !window.confirm('Start a new calculation? The current one is discarded ' +
                                    '(Undo brings it back).')) return;
  sheets = [{ name: null, code: '' }];
  showSheet(0);
  commitHistory();
  document.dispatchEvent(new CustomEvent('engipad:workbook-replaced'));
  const out = document.querySelector('.output-container');
  if (out) out.innerHTML = '';
  const print = document.getElementById('print-sheets');
  if (print) print.innerHTML = '';
  scheduleAutosave();
  codeTextarea.focus();
}

// Loads the example of ?example=name into an empty editor; the user's own
// work of this task (from the backup) comes first. The web version then
// calculates it (event "engipad:example-loaded", static/web/web_shell.js).
function editorIsEmpty() {
  syncActiveSheet();
  return sheets.length === 1 && sheets[0].code.trim() === '';
}

function showOutputNote(text) {
  const out = document.querySelector('.output-container');
  if (!out) return;
  const note = document.createElement('p');
  note.className = 'output-note';
  note.textContent = text;
  out.innerHTML = '';
  out.appendChild(note);
}

function loadExample() {
  if (!EDITOR_OPTIONS.localBackup) return;
  if (!EXAMPLE_NAME || !editorIsEmpty()) return;
  fetch('static/examples/' + EXAMPLE_NAME + '.txt', { cache: 'no-cache' })
    .then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.text();
    })
    .then(function (text) {
      if (!editorIsEmpty()) return;          // the user has started typing meanwhile
      imageStore.clear();
      loadWorkbookText(text);
      resetHistory();                        // like a file opened with Open
      if (scheduleAutosave) scheduleAutosave();
      document.dispatchEvent(new CustomEvent('engipad:example-loaded'));
    })
    .catch(function () {
      showOutputNote("Example '" + EXAMPLE_NAME + "' not found.");
    });
}

function initNewCalculation() {
  const btn = document.getElementById('new-calc-btn');
  if (btn) btn.addEventListener('click', newCalculation);
}

// --- Open file ---
if (fileInput) fileInput.addEventListener('change', function () {
  const file = fileInput.files[0];
  if (!file) return;

  const reader = new FileReader();
  reader.onload = function (e) {
    imageStore.clear(); // a newly opened file brings its own images (if any)
    loadWorkbookText(e.target.result);
    resetHistory(); // an opened file is a new starting point for undo
    document.dispatchEvent(new CustomEvent('engipad:workbook-replaced'));
  };
  reader.readAsText(file, 'utf-8');
});

// --- Save file ---
function saveFile() {
  const text = getFileText() || '';
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });

  let filename = prompt('enter filename:', 'EngiPad.txt');
  if (!filename) {
    return;
  }

  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;

  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);

  URL.revokeObjectURL(link.href);
}

// --- Text editor panel (button at the far left of the header) ---
//
// The button folds the text editor away; the result then takes the whole
// width (narrow windows: the whole height). The choice is remembered in
// the browser; without a remembered choice the editor is folded away
// (since 1.5.0 one writes in the document, static/docview.js). A page
// without the button always shows the editor, whatever was remembered on
// the same address -- or never (option documentOnly). Inserting a snippet or a picture with
// the editor folded away opens it first. Everything else (calculate,
// undo, sheets, save) works on the text as always.
const EDITOR_PANEL_KEY = 'engipad_editor_panel';
const panelButton = document.getElementById('panel-toggle-btn');

function editorPanelIsOpen() {
  return document.documentElement.getAttribute('data-editor') !== 'closed';
}

function setEditorPanel(open, remember) {
  if (EDITOR_OPTIONS.documentOnly) open = false;
  else if (!panelButton) open = true;
  if (open) document.documentElement.removeAttribute('data-editor');
  else document.documentElement.setAttribute('data-editor', 'closed');
  if (panelButton) {
    panelButton.setAttribute('aria-expanded', open ? 'true' : 'false');
    panelButton.title = open ? 'Hide the text editor' : 'Show the text editor';
  }
  if (open) updateLineNumbers();
  else if (document.activeElement === codeTextarea) codeTextarea.blur();
  // the document view (static/docview.js) takes over or hands back
  document.dispatchEvent(new CustomEvent('engipad:editor-panel', { detail: { open: open } }));
  if (remember) {
    try { window.localStorage.setItem(EDITOR_PANEL_KEY, open ? 'open' : 'closed'); } catch (e) { /* ignore */ }
  }
}

function initEditorPanel() {
  let open = true;
  if (panelButton) {
    try { open = window.localStorage.getItem(EDITOR_PANEL_KEY) === 'open'; } catch (e) { open = false; }
    panelButton.addEventListener('click', function () {
      const nowOpen = !editorPanelIsOpen();
      setEditorPanel(nowOpen, true);
      if (nowOpen) codeTextarea.focus();
    });
  }
  setEditorPanel(open, false);
}

// --- Insert snippet (symbols, functions, ...) ---
function insertSymbol(sym) {
  insertSnippet(sym, 0);
}

// The text is inserted the way typing would insert it (execCommand), NOT
// by assigning codeTextarea.value: an assignment throws away the
// browser's undo history of the textarea, so Ctrl+Z (and the undo of
// the on-screen keyboard) would stop working after every inserted
// snippet. The insertion also fires the normal "input" event (sheet
// text and autosave stay in step). Fallback for a browser without
// execCommand: setRangeText + our own "input" event (no undo there).
function insertSnippet(snippet, cursorOffsetFromEnd) {
  // text editor folded away: into the line open in the document view
  if (!editorPanelIsOpen() && window.EngiPadDocView) {
    window.EngiPadDocView.insert(snippet, cursorOffsetFromEnd || 0);
    closeAllDropdowns(null);
    return;
  }
  if (!editorPanelIsOpen()) setEditorPanel(true, true);
  codeTextarea.focus();
  flushHistory(); // what was typed so far is its own undo step

  const start = codeTextarea.selectionStart;
  const end = codeTextarea.selectionEnd;

  let inserted = false;
  try {
    inserted = document.execCommand('insertText', false, snippet);
  } catch (e) {
    inserted = false;
  }
  if (!inserted) {
    codeTextarea.setRangeText(snippet, start, end, 'end');
    codeTextarea.dispatchEvent(new Event('input', { bubbles: true }));
  }

  const cursorPos = start + snippet.length - (cursorOffsetFromEnd || 0);
  codeTextarea.selectionStart = codeTextarea.selectionEnd = cursorPos;
  commitHistory(); // ... and so is the snippet
  closeAllDropdowns(null);
}

// --- Autosave / Recovery (localStorage) ---
//
// Problem: wird EngiPad in einem iframe eingebettet (z.B. in Moodle) und
// die umgebende Seite laedt neu (z.B. nach "Absenden und beenden"), laedt
// der Browser auch den iframe komplett neu -- der Server liefert dann
// wieder die leere/Beispiel-Startseite aus, der bisherige Lösungsweg ist
// weg. Das hier merkt sich den zuletzt eingegebenen Text im Browser
// selbst (nicht auf dem Server) und stellt ihn beim naechsten Laden
// automatisch wieder her -- solange es derselbe Browser/dasselbe Geraet
// bleibt.
//
// Bewusst NICHT serverseitig geloest: das braeuchte eine verlaessliche
// Nutzer-Identitaet (z.B. per LTI), die es aktuell nicht gibt. Diese
// rein lokale Loesung deckt den haeufigsten Fall (Reload derselben
// Moodle-Sitzung im selben Browser) bereits gut ab.

const AUTOSAVE_KEY = 'engipad_autosave_code';
const AUTOSAVE_DEBOUNCE_MS = 1000;

// --- One backup per task ---
//
// Embedded in a Moodle question, every question keeps its own backup: the
// first view of a question starts with an empty sheet, "Check" (which
// reloads the page) or a reload of the same question brings the student's
// own calculation back, another question or a new attempt starts empty
// again. The task is
//   1. the URL parameter ?task=name (set in the iframe address; works from
//      any web server), or
//   2. the Moodle question EngiPad is embedded in: Moodle wraps each question
//      of an attempt in <div id="question-<attempt usage>-<slot>">; EngiPad
//      is served by the same Moodle (pluginfile.php), so the page may read
//      the id of the element around its iframe (nothing is changed there),
//   3. otherwise none: one backup as always (server, desktop, direct call).
// Only the last TASK_LIMIT tasks are kept (browser storage is limited).
const TASK_INDEX_KEY = 'engipad_autosave_tasks';
const TASK_LIMIT = 20;

// --- Examples: ?example=name ---
//
// Opens static/examples/<name>.txt (a normal EngiPad file, as saved with
// Save) when the page starts with an empty sheet, i.e. when there is no
// own work of this task yet (see loadExample). Only names of letters,
// digits, "_" and "-", only from that folder. New examples need no build:
// put the .txt file into static/examples/ of the published folder.
const EXAMPLE_NAME = (function () {
  const name = new URLSearchParams(window.location.search).get('example');
  return name && /^[A-Za-z0-9_-]{1,64}$/.test(name) ? name : null;
})();

function detectTask() {
  const param = new URLSearchParams(window.location.search).get('task');
  if (param) return 'task:' + param.slice(0, 100);
  try {
    if (window.self !== window.top && window.frameElement) {
      const question = window.frameElement.closest('[id^="question-"]');
      if (question) return 'moodle:' + question.id.slice(0, 100);
    }
  } catch (e) {
    // embedded by a page of another server: no access, no task
  }
  // An example opened directly keeps its own backup, too.
  if (EXAMPLE_NAME) return 'example:' + EXAMPLE_NAME;
  return null;
}

const AUTOSAVE_TASK = detectTask();
const AUTOSAVE_TASK_KEY = AUTOSAVE_TASK ? AUTOSAVE_KEY + '::' + AUTOSAVE_TASK : AUTOSAVE_KEY;

// Notes the task as just used and removes the backups of the oldest tasks.
function touchTask() {
  if (!AUTOSAVE_TASK) return;
  let index = {};
  try { index = JSON.parse(window.localStorage.getItem(TASK_INDEX_KEY) || '{}') || {}; } catch (e) { index = {}; }
  index[AUTOSAVE_TASK_KEY] = Date.now();
  const keys = Object.keys(index).sort(function (a, b) { return index[b] - index[a]; });
  keys.slice(TASK_LIMIT).forEach(function (key) {
    try { window.localStorage.removeItem(key); } catch (e) { /* ignore */ }
    delete index[key];
  });
  try { window.localStorage.setItem(TASK_INDEX_KEY, JSON.stringify(index)); } catch (e) { /* full */ }
}

// A new page (empty editor) gets the backup of its task back (see above;
// none yet: it stays empty). A page the server has just computed
// (Calculate in the server version reloads the page) already holds the
// code and must not be overwritten, but its pictures are not in the page:
// they are taken from the backup.
function restoreAutosave() {
  if (!EDITOR_OPTIONS.localBackup) return;
  let saved;
  try {
    saved = window.localStorage.getItem(AUTOSAVE_TASK_KEY);
  } catch (e) {
    return; // localStorage nicht verfuegbar (z.B. Privacy-Mode) -- kein Problem
  }
  if (!saved) return;
  if (codeTextarea.value.trim() === '') {
    codeTextarea.value = saved; // loadWorkbookText() takes its images from it
    touchTask();
  } else {
    mergeImagesFromText(saved);
  }
}

let autosaveWarned = false;
let scheduleAutosave = function () {}; // replaced by initAutosave()

function saveAutosave(notify) {
  if (!EDITOR_OPTIONS.localBackup) return;
  try {
    window.localStorage.setItem(AUTOSAVE_TASK_KEY, getFileText());
    touchTask();
  } catch (e) {
    // localStorage nicht verfuegbar oder voll -- Autosave faellt in dem Fall
    // einfach aus, der Rest der App funktioniert unveraendert weiter.
    // Mit Bildern ist "voll" realistisch: dann einmal deutlich sagen.
    if (notify === true && imageStore.size > 0 && !autosaveWarned) {
      autosaveWarned = true;
      window.alert('The browser storage for the automatic backup is full (images need a lot of space). ' +
        'Please save your work to a file.');
    }
  }
}

function initAutosave() {
  if (!EDITOR_OPTIONS.localBackup) return; // scheduleAutosave stays a no-op
  restoreAutosave();

  let debounceTimer = null;
  scheduleAutosave = function () {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(function () { saveAutosave(true); }, AUTOSAVE_DEBOUNCE_MS);
  };
  codeTextarea.addEventListener('input', function () { scheduleAutosave(); });

  // Zusaetzliches Sicherheitsnetz: falls der Reload ohne "input"-Event
  // dazwischen kommt (z.B. Klick direkt auf Moodles "Absenden und
  // beenden", ohne dass die Debounce-Zeit noch ablaufen konnte).
  window.addEventListener('beforeunload', function () { saveAutosave(false); });
}

// --- Live update (optional) + Ctrl+Enter ---
//
// Default (checkbox off): results are only computed by the Calculate
// button (normal form POST, full page reload) or Ctrl+Enter.
// Checkbox on: after every Enter in the editor the same POST is sent in
// the BACKGROUND (fetch), and only the result area is swapped. The
// editor (cursor, focus) is never touched and the page does not reload.
// No server change is needed: the response is the full page, of which
// only .output-container is used.
//
// A still running request is aborted when a newer one starts, so only
// the latest state is ever shown; on errors/timeouts the last good
// result simply stays.

const LIVE_KEY = 'engipad_live_update';
let liveController = null;

// The user's own choice (stored) wins; without one the server-provided
// default applies (on locally, off on a server, see app.py).
function readLivePreference(serverDefault) {
  try {
    const stored = window.localStorage.getItem(LIVE_KEY);
    if (stored === '1') return true;
    if (stored === '0') return false;
  } catch (e) {
    // storage blocked (e.g. embedded) -- fall through to the default
  }
  return serverDefault;
}

function writeLivePreference(on) {
  try {
    window.localStorage.setItem(LIVE_KEY, on ? '1' : '0');
  } catch (e) {
    // not persisted -- the toggle still works for this page view
  }
}

// A line deleted or joined without Enter (Del, Backspace), several lines
// cut, pasted or dropped: the number of lines changes -> calculate after
// a short pause (a held Backspace over several lines is one calculation).
const LINE_CHANGE_DELAY_MS = 400;
let lineChangeTimer = null;

function countLines(text) {
  let n = 1;
  for (let i = text.indexOf('\n'); i !== -1; i = text.indexOf('\n', i + 1)) n++;
  return n;
}

function runLiveUpdate() {
  clearTimeout(lineChangeTimer);
  const form = document.getElementById('calc-form');
  const current = document.querySelector('.output-container');
  if (!form || !current) return;

  updateHiddenFields();

  if (liveController) liveController.abort();
  liveController = new AbortController();
  const controller = liveController;

  // The shell (static/server_shell.js or static/web/web_shell.js)
  // computes the page: the server via fetch, the web version in Python
  // in the browser. Both return the HTML of the whole page.
  window.EngiPadShell.calculate(form, controller.signal)
    .then(applyResultPage)
    .catch(function (err) {
      if (err && err.name === 'AbortError') return; // superseded by a newer request
      // keep the last good result (visible in the browser console for debugging)
      console.error('EngiPad live update failed:', err);
    });
}

// --- Result blocks: only changed formulas are typeset again ---
//
// After a calculation the result area is not emptied and typeset anew as
// a whole any more. Each block (.formula-block) is compared with the
// block the server/Python delivered last time at the same place: the
// HTML as delivered, before MathJax typeset it (kept in blockSources).
// The equal blocks at the start and at the end stay as they are, with
// their typeset formulas; only the part in between is replaced and
// typeset. A line inserted or deleted in the middle thus keeps all the
// others. With as many blocks as before, the part in between is compared
// block by block as well (a changed value changes only the lines that use
// it, a text line between them stays).
// Anything unusual (a note instead of blocks, a block whose source is
// unknown) falls back to replacing everything, like before.
// The lines a block belongs to (data-lines="7-8", for the document view)
// are not part of the comparison: a line inserted above moves them, the
// block stays and only gets its new numbers.
const blockSources = new WeakMap();
// starts after MathJax's own first typesetting of the page
let typesetQueue = (window.MathJax && MathJax.startup && MathJax.startup.promise
  ? MathJax.startup.promise : Promise.resolve()).catch(function () { /* keep going */ });

// Typeset one after the other (MathJax must not run twice at once).
function typesetLater(elements) {
  if (!elements.length || !(window.MathJax && MathJax.typesetPromise)) return typesetQueue;
  typesetQueue = typesetQueue
    .then(function () { return MathJax.typesetPromise(elements.filter(function (el) { return el.isConnected; })); })
    .catch(function () { /* keep going */ });
  return typesetQueue;
}

// The blocks of a result area, or null if it holds anything else.
function resultBlocks(box) {
  const blocks = [];
  for (let node = box.firstChild; node; node = node.nextSibling) {
    if (node.nodeType === 3 && !node.nodeValue.trim()) continue;   // whitespace
    if (node.nodeType === 8) continue;                               // comment
    if (node.nodeType === 1 && node.classList.contains('dv-extra')) continue;  // document view
    if (node.nodeType === 1 && node.classList.contains('ai-extra')) continue;  // AI marks (static/ai_marks.js)
    if (node.nodeType !== 1 || !node.classList.contains('formula-block')) return null;
    blocks.push(node);
  }
  return blocks;
}

// Remember the delivered HTML of blocks not typeset yet (first page).
function rememberBlockSources(box) {
  const blocks = resultBlocks(box) || [];
  blocks.forEach(function (el) {
    if (!blockSources.has(el) && !el.querySelector('mjx-container')) blockSources.set(el, el.innerHTML);
  });
}

// The text the result shown was computed from: the page that brought it
// carries the workbook and its active sheet (textarea). The document view
// only matches lines to formulas when this is the text of the editor.
// sent: the text as this page sent it. An empty last line of the LAST sheet
// is then the line break at the very end, which parseWorkbookText() takes
// for the end of the file: one more keeps it. (Without that the result of a
// sheet ending with an empty line never belonged to its text: every line
// was shown twice and the formulas could not be clicked, 22.12.2026.)
let resultSource = null;

function rememberResultSource(area, sent) {
  if (!area) { resultSource = null; return; }
  const named = parseWorkbookText(area.value)[0].name !== null;
  const book = parseWorkbookText(sent && named ? area.value + '\n' : area.value);
  const name = area.getAttribute('data-active') || '';
  const sheet = book.find(function (sh) { return (sh.name || '') === name; }) || book[0];
  resultSource = { name: sheet.name || '', code: sheet.code };
}

// The code of the sheet shown when the result is of this sheet, else null.
function resultCode() {
  if (!resultSource || resultSource.name !== (sheets[activeSheet].name || '')) return null;
  return resultSource.code;
}

// Replaces only the changed blocks; returns the new elements (to be
// typeset), or null if the whole area has to be replaced.
function replaceChangedBlocks(current, fresh) {
  const oldEls = resultBlocks(current);
  const newEls = resultBlocks(fresh);
  if (!oldEls || !newEls) return null;
  const oldSrc = oldEls.map(function (el) { return blockSources.get(el); });
  if (oldSrc.some(function (src) { return src === undefined; })) return null;
  const newSrc = newEls.map(function (el) { return el.innerHTML; });

  let pre = 0;
  while (pre < oldEls.length && pre < newEls.length && oldSrc[pre] === newSrc[pre]) pre++;
  let suf = 0;
  while (suf < oldEls.length - pre && suf < newEls.length - pre &&
         oldSrc[oldEls.length - 1 - suf] === newSrc[newEls.length - 1 - suf]) suf++;

  // pairs [old, new] to replace; an old block without a new one goes,
  // a new one without an old one comes (before the anchor)
  const oldMid = oldEls.length - suf - pre;
  const newMid = newEls.length - suf - pre;
  const pairs = [];
  if (oldMid === newMid) {
    for (let i = pre; i < pre + newMid; i++) {
      if (oldSrc[i] !== newSrc[i]) pairs.push([oldEls[i], i]);
    }
  } else {
    for (let i = pre; i < pre + newMid; i++) pairs.push([null, i]);
  }
  const removed = oldMid === newMid ? pairs.map(function (p) { return p[0]; })
                                    : oldEls.slice(pre, pre + oldMid);

  // blocks that stay take the line numbers of their new place
  function renumber(oldEl, newEl) {
    const lines = newEl.getAttribute('data-lines');
    if (lines === null) oldEl.removeAttribute('data-lines');
    else if (oldEl.getAttribute('data-lines') !== lines) oldEl.setAttribute('data-lines', lines);
  }
  for (let i = 0; i < pre; i++) renumber(oldEls[i], newEls[i]);
  for (let k = 1; k <= suf; k++) renumber(oldEls[oldEls.length - k], newEls[newEls.length - k]);
  if (oldMid === newMid) {
    for (let i = pre; i < pre + newMid; i++) if (oldSrc[i] === newSrc[i]) renumber(oldEls[i], newEls[i]);
  }
  const anchor = suf ? oldEls[oldEls.length - suf] : null;

  // new blocks in first, then the old ones out: the box never gets
  // shorter in between (the scroll position would be cut back)
  const added = pairs.map(function (p) {
    const el = document.importNode(newEls[p[1]], true);
    blockSources.set(el, newSrc[p[1]]);
    current.insertBefore(el, p[0] || anchor);
    return el;
  });
  if (removed.length && window.MathJax && MathJax.typesetClear) MathJax.typesetClear(removed);
  removed.forEach(function (el) { el.remove(); });
  return added;
}

// Puts the result area (and the print area) of a freshly computed page
// into the current page, without reloading it.
function applyResultPage(html) {
  const form = document.getElementById('calc-form');
  const current = document.querySelector('.output-container');
  if (!form || !current) return;

  const doc = new DOMParser().parseFromString(html, 'text/html');
  const fresh = doc.querySelector('.output-container');
  if (!fresh) throw new Error('no result area in response');

  // since 1.5.0 the result box itself scrolls (before: its frame)
  const scrollTop = current.scrollTop;
  rememberResultSource(doc.getElementById('code-textarea'), true);

  let added = replaceChangedBlocks(current, fresh);
  if (added === null) {
    if (window.MathJax && MathJax.typesetClear) MathJax.typesetClear([current]);
    current.innerHTML = fresh.innerHTML;
    rememberBlockSources(current);
    added = [current];
  }
  current.setAttribute('style', fresh.getAttribute('style') || '');
  fillPictures(current);

  const freshForm = doc.getElementById('calc-form');
  if (freshForm) form.setAttribute('style', freshForm.getAttribute('style') || '');

  // Results of ALL sheets for printing (only filled when "Print/export
  // all sheets" is on). Typeset on demand, see ensurePrintTypeset().
  const printBox = document.getElementById('print-sheets');
  const freshPrint = doc.getElementById('print-sheets');
  if (printBox && freshPrint) {
    if (window.MathJax && MathJax.typesetClear) MathJax.typesetClear([printBox]);
    printBox.innerHTML = freshPrint.innerHTML;
    printBox.setAttribute('style', freshPrint.getAttribute('style') || '');
    printBox.classList.add('tex2jax_ignore');
    printBox.dataset.typeset = '0';
    fillPictures(printBox);
  }

  document.dispatchEvent(new CustomEvent('engipad:result-applied'));

  // Typeset formulas are taller than their source: until then the box
  // may be too short for the old position -- set it again afterwards,
  // unless the user scrolled in the meantime.
  current.scrollTop = scrollTop;
  const placed = current.scrollTop;
  return typesetLater(added).then(function () {
    if (current.scrollTop === placed) current.scrollTop = scrollTop;
  });
}

function initLiveUpdate() {
  const toggle = document.getElementById('live-update-toggle');
  const form = document.getElementById('calc-form');
  if (!form) return;

  if (toggle) {
    toggle.checked = readLivePreference(toggle.getAttribute('data-default') === '1');
    toggle.addEventListener('change', function () {
      writeLivePreference(toggle.checked);
      if (toggle.checked) runLiveUpdate(); // bring the result up to date once
    });
  }

  codeTextarea.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' || e.isComposing) return;

    if (e.ctrlKey || e.metaKey) {
      e.preventDefault(); // no newline for the shortcut
      if (toggle && toggle.checked) runLiveUpdate();
      else form.requestSubmit();
      return;
    }

    if (toggle && toggle.checked && !e.shiftKey && !e.altKey) {
      // Wait until the browser has inserted the line break.
      setTimeout(runLiveUpdate, 0);
    }
  });

  // Number of lines changed without Enter (see LINE_CHANGE_DELAY_MS).
  // Typing or deleting inside a line does not calculate ("on Enter").
  let linesBefore = null;
  codeTextarea.addEventListener('beforeinput', function () {
    linesBefore = countLines(codeTextarea.value);
  });
  codeTextarea.addEventListener('input', function (e) {
    const before = linesBefore;
    linesBefore = null;
    if (before === null || !(toggle && toggle.checked)) return;
    if (!editorPanelIsOpen()) return;          // the document view calculates itself
    if (e.inputType === 'insertLineBreak' || e.inputType === 'insertParagraph') return; // Enter: above
    if (countLines(codeTextarea.value) === before) return;
    clearTimeout(lineChangeTimer);
    lineChangeTimer = setTimeout(runLiveUpdate, LINE_CHANGE_DELAY_MS);
  });
}

// --- Sheets (workbook) ---
//
// A workbook is ONE text: every sheet starts with a marker line
// "##Name" (see core/workbook.py, which parses it the same way). The
// textarea only shows the active sheet; the whole text is assembled
// when it is needed (calculate, save, autosave) and travels in the
// hidden field "code" of the form. A text whose first non-blank line is
// no marker is a single unnamed sheet -- no tabs, exactly as before.

const SHEET_MARKER_RE = /^##[ \t]*([\p{L}_][\p{L}\p{N}_]*)[ \t]*$/u;
const SHEET_NAME_RE = /^[\p{L}_][\p{L}\p{N}_]*$/u;

let sheets = [{ name: null, code: '' }];
let activeSheet = 0;

function splitLines(text) {
  const lines = text.split(/\r\n|\r|\n/);
  if (lines.length && lines[lines.length - 1] === '') lines.pop();
  return lines;
}

function parseWorkbookText(text) {
  const lines = splitLines(text);
  const first = lines.find(function (l) { return l.trim() !== ''; });
  if (first === undefined || !SHEET_MARKER_RE.test(first.replace(/\s+$/, ''))) {
    return [{ name: null, code: text }];
  }

  const result = [];
  let current = null;
  lines.forEach(function (line) {
    const match = SHEET_MARKER_RE.exec(line.replace(/\s+$/, ''));
    if (match) {
      let name = match[1];
      let n = 2;
      while (result.some(function (sh) { return sh.name === name; })) {
        name = match[1] + '_' + n++; // duplicate name in the file: keep both
      }
      current = { name: name, lines: [] };
      result.push(current);
    } else if (current) {
      current.lines.push(line);
    }
  });

  return result.map(function (sh) { return { name: sh.name, code: sh.lines.join('\n') }; });
}

function serializeWorkbook() {
  if (sheets.length === 1 && sheets[0].name === null) return sheets[0].code;
  return sheets.map(function (sh) { return '##' + sh.name + '\n' + sh.code; }).join('\n');
}

function syncActiveSheet() {
  sheets[activeSheet].code = codeTextarea.value;
}

function getWorkbookText() {
  syncActiveSheet();
  return serializeWorkbook();
}

// The text of a SAVED file: the workbook plus the images that are still
// used (picture("name") somewhere). getWorkbookText() stays the code
// alone -- that is what goes to the server with every calculation.
function getFileText() {
  const code = getWorkbookText();
  return EngiPictures.joinImageSection(code, usedImageEntries());
}

function isNamedWorkbook() {
  return !(sheets.length === 1 && sheets[0].name === null);
}

function updateHiddenFields() {
  const workbookField = document.getElementById('workbook-field');
  const activeField = document.getElementById('active-sheet-field');
  if (workbookField) workbookField.value = getWorkbookText();
  if (activeField) activeField.value = sheets[activeSheet].name || '';
  // Only the NAMES of the images go with a calculation (the server checks
  // picture("...") lines against them); the images stay in the browser.
  const namesField = document.getElementById('image-names-field');
  if (namesField) namesField.value = Array.from(imageStore.keys()).join(',');
}

function updatePrintTitle() {
  const th = document.getElementById('print-sheet-title');
  if (!th) return;
  const named = isNamedWorkbook();
  th.textContent = named ? sheets[activeSheet].name : '';
  const head = th.closest('thead');
  if (head) head.classList.toggle('is-empty', !named);
}

function showSheet(index) {
  activeSheet = index;
  codeTextarea.value = sheets[index].code;
  updateLineNumbers();
  renderTabs();
  updateHiddenFields();
  updatePrintTitle();
  // for a shell that shows something next to the sheet (e.g. a task)
  document.dispatchEvent(new CustomEvent('engipad:sheet-shown', {
    detail: { name: sheets[index].name, index: index },
  }));
}

// Loads a whole workbook text (open file, restored autosave, page load).
function loadWorkbookText(text, preferredActiveName) {
  text = takeImagesFromText(text, true);
  sheets = parseWorkbookText(text);
  let index = 0;
  if (preferredActiveName) {
    const found = sheets.findIndex(function (sh) { return sh.name === preferredActiveName; });
    if (found >= 0) index = found;
  }
  showSheet(index);
  updateImageStatus();
  fillPictures(document);
}

function freeSheetName() {
  let n = 1;
  while (sheets.some(function (sh) { return sh.name === 'S' + n; })) n++;
  return 'S' + n;
}

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function sheetReferenceRegExp(name) {
  return new RegExp('(^|[^\\p{L}\\p{N}_])' + escapeRegExp(name) + '::', 'gu');
}

function switchToSheet(index) {
  if (index === activeSheet) return;
  flushHistory(); // switching the view is not an edit and gets no undo step of its own
  syncActiveSheet();
  showSheet(index);
  runLiveUpdate(); // the right side must show the sheet you switched to
}

function addSheet() {
  if (EDITOR_OPTIONS.fixedSheets) return;
  flushHistory();
  syncActiveSheet();
  if (sheets.length === 1 && sheets[0].name === null) sheets[0].name = freeSheetName();
  sheets.push({ name: freeSheetName(), code: '' });
  showSheet(sheets.length - 1);
  commitHistory();
  runLiveUpdate();
  codeTextarea.focus();
}

function deleteSheet(index) {
  if (EDITOR_OPTIONS.fixedSheets) return;
  flushHistory();
  syncActiveSheet();
  const name = sheets[index].name;
  const pattern = sheetReferenceRegExp(name);
  const users = sheets
    .filter(function (sh, j) { pattern.lastIndex = 0; return j !== index && pattern.test(sh.code); })
    .map(function (sh) { return sh.name; });

  let message = "Delete sheet '" + name + "'?";
  if (users.length) {
    message += '\n\nIt is referenced from: ' + users.join(', ') + '. Those references will fail.';
  }
  if (!window.confirm(message)) return;

  sheets.splice(index, 1);
  if (sheets.length === 1) sheets[0].name = null; // back to a plain single sheet
  showSheet(Math.min(activeSheet, sheets.length - 1));
  commitHistory();
  runLiveUpdate();
}

// Renames a sheet and rewrites "Old::" references in ALL sheets.
function renameSheet(index, newName) {
  if (EDITOR_OPTIONS.fixedSheets) return;
  flushHistory();
  syncActiveSheet();
  const oldName = sheets[index].name;
  const selection = codeTextarea.selectionStart;
  const pattern = sheetReferenceRegExp(oldName);

  sheets.forEach(function (sh) {
    sh.code = sh.code.replace(pattern, function (all, lead) { return lead + newName + '::'; });
  });
  sheets[index].name = newName;

  codeTextarea.value = sheets[activeSheet].code;
  updateLineNumbers();
  try { codeTextarea.setSelectionRange(selection, selection); } catch (e) { /* ignore */ }
  renderTabs();
  updateHiddenFields();
  updatePrintTitle();
  commitHistory();
  runLiveUpdate();
}

function startRename(index, tabEl) {
  if (EDITOR_OPTIONS.fixedSheets) return;
  const oldName = sheets[index].name;
  const input = document.createElement('input');
  input.type = 'text';
  input.value = oldName;
  input.setAttribute('aria-label', 'Sheet name');
  tabEl.textContent = '';
  tabEl.appendChild(input);
  input.focus();
  input.select();

  let finished = false;

  function problem(value) {
    if (!SHEET_NAME_RE.test(value)) {
      return 'Letters, digits and _ only; must start with a letter (no spaces).';
    }
    if (sheets.some(function (sh, j) { return j !== index && sh.name === value; })) {
      return 'A sheet with this name already exists.';
    }
    return '';
  }

  function finish(commit) {
    if (finished) return;
    const value = input.value.trim();
    if (commit && value !== oldName) {
      const why = problem(value);
      if (why) {
        input.classList.add('is-invalid');
        input.title = why;
        return false; // stay in the field
      }
      finished = true;
      renameSheet(index, value);
      return true;
    }
    finished = true;
    renderTabs();
    return true;
  }

  input.addEventListener('keydown', function (e) {
    e.stopPropagation();
    if (e.key === 'Enter') { e.preventDefault(); finish(true); }
    else if (e.key === 'Escape') { e.preventDefault(); finish(false); }
  });
  input.addEventListener('input', function () {
    input.classList.remove('is-invalid');
    input.title = '';
  });
  input.addEventListener('blur', function () {
    if (!finished && finish(true) === false) finish(false); // invalid on blur: revert
  });
  input.addEventListener('click', function (e) { e.stopPropagation(); });
  input.addEventListener('dblclick', function (e) { e.stopPropagation(); });
}

function renderTabs() {
  const box = document.getElementById('sheet-tabs');
  if (!box) return;
  box.textContent = '';
  if (!isNamedWorkbook()) return;

  sheets.forEach(function (sh, index) {
    const tab = document.createElement('span');
    tab.className = 'sheet-tab' + (index === activeSheet ? ' is-active' : '');
    tab.setAttribute('role', 'tab');
    if (!EDITOR_OPTIONS.fixedSheets) tab.title = 'Double-click to rename';

    const label = document.createElement('span');
    label.textContent = sh.name;
    tab.appendChild(label);

    if (index === activeSheet && !EDITOR_OPTIONS.fixedSheets) {
      const close = document.createElement('button');
      close.type = 'button';
      close.className = 'sheet-tab-close';
      close.textContent = '×';
      close.title = 'Delete sheet';
      close.addEventListener('click', function (e) { e.stopPropagation(); deleteSheet(index); });
      close.addEventListener('dblclick', function (e) { e.stopPropagation(); });
      tab.appendChild(close);
    }

    tab.addEventListener('click', function () { switchToSheet(index); });
    tab.addEventListener('dblclick', function (e) {
      if (EDITOR_OPTIONS.fixedSheets) return;
      e.preventDefault();
      if (index !== activeSheet) { syncActiveSheet(); showSheet(index); runLiveUpdate(); }
      startRename(index, box.children[index]);
    });
    box.appendChild(tab);
  });
  document.dispatchEvent(new CustomEvent('engipad:tabs-rendered'));
}

// --- Printing ---
// The sheet name goes into the printed header (CSS, @media print). With
// "Print/export all sheets" the results of all sheets (already in the
// page, see runLiveUpdate()/the server) are printed instead; they are
// typeset only now, so normal work doesn't pay for them.

function ensurePrintTypeset(box) {
  if (box.dataset.typeset === '1') return;
  box.classList.remove('tex2jax_ignore');
  if (window.MathJax && MathJax.typeset) {
    try { MathJax.typeset([box]); } catch (e) { /* print what we have */ }
  }
  box.dataset.typeset = '1';
}

// A formula cannot wrap. One that is wider than the paper is scaled down
// to the page width by the print CSS (main.css, .engi-fit), which needs
// its size and the ratio font size / width. Measured here, on screen; the
// width of the paper is only known to the CSS.
const PRINT_FIT_RESERVE = 0.98;

function measureFormulasForPrint(root) {
  const measured = [];
  root.querySelectorAll('mjx-container').forEach(function (box) {
    const math = box.querySelector('mjx-math');
    // Without the values of an earlier printout, if any.
    box.classList.remove('engi-fit');
    if (!math) return;
    const width = math.getBoundingClientRect().width;
    const size = parseFloat(getComputedStyle(box).fontSize);
    if (width > 0 && size > 0) measured.push([box, size, width]);
  });
  measured.forEach(function (entry) {
    entry[0].style.setProperty('--engi-size', entry[1] + 'px');
    entry[0].style.setProperty('--engi-fit', String(PRINT_FIT_RESERVE * entry[1] / entry[2]));
    entry[0].classList.add('engi-fit');
  });
}

// #print-sheets is hidden on screen; nothing can be measured in a hidden
// element (neither by MathJax nor above), so it is laid out, unseen, for
// the moment of fn().
function whileLaidOut(box, fn) {
  const before = box.getAttribute('style') || '';
  box.setAttribute('style', before + '; display: block; position: absolute; visibility: hidden;');
  try { fn(); } finally { box.setAttribute('style', before); }
}

let titleBeforePrint = null;

function initPrinting() {
  window.addEventListener('beforeprint', function () {
    titleBeforePrint = document.title;
    const result = document.querySelector('.print-frame .output-container');
    if (result) measureFormulasForPrint(result);
    const allToggle = document.getElementById('all-sheets-toggle');
    const box = document.getElementById('print-sheets');

    if (isNamedWorkbook() && allToggle && allToggle.checked && box && box.querySelector('.print-sheet')) {
      whileLaidOut(box, function () {
        ensurePrintTypeset(box);
        measureFormulasForPrint(box);
      });
      document.body.classList.add('print-all');
      document.title = 'EngiPad – all sheets';
    } else if (isNamedWorkbook()) {
      // Also shown in the browser's own print header and used as the PDF file name.
      document.title = 'EngiPad – ' + sheets[activeSheet].name;
    }
  });

  window.addEventListener('afterprint', function () {
    document.body.classList.remove('print-all');
    if (titleBeforePrint !== null) document.title = titleBeforePrint;
    titleBeforePrint = null;
  });
}

const ALL_SHEETS_KEY = 'engipad_all_sheets';

function initSheets() {
  const form = document.getElementById('calc-form');

  loadWorkbookText(codeTextarea.value, codeTextarea.getAttribute('data-active') || '');

  codeTextarea.addEventListener('input', syncActiveSheet);
  if (form) form.addEventListener('submit', updateHiddenFields);

  const newBtn = document.getElementById('new-sheet-btn');
  if (newBtn) newBtn.addEventListener('click', addSheet);

  const allToggle = document.getElementById('all-sheets-toggle');
  if (allToggle) {
    try {
      const stored = window.localStorage.getItem(ALL_SHEETS_KEY);
      if (stored === '1') allToggle.checked = true;
      else if (stored === '0') allToggle.checked = false;
    } catch (e) { /* storage blocked: keep what the page says */ }

    allToggle.addEventListener('change', function () {
      try { window.localStorage.setItem(ALL_SHEETS_KEY, allToggle.checked ? '1' : '0'); } catch (e) { /* ignore */ }
      runLiveUpdate(); // fetch (or drop) the results of all sheets
    });
  }

  initPrinting();
}

// --- Pictures: picture("name") lines (see core/images.py, static/pictures.js) ---
//
// The images live HERE, in the browser: in imageStore (name -> {b64,
// bytes, width, height}), in the saved file (image section at its end)
// and in the autosave. A calculation only sends their NAMES to the
// server (hidden field "image_names"); the LaTeX export sends the used
// ones once more. The result shows an <img data-name="..."> placeholder
// whose picture is put in by fillPictures() after every update.
//
// An image that no sheet refers to any more is not saved (see
// usedImageEntries()) -- but it stays in memory until the next upload, so
// Ctrl+Z after deleting a picture line brings the picture back too.

const imageStore = new Map();

function allSheetCodes() {
  syncActiveSheet();
  return sheets.map(function (sh) { return sh.code; });
}

// Images that are still used, in order of first use.
function usedImageEntries() {
  return EngiPictures.referencedNames(allSheetCodes())
    .filter(function (name) { return imageStore.has(name); })
    .map(function (name) { return { name: name, b64: imageStore.get(name).b64 }; });
}

function usedImageBytes() {
  return usedImageEntries().reduce(function (sum, entry) {
    return sum + imageStore.get(entry.name).bytes;
  }, 0);
}

function imageLimitBytes() {
  const select = document.getElementById('image-limit-select');
  const mb = select ? parseInt(select.value, 10) : 1;
  return (mb > 0 ? mb : 1) * 1024 * 1024;
}

function updateImageStatus() {
  const btn = document.getElementById('image-btn');
  if (!btn) return;
  const used = usedImageEntries().length;
  const kb = Math.round(usedImageBytes() / 1024);
  btn.title = 'Insert image (PNG) – ' + used + '/' + window.ENGIPAD_IMAGES.maxImages +
    ' images, ' + kb + ' KB of ' + Math.round(imageLimitBytes() / 1024 / 1024) + ' MB';
}

// Puts the pictures of the store into the <img> placeholders of a result.
function fillPictures(root) {
  (root || document).querySelectorAll('img.engipad-picture').forEach(function (img) {
    const entry = imageStore.get(img.getAttribute('data-name'));
    if (!entry) {
      img.title = 'Image not loaded';
      return;
    }
    const src = 'data:image/png;base64,' + entry.b64;
    if (img.getAttribute('src') !== src) img.setAttribute('src', src);
  });
}

function addImagesToStore(images) {
  images.forEach(function (image) {
    imageStore.set(image.name, {
      b64: image.b64, bytes: image.bytes, width: image.width, height: image.height,
    });
  });
}

// Opening a file / restoring: takes the image section off the text,
// loads its images and returns the text without it.
function takeImagesFromText(text, announce) {
  const split = EngiPictures.splitImageSection(text);
  addImagesToStore(split.images);
  if (announce && split.warnings.length) window.alert(split.warnings.join('\n'));
  return split.code;
}

// Page reload after a calculation: the code comes from the server, the
// images from the last autosave (only those not loaded yet).
function mergeImagesFromText(text) {
  const split = EngiPictures.splitImageSection(text);
  addImagesToStore(split.images.filter(function (image) { return !imageStore.has(image.name); }));
}

function pruneUnreferencedImages() {
  const used = EngiPictures.referencedNames(allSheetCodes());
  Array.from(imageStore.keys()).forEach(function (name) {
    if (used.indexOf(name) < 0) imageStore.delete(name);
  });
}

function uniqueImageName(base) {
  const max = window.ENGIPAD_IMAGES.nameMaxLength;
  let name = base.slice(0, max);
  let n = 2;
  while (imageStore.has(name)) {
    const suffix = '_' + n++;
    name = base.slice(0, max - suffix.length) + suffix;
  }
  return name;
}

function bytesToBase64(bytes) {
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

function loadImageElement(file) {
  return new Promise(function (resolve, reject) {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      reject(new Error('The file could not be read as an image.'));
    };
    img.src = url;
  });
}

// Shrinks the picture step by step (1200, 900, 700, ... px wide) until it
// fits the limits; the canvas re-encodes it as a plain PNG.
async function encodeWithinLimits(img, perImageLimit, bytesLeft) {
  const c = window.ENGIPAD_IMAGES;
  const w = img.naturalWidth;
  const h = img.naturalHeight;
  const widths = [];
  [c.maxPixelWidth, 900, 700, 500, 350, 250].forEach(function (step) {
    const tw = Math.min(w, step);
    if (widths.indexOf(tw) < 0) widths.push(tw);
  });

  for (let i = 0; i < widths.length; i++) {
    const tw = widths[i];
    const th = Math.max(1, Math.round(h * tw / w));
    if (th > c.maxPixelHeight || tw * th > c.maxPixels) continue;

    const canvas = document.createElement('canvas');
    canvas.width = tw;
    canvas.height = th;
    canvas.getContext('2d').drawImage(img, 0, 0, tw, th);
    const blob = await new Promise(function (resolve) { canvas.toBlob(resolve, 'image/png'); });
    if (!blob) continue;
    if (blob.size <= perImageLimit && blob.size <= bytesLeft) {
      return new Uint8Array(await blob.arrayBuffer());
    }
  }
  return null;
}

async function addImageFromFile(file) {
  const c = window.ENGIPAD_IMAGES;
  try {
    const head = new Uint8Array(await file.slice(0, 8).arrayBuffer());
    const signature = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
    if (head.length < 8 || signature.some(function (b, i) { return head[i] !== b; })) {
      throw new Error('Only PNG images are supported.');
    }

    // Images that nothing refers to any more make room first.
    pruneUnreferencedImages();
    if (imageStore.size >= c.maxImages) {
      throw new Error('At most ' + c.maxImages + ' images per file. Delete a picture(...) line first.');
    }

    const total = imageLimitBytes();
    const perImage = EngiPictures.perImageLimit(total);
    const bytesLeft = total - usedImageBytes();
    const img = await loadImageElement(file);
    const bytes = await encodeWithinLimits(img, perImage, bytesLeft);
    if (!bytes) {
      throw new Error('The image is too large for the image limit (' +
        Math.floor(Math.min(perImage, bytesLeft) / 1024) + ' KB are available for it). ' +
        'Use a smaller picture or raise "Image limit" in the settings.');
    }

    const b64 = bytesToBase64(bytes);
    const info = EngiPictures.pngInfo(b64, perImage);
    const base = file.name.replace(/\.[^.]*$/, '').replace(/[^A-Za-z0-9_]/g, '_') || 'image';
    const name = uniqueImageName(base);
    addImagesToStore([{ name: name, b64: b64, bytes: info.bytes, width: info.width, height: info.height }]);

    // The line shows all options with their defaults, so the user can see
    // how to change the picture without opening the guide.
    const shown = Math.min(info.width, c.defaultDisplayWidth);
    insertSnippet('picture("' + name + '", width=' + shown + ', align=' + c.defaultAlignment + ')', 0);
    updateImageStatus();
    fillPictures(document);
    const live = document.getElementById('live-update-toggle');
    if (live && live.checked) runLiveUpdate();
  } catch (err) {
    window.alert(err && err.message ? err.message : 'The image could not be added.');
  }
}

function initPictures() {
  const btn = document.getElementById('image-btn');
  const input = document.getElementById('image-input');

  if (btn && input) {
    btn.addEventListener('click', function () { input.click(); });
    input.addEventListener('change', function () {
      const file = input.files[0];
      input.value = ''; // the same file may be chosen again
      if (file) addImageFromFile(file);
    });
  }

  const select = document.getElementById('image-limit-select');
  if (select) select.addEventListener('change', updateImageStatus);

  codeTextarea.addEventListener('input', updateImageStatus);
  updateImageStatus();
  fillPictures(document);
}

// --- Undo / Redo (own history of the whole workbook) ---
//
// The browser's own undo of a textarea cannot be used here: it does not
// survive a switch to another sheet, a rename (which rewrites the
// references in ALL sheets), opening a file, and it is unreliable with
// the auto-correction of tablet keyboards. So EngiPad keeps its own
// history: a list of snapshots of the whole workbook (all sheets, the
// sheet that was shown, the cursor). Undo/Redo step through it, the
// buttons and Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z use the same history, and
// the browser's own undo is switched off in the editor.
//
// What becomes one step:  typing in one go (a pause of HISTORY_PAUSE_MS,
// the change from typing to deleting, or Enter ends a step); a paste, a
// cut or a drop; an inserted snippet or picture line; adding, deleting
// and renaming a sheet. Switching sheets is not an edit and no step; undo
// shows the sheet in which the undone change happened. The history is
// not saved (neither in the file nor in the autosave) and starts anew
// when a file is opened. Pictures are not part of it: a picture whose
// line is undone away stays in memory until the next upload.

const HISTORY_LIMIT = 200;
const HISTORY_PAUSE_MS = 700;
const HISTORY_OWN_STEP_TYPES = [
  'insertFromPaste', 'insertFromDrop', 'insertFromYank', 'deleteByCut', 'deleteByDrag',
  'insertLineBreak', 'insertParagraph',
];

let historySteps = [];
let historyIndex = -1;
let historyTimer = null;
let historyPending = false; // typed since the last step
let historyKind = null; // 'insert' or 'delete': the last kind of typing
let historyOwnStep = false;
let historyComposing = false;

function takeHistorySnapshot() {
  syncActiveSheet();
  return {
    sheets: sheets.map(function (sh) { return { name: sh.name, code: sh.code }; }),
    active: activeSheet,
    selStart: codeTextarea.selectionStart,
    selEnd: codeTextarea.selectionEnd,
  };
}

function sameWorkbook(a, b) {
  return a.sheets.length === b.sheets.length && a.sheets.every(function (sh, i) {
    return sh.name === b.sheets[i].name && sh.code === b.sheets[i].code;
  });
}

function updateHistoryButtons() {
  const undoBtn = document.getElementById('undo-btn');
  const redoBtn = document.getElementById('redo-btn');
  if (undoBtn) undoBtn.disabled = !(historyIndex > 0 || historyPending);
  if (redoBtn) redoBtn.disabled = !(historyIndex < historySteps.length - 1);
}

// Records the current state as a step (nothing if nothing changed).
function commitHistory() {
  clearTimeout(historyTimer);
  historyTimer = null;
  historyPending = false;

  const snap = takeHistorySnapshot();
  const current = historySteps[historyIndex];
  if (current && sameWorkbook(current, snap)) {
    current.selStart = snap.selStart;
    current.selEnd = snap.selEnd;
    updateHistoryButtons();
    return;
  }

  historySteps.length = historyIndex + 1; // a new change ends the redo branch
  historySteps.push(snap);
  if (historySteps.length > HISTORY_LIMIT) historySteps.shift();
  historyIndex = historySteps.length - 1;
  updateHistoryButtons();
}

// Ends the step that typing has begun (if any).
function flushHistory() {
  if (historyPending) commitHistory();
}

function resetHistory() {
  clearTimeout(historyTimer);
  historyTimer = null;
  historyPending = false;
  historyKind = null;
  historySteps = [takeHistorySnapshot()];
  historyIndex = 0;
  updateHistoryButtons();
}

function scheduleHistoryStep() {
  clearTimeout(historyTimer);
  historyTimer = setTimeout(function () {
    if (historyComposing) { scheduleHistoryStep(); return; } // wait until the composition is finished
    commitHistory();
  }, HISTORY_PAUSE_MS);
  updateHistoryButtons();
}

function applyHistorySnapshot(snap) {
  const before = sheets.map(function (sh) { return sh.name; }).join('\u0000') + '\u0001' + activeSheet;

  syncActiveSheet();
  const old = sheets;
  sheets = snap.sheets.map(function (sh) { return { name: sh.name, code: sh.code }; });

  // Show the sheet that changes (stay if it is among them); with another number
  // of sheets the sheet of the snapshot.
  let target = Math.min(snap.active, sheets.length - 1);
  let exact = true;
  if (old.length === sheets.length) {
    const changed = [];
    sheets.forEach(function (sh, i) {
      if (sh.name !== old[i].name || sh.code !== old[i].code) changed.push(i);
    });
    if (changed.length > 0 && changed.indexOf(activeSheet) < 0) target = changed[0];
    else if (changed.length > 0) target = activeSheet;
    exact = target === snap.active;
  }
  showSheet(target);
  try {
    if (exact) codeTextarea.setSelectionRange(snap.selStart, snap.selEnd);
    else codeTextarea.setSelectionRange(codeTextarea.value.length, codeTextarea.value.length);
  } catch (e) { /* ignore */ }

  updateImageStatus();
  scheduleAutosave();

  // The result is only refreshed if it would otherwise show another sheet
  // (or sheet set) than the editor; else like for typing: live update or Calculate.
  const after = sheets.map(function (sh) { return sh.name; }).join('\u0000') + '\u0001' + activeSheet;
  const live = document.getElementById('live-update-toggle');
  if (before !== after || (live && live.checked)) runLiveUpdate();
}

function undoHistory() {
  flushHistory();
  if (historyIndex <= 0) return;
  historyIndex--;
  applyHistorySnapshot(historySteps[historyIndex]);
  updateHistoryButtons();
}

function redoHistory() {
  flushHistory();
  if (historyIndex >= historySteps.length - 1) return;
  historyIndex++;
  applyHistorySnapshot(historySteps[historyIndex]);
  updateHistoryButtons();
}

// "Calculate" reloads the page; the history must survive that. It is kept in
// sessionStorage (this tab only) and only taken back if its current step is
// exactly the workbook that is in the editor now.
const HISTORY_STORAGE_KEY = 'engipad_history';

function saveHistoryForReload() {
  try {
    flushHistory();
    let steps = historySteps;
    let index = historyIndex;
    for (;;) {
      try {
        sessionStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify({ steps: steps, index: index }));
        return;
      } catch (e) {
        if (steps.length <= 1) throw e;
        const cut = Math.max(1, Math.floor(steps.length / 4)); // storage full: drop the oldest steps
        steps = steps.slice(cut);
        index = Math.max(0, index - cut);
      }
    }
  } catch (e) {
    try { sessionStorage.removeItem(HISTORY_STORAGE_KEY); } catch (e2) { /* ignore */ }
  }
}

function restoreHistoryAfterReload() {
  try {
    const raw = sessionStorage.getItem(HISTORY_STORAGE_KEY);
    sessionStorage.removeItem(HISTORY_STORAGE_KEY);
    if (!raw) return;
    const data = JSON.parse(raw);
    if (!data || !Array.isArray(data.steps) || typeof data.index !== 'number') return;
    if (data.index < 0 || data.index >= data.steps.length) return;
    if (!sameWorkbook(data.steps[data.index], takeHistorySnapshot())) return;
    historySteps = data.steps.slice(-HISTORY_LIMIT);
    historyIndex = data.index - (data.steps.length - historySteps.length);
    updateHistoryButtons();
  } catch (e) { /* unusable: start with an empty history */ }
}

function initHistory() {
  resetHistory();
  restoreHistoryAfterReload();
  window.addEventListener('pagehide', saveHistoryForReload);
  window.addEventListener('beforeunload', saveHistoryForReload);

  codeTextarea.addEventListener('beforeinput', function (e) {
    const type = e.inputType || '';
    // Undo/redo of the system (keyboard of a tablet, shake, context menu): ours instead.
    if (type === 'historyUndo') { e.preventDefault(); undoHistory(); return; }
    if (type === 'historyRedo') { e.preventDefault(); redoHistory(); return; }

    const kind = type.indexOf('delete') === 0 ? 'delete' : 'insert';
    historyOwnStep = HISTORY_OWN_STEP_TYPES.indexOf(type) >= 0;
    if (historyOwnStep || (historyKind !== null && kind !== historyKind)) flushHistory();
    historyKind = kind;
  });

  codeTextarea.addEventListener('input', function () {
    syncActiveSheet();
    historyPending = true;
    if (historyOwnStep) {
      historyOwnStep = false;
      commitHistory();
      historyKind = null;
    } else {
      scheduleHistoryStep();
    }
  });

  codeTextarea.addEventListener('compositionstart', function () { historyComposing = true; });
  codeTextarea.addEventListener('compositionend', function () { historyComposing = false; });

  codeTextarea.addEventListener('keydown', function (e) {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.isComposing) return;
    const key = (e.key || '').toLowerCase();
    if (key === 'z' && !e.shiftKey) { e.preventDefault(); undoHistory(); }
    else if ((key === 'z' && e.shiftKey) || key === 'y') { e.preventDefault(); redoHistory(); }
  });

  [['undo-btn', undoHistory], ['redo-btn', redoHistory]].forEach(function (entry) {
    const btn = document.getElementById(entry[0]);
    if (!btn) return;
    // A tap on the button must not take the focus (and the on-screen keyboard) from the editor.
    btn.addEventListener('mousedown', function (e) { e.preventDefault(); });
    btn.addEventListener('click', entry[1]);
  });
}

// The LaTeX export needs the picture data (JSON {name: Base64}); every
// calculation carries only the names. Used by the shells for the export.
function exportImagesJson() {
  const data = {};
  usedImageEntries().forEach(function (entry) { data[entry.name] = entry.b64; });
  return Object.keys(data).length ? JSON.stringify(data) : '';
}

// --- Line numbers and line spacing of the editor ---
// The numbers count the lines of the sheet shown, from 1, like the error
// messages ("Error in line 3"). The editor does not wrap lines
// (white-space: pre), so every text line is exactly one number.
let lineNumberCount = 0;

function updateLineNumbers() {
  const gutter = document.getElementById('line-numbers');
  if (!gutter) return;
  const count = codeTextarea.value.split('\n').length;
  if (count !== lineNumberCount) {
    // one element per number (marks of the AI assistant); the text stays "1\n2\n..."
    const numbers = [];
    for (let i = 1; i <= count; i++) numbers.push('<span>' + i + '</span>');
    gutter.innerHTML = numbers.join('\n');
    lineNumberCount = count;
    document.dispatchEvent(new CustomEvent('engipad:line-numbers'));
  }
  gutter.scrollTop = codeTextarea.scrollTop;
}

// Settings -> "Line spacing" (percent of the original line-height): takes
// effect while typing; the server reads the same field (Python:
// core/request_options.py, parse_line_spacing_pct) for the next page.
function applyLineSpacing() {
  const input = document.getElementById('linespacing-input');
  const wrap = document.querySelector('.editor-wrap');
  if (!input || !wrap) return;
  const fallback = parseFloat(input.getAttribute('data-default')) || 100;
  const min = parseFloat(input.getAttribute('data-min')) || 80;
  const max = parseFloat(input.getAttribute('data-max')) || 250;
  const base = parseFloat(input.getAttribute('data-base')) || 1.8;
  let pct = parseFloat(input.value.trim());
  if (!(pct > 0) || !isFinite(pct)) pct = fallback;
  pct = Math.max(min, Math.min(max, Math.round(pct)));
  wrap.style.setProperty('--editor-line-height', String(+(base * pct / 100).toPrecision(4)));
  updateLineNumbers();
}

function initLineNumbers() {
  codeTextarea.addEventListener('input', updateLineNumbers);
  codeTextarea.addEventListener('scroll', function () {
    const gutter = document.getElementById('line-numbers');
    if (gutter) gutter.scrollTop = codeTextarea.scrollTop;
  });
  window.addEventListener('resize', updateLineNumbers);
  const input = document.getElementById('linespacing-input');
  if (input) input.addEventListener('input', applyLineSpacing);
  updateLineNumbers();
}

// For a shell that keeps the workbook itself: all sheets, a whole
// workbook to load (like Open: undo starts afresh), the sheet shown.
function getSheets() {
  syncActiveSheet();
  return sheets.map(function (sh) { return { name: sh.name, code: sh.code }; });
}

function setWorkbook(text, activeName) {
  loadWorkbookText(text, activeName || '');
  resetHistory();
  document.dispatchEvent(new CustomEvent('engipad:workbook-replaced'));
}

function activeSheetName() {
  return sheets[activeSheet].name;
}

// --- AI assistant (static/ai_tools.js) ---
//
// The AI changes sheets through these functions only. All changes of ONE
// answer form ONE undo step (tag = the answer): the first change starts a
// step after the state before the answer, every further change of the
// same answer replaces that step. The sheet shown does not change. A
// single unnamed sheet is called "S1" (the name it gets with a second
// sheet). The text itself is the truth: undo, autosave, saving, export
// work as always.
const AI_UNNAMED = 'S1';

function aiSheets() {
  syncActiveSheet();
  return sheets.map(function (sh) { return { name: sh.name === null ? AI_UNNAMED : sh.name, code: sh.code }; });
}

function aiSheetIndex(name) {
  if (sheets.length === 1 && sheets[0].name === null) return name === AI_UNNAMED ? 0 : -1;
  return sheets.findIndex(function (sh) { return sh.name === name; });
}

function commitAIStep(tag) {
  clearTimeout(historyTimer);
  historyTimer = null;
  historyPending = false;
  const snap = takeHistorySnapshot();
  snap.ai = tag;
  const top = historySteps[historyIndex];
  if (top && top.ai === tag && historyIndex === historySteps.length - 1) {
    historySteps[historyIndex] = snap;           // the same answer: still one step
  } else {
    historySteps.length = historyIndex + 1;
    historySteps.push(snap);
    if (historySteps.length > HISTORY_LIMIT) historySteps.shift();
    historyIndex = historySteps.length - 1;
  }
  updateHistoryButtons();
}

function afterAIChange(index, tag) {
  if (index === activeSheet) showSheet(activeSheet);  // the text field, line numbers, document view
  else { renderTabs(); updateHiddenFields(); }
  updateImageStatus();
  scheduleAutosave();
  commitAIStep(tag);
  runLiveUpdate();
}

// Replaces the code of a sheet. Returns '' or an error text for the AI.
function aiSetSheetCode(name, code, tag) {
  flushHistory();
  syncActiveSheet();
  const index = aiSheetIndex(name);
  if (index < 0) return 'There is no sheet "' + name + '".';
  if (sheets[index].code === code) return '';
  sheets[index].code = code;
  afterAIChange(index, tag);
  return '';
}

// Adds a sheet at the end (the sheet shown stays). '' or an error text.
function aiAddSheet(name, code, tag) {
  if (EDITOR_OPTIONS.fixedSheets) return 'New sheets are not possible here.';
  if (typeof name !== 'string' || !SHEET_NAME_RE.test(name) || name.indexOf('::') >= 0) {
    return 'The sheet name "' + name + '" is not valid: letters, digits and _, starting with a letter or _.';
  }
  flushHistory();
  syncActiveSheet();
  if (aiSheets().some(function (sh) { return sh.name === name; })) return 'A sheet "' + name + '" exists already.';
  if (sheets.length === 1 && sheets[0].name === null) sheets[0].name = AI_UNNAMED;
  sheets.push({ name: name, code: code });
  afterAIChange(sheets.length - 1, tag);
  return '';
}

// Shows a sheet and its line: the cursor in the editor, or (document
// view) the formula of that line scrolled into view.
function revealLine(name, line) {
  const index = aiSheetIndex(name);
  if (index < 0) return;
  switchToSheet(index);
  if (editorPanelIsOpen()) {
    const lines = codeTextarea.value.split('\n');
    let pos = 0;
    for (let k = 0; k < Math.min(line - 1, lines.length); k++) pos += lines[k].length + 1;
    codeTextarea.focus();
    try { codeTextarea.setSelectionRange(pos, pos); } catch (e) { /* ignore */ }
    return;
  }
  function scroll() {
    const blocks = document.querySelectorAll('.output-container .formula-block[data-lines]');
    for (let i = 0; i < blocks.length; i++) {
      const span = blocks[i].getAttribute('data-lines').split('-').map(Number);
      if (span[1] >= line) { blocks[i].scrollIntoView({ block: 'center' }); return; }
    }
  }
  scroll();
  document.addEventListener('engipad:result-applied', scroll, { once: true });
}

// What the shells (server_shell.js, web/web_shell.js) may use.
window.EngiPadEditor = {
  applyResultPage: applyResultPage,
  exportImagesJson: exportImagesJson,
  saveAutosave: saveAutosave,
  updateHiddenFields: updateHiddenFields,
  getSheets: getSheets,
  setWorkbook: setWorkbook,
  activeSheetName: activeSheetName,
  // for the document view (static/docview.js)
  resultCode: resultCode,
  runLiveUpdate: runLiveUpdate,
  undo: undoHistory,
  redo: redoHistory,
  editorPanelIsOpen: editorPanelIsOpen,
  documentOnly: EDITOR_OPTIONS.documentOnly,
  startText: EDITOR_OPTIONS.startText,
  // for the AI assistant (static/ai_tools.js)
  aiSheets: aiSheets,
  aiSetSheetCode: aiSetSheetCode,
  aiAddSheet: aiAddSheet,
  revealLine: revealLine,
};

// the blocks of the first page, before MathJax typesets them, and the
// text they were computed from (the page brought both)
(function () {
  const out = document.querySelector('.output-container');
  if (out) rememberBlockSources(out);
  rememberResultSource(codeTextarea);
})();
loadIcons();
initEditorPanel();
initDropdowns();
initToolbarOverflow();
initAutosave();
initSheets();
initLineNumbers();
initPictures();
initHistory();
initNewCalculation();
loadExample();
initLiveUpdate();
