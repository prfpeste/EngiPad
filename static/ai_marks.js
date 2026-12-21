// AI assistant: marks of a proposal (since 2.0, step 3b).
//
// Before the AI changes a sheet for the first time, its text is kept as the
// BASE of the proposal. The marks are always computed afresh from a line
// diff "base <-> text now" -- so they stay right whatever happens meanwhile:
// the user types, undoes, redoes, the AI changes more. Nothing to keep in
// step.
//   document (result column)  formula of a changed/new line: yellow;
//                             deleted lines: in their old place, struck
//                             through and faded (text, not calculated)
//   text editor               line number yellow; deleted lines: a red
//                             mark between the numbers
//   sheet tab                 a dot while the sheet has a proposal
//   bar above the document    "Accept": the text now becomes the base, all
//                             marks are gone. (No "Reject": Undo takes the
//                             whole answer back, decided with the user.)
// A sheet that was empty or that the AI created gets no line marks, only
// the dot. Marks are screen only: never in a file, the print or the export.
// The proposal survives "Calculate" (session storage of the tab); opening a
// file or a new calculation ends it.
//
// window.EngiPadAIMarks: remember(name, code), rememberCreated(name),
// refresh(), accept(), pending() -> [sheet names], marksOf(name)
(function () {
  'use strict';

  const STORE_KEY = 'engipad_ai_proposal';
  const MAX_DIFF_CELLS = 4000000;      // beyond that: the changed middle as one block

  let bases = {};                      // sheet name -> text before the AI
  let created = [];                    // sheets the AI created (or that were empty)
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(STORE_KEY) || 'null');
    if (saved && typeof saved.bases === 'object' && Array.isArray(saved.created)) {
      bases = saved.bases;
      created = saved.created.filter(function (n) { return typeof n === 'string'; });
    }
  } catch (e) { /* nothing kept */ }

  function save() {
    try {
      if (Object.keys(bases).length || created.length) {
        window.sessionStorage.setItem(STORE_KEY, JSON.stringify({ bases: bases, created: created }));
      } else {
        window.sessionStorage.removeItem(STORE_KEY);
      }
    } catch (e) { /* the marks stay for this page view */ }
  }

  function editor() { return window.EngiPadEditor; }

  function currentSheets() {
    const E = editor();
    return E && E.aiSheets ? E.aiSheets() : [];
  }

  function shownName() {
    const E = editor();
    return E ? (E.activeSheetName() || 'S1') : null;
  }

  // ------------------------------------------------------------------ diff

  // -> {changed: [indices of lines now], deleted: [{at, lines}]}; "at" =
  // index of the line now in front of which the deleted lines stood.
  function diff(baseText, nowText) {
    const a = baseText.split('\n'), b = nowText.split('\n');
    let head = 0;
    while (head < a.length && head < b.length && a[head] === b[head]) head++;
    let tail = 0;
    while (tail < a.length - head && tail < b.length - head &&
           a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
    const A = a.slice(head, a.length - tail), B = b.slice(head, b.length - tail);
    const changed = [], deleted = [];
    if (!A.length && !B.length) return { changed: changed, deleted: deleted };

    let pairs;                         // matched [i, j] in A, B
    if (A.length * B.length > MAX_DIFF_CELLS) {
      pairs = [];
    } else {
      const n = A.length, m = B.length;
      const L = [];
      for (let i = 0; i <= n; i++) L.push(new Int32Array(m + 1));
      for (let i = n - 1; i >= 0; i--) {
        for (let j = m - 1; j >= 0; j--) {
          L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
        }
      }
      pairs = [];
      let i = 0, j = 0;
      while (i < n && j < m) {
        if (A[i] === B[j]) { pairs.push([i, j]); i++; j++; }
        else if (L[i + 1][j] >= L[i][j + 1]) i++;
        else j++;
      }
    }
    pairs.push([A.length, B.length]);   // the end
    let i = 0, j = 0;
    pairs.forEach(function (p) {
      if (p[0] > i) deleted.push({ at: head + j, lines: A.slice(i, p[0]) });
      for (let k = j; k < p[1]; k++) changed.push(head + k);
      i = p[0] + 1;
      j = p[1] + 1;
    });
    return { changed: changed, deleted: deleted };
  }

  // ------------------------------------------------------------- the state

  function remember(name, code) {
    if (name in bases || created.indexOf(name) >= 0) return;   // the proposal goes on
    if (code.trim() === '') created.push(name);
    else bases[name] = code;
    save();
  }

  function rememberCreated(name) {
    if (created.indexOf(name) < 0) created.push(name);
    delete bases[name];
    save();
  }

  function pending() {
    return currentSheets().filter(function (sh) {
      return created.indexOf(sh.name) >= 0 || (sh.name in bases && bases[sh.name] !== sh.code);
    }).map(function (sh) { return sh.name; });
  }

  function marksOf(name) {
    const sheet = currentSheets().find(function (sh) { return sh.name === name; });
    if (!sheet || !(name in bases)) return { changed: [], deleted: [] };
    return diff(bases[name], sheet.code);
  }

  function accept() {
    bases = {};
    created = [];
    save();
    refresh();
  }

  function forget() {
    bases = {};
    created = [];
    save();
    refresh();
  }

  // --------------------------------------------------------------- display

  function clearDocument(out) {
    out.querySelectorAll('.ai-extra').forEach(function (el) { el.remove(); });
    out.querySelectorAll('.ai-changed').forEach(function (el) { el.classList.remove('ai-changed'); });
  }

  // Only while the result belongs to the text now (it may still be on its way).
  function showInDocument(name, marks) {
    const out = document.querySelector('.output-container');
    const E = editor();
    if (!out || !E) return;
    clearDocument(out);
    const sheet = currentSheets().find(function (sh) { return sh.name === name; });
    if (!sheet || E.resultCode() === null || E.resultCode() !== sheet.code) return;
    if (!marks.changed.length && !marks.deleted.length) return;
    const changed = new Set(marks.changed.map(function (k) { return k + 1; }));
    const blocks = Array.prototype.filter.call(out.children, function (el) {
      return el.classList.contains('formula-block') && el.dataset.lines;
    }).map(function (el) {
      const span = el.dataset.lines.split('-').map(Number);
      return { el: el, first: span[0], last: span[1] };
    });
    blocks.forEach(function (b) {
      for (let line = b.first; line <= b.last; line++) {
        if (changed.has(line)) { b.el.classList.add('ai-changed'); break; }
      }
    });
    marks.deleted.forEach(function (group) {
      const gone = document.createElement('div');
      gone.className = 'ai-extra ai-deleted tex2jax_ignore';
      gone.title = 'Deleted by the AI (Accept removes it, Undo brings it back)';
      gone.textContent = group.lines.join('\n');
      const next = blocks.find(function (b) { return b.first - 1 >= group.at; });
      if (next) out.insertBefore(gone, next.el);
      else out.appendChild(gone);
    });
  }

  function showInGutter(marks) {
    const gutter = document.getElementById('line-numbers');
    if (!gutter) return;
    const spans = gutter.children;
    Array.prototype.forEach.call(spans, function (el) {
      el.classList.remove('ai-changed', 'ai-deleted-before', 'ai-deleted-after');
    });
    marks.changed.forEach(function (k) { if (spans[k]) spans[k].classList.add('ai-changed'); });
    marks.deleted.forEach(function (group) {
      if (spans[group.at]) spans[group.at].classList.add('ai-deleted-before');
      else if (spans.length) spans[spans.length - 1].classList.add('ai-deleted-after');
    });
  }

  function showOnTabs(names) {
    document.querySelectorAll('#sheet-tabs .sheet-tab').forEach(function (tab) {
      const label = tab.firstChild ? tab.firstChild.textContent : '';
      tab.classList.toggle('has-ai-proposal', names.indexOf(label) >= 0);
    });
  }

  let bar = null;
  function showBar(names) {
    if (!bar) {
      const column = document.querySelector('.col-result');
      if (!column || !names.length) return;
      bar = document.createElement('div');
      bar.className = 'ai-proposal-bar';
      bar.id = 'ai-proposal-bar';
      bar.setAttribute('role', 'status');
      const text = document.createElement('span');
      text.className = 'ai-proposal-text';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'ai-small-btn ai-primary';
      button.id = 'ai-accept-btn';
      button.textContent = 'Accept';
      button.title = 'Keep the changes and remove the marks';
      button.addEventListener('click', accept);
      bar.appendChild(text);
      bar.appendChild(button);
      column.insertBefore(bar, column.firstChild);
    }
    bar.hidden = !names.length;
    bar.firstChild.textContent = names.length === 1
      ? 'Changes by the AI in sheet ' + names[0] + ' are marked. Undo takes them back.'
      : 'Changes by the AI in ' + names.length + ' sheets are marked. Undo takes them back.';
  }

  let queued = false;
  function refresh() {
    if (queued) return;
    queued = true;
    // after the document view and the editor have finished their own drawing
    setTimeout(function () {
      queued = false;
      const name = shownName();
      if (name === null) return;
      const marks = marksOf(name);
      showInDocument(name, marks);
      showInGutter(marks);
      const names = pending();
      showOnTabs(names);
      showBar(names);
    }, 0);
  }

  ['engipad:result-applied', 'engipad:sheet-shown', 'engipad:line-numbers', 'engipad:tabs-rendered',
   'engipad:editor-panel'].forEach(function (type) { document.addEventListener(type, refresh); });
  document.addEventListener('engipad:workbook-replaced', forget);
  document.addEventListener('input', function (e) {
    if (e.target && e.target.id === 'code-textarea') refresh();
  });
  document.addEventListener('DOMContentLoaded', refresh);

  window.EngiPadAIMarks = {
    remember: remember, rememberCreated: rememberCreated, refresh: refresh,
    accept: accept, pending: pending, marksOf: marksOf, diff: diff
  };
})();
