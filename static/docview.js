// EngiPad document view (since 1.5.0).
//
// With the text editor folded away (panel button, static/editor.js) one
// writes in the result itself: a click or the arrow keys open a statement
// as a text field, all other lines show their formulas. Decided with the
// user (FEATURE_dokumentansicht.txt): no grey formula below the field, no
// arrow buttons, no line numbers; comments and empty lines are a small
// mark at the margin (one for a run).
//
// There is still ONE text: the field writes every keystroke through into
// the editor's textarea (input events as if typed there), so undo/redo,
// backup, saving, sheets, export and Calculate work unchanged. Leaving a
// changed statement calculates (also with "Live update" off: the document
// would never show a result otherwise); until the result is there its old
// formula stays, faded. Only changed blocks are typeset again (editor.js).
//
// Which lines a formula belongs to comes with the result: data-lines on
// each block (core/engine.py). Lines without a block are comments, empty
// lines without a spacer, or statements not calculated yet. The mapping is
// only used while the result belongs to the text (EngiPadEditor.resultCode).
(function () {
  const E = window.EngiPadEditor;
  const ta = document.getElementById('code-textarea');
  // a page without the panel button only has the text editor, unless it
  // says that there is only the document (option documentOnly, the exam)
  if (!E || !ta || !(E.documentOnly || document.getElementById('panel-toggle-btn'))) return;

  const box = function () { return document.querySelector('.output-container'); };

  let units = null;        // [{start, end, block, stale}] lines [start, end), from 0
  const hiddenGone = [];   // formulas of deleted lines: hidden until the result is there
  let act = null;          // the open statement {start, end}, also while units are unknown
  let opened = '';         // its text when it was opened
  let base = '';           // its text in the last calculation (opened, or what was typed until then)
  let reopenLine = null;   // open this line once the result belongs to the text again

  const wrap = document.createElement('div');
  wrap.className = 'dv-extra dv-active';
  const field = document.createElement('textarea');
  field.className = 'dv-field';
  field.spellcheck = false;
  field.setAttribute('aria-label', 'Line being edited');
  wrap.appendChild(field);

  function on() { return !E.editorPanelIsOpen(); }
  function lines() { return ta.value.split('\n'); }
  function lineCount() { return lines().length; }
  function textOf(u) { return lines().slice(u.start, u.end).join('\n'); }
  function unitAt(line) {
    if (!units) return -1;
    line = Math.max(0, Math.min(line, lineCount() - 1));
    return units.findIndex(function (u) { return line >= u.start && line < u.end; });
  }
  function offsetOf(line) {
    const ls = lines();
    let pos = 0;
    for (let k = 0; k < line && k < ls.length; k++) pos += ls[k].length + 1;
    return pos;
  }

  // --- the result belongs to the text? Then lines <-> formulas from it.
  // The open statement may have been typed in since the calculation: it
  // counts with the text that was calculated.
  function textAsCalculated() {
    if (!act) return ta.value;
    const ls = lines();
    ls.splice(act.start, act.end - act.start, ...base.split('\n'));
    return ls.join('\n');
  }
  function buildUnits() {
    const code = textAsCalculated();
    const n = code.split('\n').length;
    const starts = new Map();
    const out = box();
    if (out) {
      Array.prototype.forEach.call(out.children, function (el) {
        if (!el.classList.contains('formula-block') || !el.dataset.lines) return;
        const pair = el.dataset.lines.split('-').map(Number);
        starts.set(pair[0] - 1, { end: pair[1], block: el });
      });
    }
    const list = [];
    for (let i = 0; i < n;) {
      const hit = starts.get(i);
      if (hit && hit.end > i) { list.push({ start: i, end: hit.end, block: hit.block }); i = hit.end; }
      else { list.push({ start: i, end: i + 1, block: null }); i++; }
    }
    if (act) {                               // the open one: its text now
      const k = list.findIndex(function (u) { return u.start === act.start; });
      const now = field.value.split('\n').length;
      const delta = now - base.split('\n').length;
      if (k >= 0) {
        list[k].end = list[k].start + now;
        for (let j = k + 1; j < list.length; j++) { list[j].start += delta; list[j].end += delta; }
      }
    }
    return list;
  }
  function inStep() {
    const code = E.resultCode();
    return code !== null && code === textAsCalculated();
  }

  // --- calculating
  let asked = null;
  function calc() {
    asked = ta.value;
    base = field.value;            // only counts while a statement is open
    E.runLiveUpdate();
  }

  // --- drawing: marks, pending lines, the field; the formulas stay where they are
  function kindOf(u) {
    const t = textOf(u).trim();
    if (u.block) return 'formula';
    if (t === '' || t.startsWith('#')) return 'quiet';
    return 'pending';
  }
  function isSpacer(u) {
    return !!(u && u.block && u.block.isConnected && !(act && u.start === act.start) &&
              u.block.querySelector(':scope > div[style*="height"]'));
  }
  function extra(cls, unit, text) {
    const el = document.createElement('div');
    el.className = 'dv-extra ' + cls;
    el.dvUnit = unit;
    if (text !== undefined) el.textContent = text;
    return el;
  }
  function decorate() {
    const out = box();
    if (!out) return;
    out.querySelectorAll('.dv-extra').forEach(function (el) { if (el !== wrap) el.remove(); });
    out.querySelectorAll('.dv-hidden, .dv-stale, .dv-quiet').forEach(function (el) {
      el.classList.remove('dv-hidden', 'dv-stale', 'dv-quiet');
    });
    out.classList.toggle('dv-on', on());
    if (!on()) { if (wrap.parentNode) wrap.remove(); return; }

    if (ta.value === '' && !act) {          // nothing written yet
      out.appendChild(extra('dv-start', null, E.startText));
      return;
    }
    if (!units) return;                     // waiting for the result

    // place each element before the formula of the next statement that has one
    function before(i) {
      for (let j = i + 1; j < units.length; j++) {
        if (units[j].block && units[j].block.isConnected) return units[j].block;
      }
      return null;
    }
    for (let i = 0; i < units.length; i++) {
      const u = units[i];
      const block = u.block && u.block.isConnected ? u.block : null;
      if (act && u.start === act.start) {
        if (block) { block.classList.add('dv-hidden'); out.insertBefore(wrap, block); }
        else out.insertBefore(wrap, before(i));
        continue;
      }
      const kind = block ? 'formula' : kindOf(u);
      if (block) {
        if (u.stale) block.classList.add('dv-stale');
        if (isSpacer(u)) block.classList.add('dv-quiet');
        continue;
      }
      if (kind === 'pending') { out.insertBefore(extra('dv-pending', u, textOf(u)), before(i)); continue; }
      // a run of comments / empty lines without a block: one mark -- none
      // if an empty line (a spacer with its own mark) is right next to it
      let j = i;
      while (j + 1 < units.length && !units[j + 1].block && kindOf(units[j + 1]) === 'quiet' &&
             !(act && units[j + 1].start === act.start)) j++;
      if (!isSpacer(units[i - 1]) && !isSpacer(units[j + 1])) out.insertBefore(extra('dv-mark', u), before(j));
      i = j;
    }
    hiddenGone.forEach(function (b) { if (b.isConnected) b.classList.add('dv-hidden'); });
  }

  // --- opening and leaving a statement
  function open(i, where, col) {
    if (!units || i < 0) return;
    const u = units[i];
    reopenLine = null;                         // opened by hand: nothing left to reopen
    act = { start: u.start, end: u.end };
    opened = base = field.value = textOf(u);
    size();
    decorate();
    field.focus();
    const ls = field.value.split('\n');
    const line = where === 'last' ? ls.length - 1 : 0;
    let pos = 0;
    for (let k = 0; k < line; k++) pos += ls[k].length + 1;
    if (where === 'end') pos = field.value.length;
    else pos += Math.min(col || 0, ls[line].length);
    field.setSelectionRange(pos, pos);
    wrap.scrollIntoView({ block: 'nearest' });
  }
  function leave(keepDrawing) {
    if (!act) return null;
    const left = { start: act.start, end: act.end, changed: field.value !== opened };
    const k = unitAt(act.start);
    if (left.changed && k >= 0) units[k].stale = true;
    act = null;
    if (wrap.parentNode) wrap.remove();
    if (left.changed) calc();
    if (!keepDrawing) decorate();
    return left;
  }
  function size() { field.rows = Math.max(1, field.value.split('\n').length); }

  // Write the field into the textarea, like typing there (history, backup).
  function writeThrough(type) {
    if (!act) return;
    const start = offsetOf(act.start);
    const end = start + lines().slice(act.start, act.end).join('\n').length;
    ta.dispatchEvent(new InputEvent('beforeinput', { bubbles: true, inputType: type || 'insertText' }));
    ta.setRangeText(field.value, start, end, 'preserve');
    const now = field.value.split('\n').length;
    shift(act.end, now - (act.end - act.start));
    act.end = act.start + now;
    const k = unitAt(act.start);
    if (k >= 0) units[k].end = act.end;
    ta.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: type || 'insertText' }));
  }
  // lines from `from` on move by `delta` (units of the text below)
  function shift(from, delta) {
    if (!units || !delta) return;
    units.forEach(function (u) {
      if (u.start >= from) { u.start += delta; u.end += delta; }
    });
  }
  // insert/remove whole lines of the text, as one typed step
  function spliceLines(at, remove, add, type) {
    const ls = lines();
    const start = offsetOf(at);
    let end = start, text = add.join('\n');
    if (remove) end = start + ls.slice(at, at + remove).join('\n').length + (at + remove < ls.length ? 1 : 0);
    if (add.length && at < ls.length && !remove) text += '\n';
    if (remove && !add.length && at + remove >= ls.length && at > 0) { end = start + ls.slice(at).join('\n').length; }
    ta.dispatchEvent(new InputEvent('beforeinput', { bubbles: true, inputType: type }));
    if (remove && !add.length && at + remove >= ls.length && at > 0) ta.setRangeText('', start - 1, end, 'preserve');
    else if (at >= ls.length) ta.setRangeText('\n' + text, ta.value.length, ta.value.length, 'preserve');
    else ta.setRangeText(text, start, end, 'preserve');
    ta.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: type }));
  }

  function caret() {
    const v = field.value, p = field.selectionStart;
    const before = v.slice(0, p);
    return { line: before.split('\n').length - 1, lines: v.split('\n').length,
             col: p - (before.lastIndexOf('\n') + 1) };
  }
  function go(step, col) {
    const left = leave(true);
    const target = step < 0 ? left.start - 1 : left.end;
    if (target < 0 || target >= lineCount()) { open(unitAt(left.start), step < 0 ? 'first' : 'last', col); return; }
    open(unitAt(target), step < 0 ? 'last' : 'first', col);
  }
  function depth(s) {
    let d = 0;
    for (const c of s) { if (c === '(' || c === '[') d++; else if (c === ')' || c === ']') d--; }
    return d;
  }

  field.addEventListener('beforeinput', function (e) {
    if (e.inputType === 'historyUndo' || e.inputType === 'historyRedo') {
      e.preventDefault();
      undoRedo(e.inputType === 'historyUndo');
    }
  });
  field.addEventListener('input', function (e) { size(); writeThrough(e.inputType); });

  field.addEventListener('keydown', function (e) {
    if (e.isComposing) return;
    const c = caret(), plain = field.selectionStart === field.selectionEnd && !e.shiftKey;
    const key = (e.key || '').toLowerCase();
    if ((e.ctrlKey || e.metaKey) && !e.altKey && (key === 'z' || key === 'y')) {
      e.preventDefault();
      undoRedo(key === 'z' && !e.shiftKey);
    } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      leave();
      calc();
    } else if (e.key === 'ArrowUp' && plain && c.line === 0 && !e.altKey) {
      e.preventDefault();
      go(-1, c.col);
    } else if (e.key === 'ArrowDown' && plain && c.line === c.lines - 1 && !e.altKey) {
      e.preventDefault();
      go(1, c.col);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      leave();
    } else if (e.key === 'Enter' && !e.shiftKey && !e.altKey) {
      const before = field.value.slice(0, field.selectionStart);
      if (depth(before) > 0 || /\\\s*$/.test(before)) return;      // continues the statement
      e.preventDefault();
      const after = field.value.slice(field.selectionEnd);
      field.value = before;
      writeThrough('insertText');
      const left = leave(true);
      const at = left.end;
      spliceLines(at, 0, after.split('\n'), 'insertLineBreak');
      shift(at, after.split('\n').length);
      units.splice(unitAt(left.start) + 1, 0, { start: at, end: at + after.split('\n').length, block: null });
      calc();                                   // with the new line
      open(unitAt(at), 'first', 0);
    } else if ((e.key === 'Backspace' || e.key === 'Delete') && field.value === '' && lineCount() > 1) {
      e.preventDefault();
      const k = unitAt(act.start);
      const at = act.start, count = act.end - act.start;
      act = null;
      if (wrap.parentNode) wrap.remove();
      spliceLines(at, count, [], 'deleteContentBackward');
      const gone = units.splice(k, 1)[0];
      shift(at + count, -count);
      if (gone.block) { gone.block.classList.add('dv-hidden'); hiddenGone.push(gone.block); }
      calc();
      if (e.key === 'Backspace') open(unitAt(at - 1), 'end');
      else open(unitAt(Math.min(at, lineCount() - 1)), 'first', 0);
    }
  });
  // Undo/redo work on the whole text (editor.js); the field closes for it
  // and opens again at the same line once the result is there.
  function undoRedo(undo) {
    const line = act ? act.start : null;
    leave(true);
    const before = ta.value;
    if (undo) E.undo(); else E.redo();
    if (line === null) return;
    // nothing to undo or redo: the field stays open at once, no new result
    // will come for it (the line stayed invisible, 22.12.2026)
    if (ta.value === before && units) {
      open(unitAt(line), 'end');
    } else {
      reopenLine = line;
      decorate();
    }
  }

  // --- the editor tells: another text (sheet, undo, open), a new result, panel
  document.addEventListener('engipad:sheet-shown', function () {
    if (!on()) return;
    if (act) { reopenLine = act.start; act = null; if (wrap.parentNode) wrap.remove(); }
    units = null;
    calc();
    decorate();
  });
  document.addEventListener('engipad:result-applied', function () {
    if (!on()) { decorate(); return; }
    hiddenGone.length = 0;
    if (inStep()) {
      units = buildUnits();
      if (reopenLine !== null && !act) {
        const line = reopenLine;
        reopenLine = null;
        decorate();
        open(unitAt(line), 'end');
        return;
      }
    } else if (textAsCalculated() !== asked) {
      // another text than the last one sent (undo, a sheet, Calculate): the
      // lines are not known until its own result is there
      units = act ? units : null;
      calc();
    } else {
      // calculated for this very text, only it came back differently: the
      // lines are as good as they get -- never keep the old ones, their
      // formulas are gone (lines shown twice, clicks without effect)
      units = buildUnits();
    }
    decorate();
    if (act && document.activeElement !== field) {       // the whole box was replaced
      const a = field.selectionStart, b = field.selectionEnd;
      field.focus();
      field.setSelectionRange(a, b);
    }
  });
  document.addEventListener('engipad:editor-panel', function (e) {
    if (e.detail.open) {                       // back to the text editor, same line
      const line = act ? act.start : null;
      leave(true);
      decorate();
      if (line !== null) {
        const pos = offsetOf(line);
        ta.setSelectionRange(pos, pos);
      }
    } else {                                   // into the document, at the editor's line
      const line = ta.value.slice(0, ta.selectionStart).split('\n').length - 1;
      if (inStep()) { units = buildUnits(); decorate(); open(unitAt(line), 'end'); }
      else { units = null; reopenLine = line; calc(); decorate(); }
    }
  });

  // --- clicks: open the statement (document view) or put the editor's cursor there
  document.addEventListener('mousedown', function (e) {
    const out = box();
    const inBox = out && out.contains(e.target);
    if (!inBox) {
      if (act && !e.target.closest('.app-header, .dv-active')) leave();
      return;
    }
    const target = e.target.closest('.formula-block[data-lines], .dv-mark, .dv-pending, .dv-start');
    if (!target || target.closest('.dv-active')) return;
    if (!on()) {                               // text editor open: cursor to the line
      if (!target.dataset.lines) return;
      const line = Number(target.dataset.lines.split('-')[0]) - 1;
      e.preventDefault();
      const pos = offsetOf(line);
      ta.focus();
      ta.setSelectionRange(pos, pos + (lines()[line] || '').length);
      return;
    }
    e.preventDefault();
    if (target.classList.contains('dv-start')) {
      units = [{ start: 0, end: 1, block: null }];
      open(0, 'end');
      return;
    }
    if (!units) {                              // waiting for the result: open it then
      if (target.dataset.lines) reopenLine = Number(target.dataset.lines.split('-')[0]) - 1;
      return;
    }
    const unit = target.dvUnit || units.find(function (u) { return u.block === target; });
    leave(true);
    const i = units.indexOf(unit);
    if (i >= 0) { open(i, 'end'); return; }
    // a formula the lines do not know: must not happen, but a visible line
    // always opens -- as soon as a new result has sorted it out
    reopenLine = target.dataset.lines ? Number(target.dataset.lines.split('-')[0]) - 1 : null;
    units = null;
    calc();
    decorate();
  });

  // --- inserting (symbol, function, picture): into the open field; with
  // nothing open into a new line at the end
  function insert(snippet, back) {
    if (!act) {
      if (!units) units = inStep() ? buildUnits() : [];
      const n = lineCount();
      if (ta.value === '') { units = [{ start: 0, end: 1, block: null }]; open(0, 'end'); }
      else {
        spliceLines(n, 0, [''], 'insertLineBreak');
        units.push({ start: n, end: n + 1, block: null });
        open(units.length - 1, 'end');
      }
    }
    field.focus();
    field.setRangeText(snippet, field.selectionStart, field.selectionEnd, 'end');
    field.selectionStart = field.selectionEnd = field.selectionEnd - back;
    size();
    writeThrough('insertText');
  }

  window.EngiPadDocView = {
    insert: insert,
    isOpen: function () { return !!act; },
    close: function () { leave(); },         // like a click next to the document
  };

  // the first page: the result and the text belong together if the page brought both
  if (on()) {
    if (inStep()) units = buildUnits();
    else if (ta.value.trim() !== '') { units = null; calc(); }
    decorate();
  }
})();
