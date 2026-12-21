// AI assistant: the tools the AI may use (since 2.0, step 3a).
//
// Exactly three, nothing else (FEATURE_ki_assistent.txt):
//   read_workbook   all sheets, lines numbered, result or error below
//   replace_lines   replace, insert or delete lines of ONE sheet
//   create_sheet    a new sheet at the end
// After every change the AI gets the sheet back, numbered afresh and
// calculated (core/ai_view.py) -- so line numbers are always current and
// it sees its own errors. Everything it writes is ordinary EngiPad input:
// the same parser and function list as typed input. It cannot delete or
// rename sheets, open or save files, reach the network or the settings.
// The workbook only goes to the AI when it calls read_workbook (or gets a
// changed sheet back); pictures never (only their picture("name") line).
//
// window.EngiPadAITools.create(client, editor) -> {definitions, run}
//   run(name, argumentsJson, tag) -> Promise<{content, report}>
//   content: the answer for the AI; report: what the user is told
//   ({text, sheet, line} or null).
(function () {
  'use strict';

  const DEFINITIONS = [
    {
      type: 'function',
      function: {
        name: 'read_workbook',
        description: 'Read all sheets of the user\'s EngiPad workbook. Every line is numbered; below the ' +
          'last line of each statement its result (LaTeX) or its error is shown. Call this before changing anything.',
        parameters: { type: 'object', properties: {}, required: [] }
      }
    },
    {
      type: 'function',
      function: {
        name: 'replace_lines',
        description: 'Replace the lines first..last (1-based, inclusive) of one sheet by the given text. ' +
          'Insert without replacing: last = first - 1 (the text goes before line "first"); append at the end: ' +
          'first = number of lines + 1, last = number of lines. Delete: text = "". Never rewrite lines that ' +
          'stay the same: insert instead. Returns the sheet numbered afresh and calculated: check it for ' +
          'ERROR lines and fix them.',
        parameters: {
          type: 'object',
          properties: {
            sheet: { type: 'string', description: 'Name of the sheet.' },
            first: { type: 'integer', description: 'First line to replace (1-based).' },
            last: { type: 'integer', description: 'Last line to replace (inclusive); first - 1 to insert.' },
            text: { type: 'string', description: 'The new lines, separated by \\n. Empty to delete.' }
          },
          required: ['sheet', 'first', 'last', 'text']
        }
      }
    },
    {
      type: 'function',
      function: {
        name: 'create_sheet',
        description: 'Add a new sheet at the end of the workbook. Returns it calculated.',
        parameters: {
          type: 'object',
          properties: {
            name: { type: 'string', description: 'Letters, digits and _, starting with a letter or _.' },
            text: { type: 'string', description: 'The lines of the sheet, separated by \\n.' }
          },
          required: ['name', 'text']
        }
      }
    }
  ];

  function settingValue(id) {
    const el = document.getElementById(id);
    return el ? el.value : '';
  }

  // Some models send numbers as text ("3").
  function toInt(value) {
    return typeof value === 'string' && /^\s*-?\d+\s*$/.test(value) ? Number(value) : value;
  }

  function plural(n, word) {
    return n + ' ' + word + (n === 1 ? '' : 's');
  }

  function create(client, editor) {
    const marks = window.EngiPadAIMarks || null;     // static/ai_marks.js
    function evaluate(only) {
      return client.evaluate({
        sheets: editor.aiSheets(),
        shown: editor.activeSheetName() || 'S1',
        only: only || null,
        timeout: settingValue('timeout-input'),
        precision: settingValue('precision-input')
      });
    }

    async function readWorkbook() {
      const sheets = editor.aiSheets();
      return {
        content: await evaluate(null),
        report: { text: 'Read the workbook (' + plural(sheets.length, 'sheet') + ').', sheet: null, line: null }
      };
    }

    function badLines(lines) {
      return lines.some(function (l) { return /^\s*##/.test(l); })
        ? 'Lines must not start with "##" (that would start a new sheet). Use create_sheet for a new sheet.'
        : '';
    }

    async function replaceLines(args, tag) {
      const sheet = editor.aiSheets().find(function (sh) { return sh.name === args.sheet; });
      if (!sheet) {
        return { content: 'Error: there is no sheet "' + args.sheet + '". Sheets: ' +
          editor.aiSheets().map(function (sh) { return sh.name; }).join(', ') + '.', report: null };
      }
      const lines = sheet.code.split('\n');
      const first = toInt(args.first), last = toInt(args.last);
      const text = typeof args.text === 'string' ? args.text.replace(/\r\n?/g, '\n') : null;
      if (!Number.isInteger(first) || !Number.isInteger(last) || text === null ||
          first < 1 || first > lines.length + 1 || last < first - 1 || last > lines.length) {
        return { content: 'Error: the sheet "' + sheet.name + '" has ' + plural(lines.length, 'line') +
          '; first must be 1..' + (lines.length + 1) + ' and last first-1..' + lines.length + '.', report: null };
      }
      const added = text === '' ? [] : text.split('\n');
      const problem = badLines(added);
      if (problem) return { content: 'Error: ' + problem, report: null };
      const removed = last - first + 1;
      let next = lines.slice(0, first - 1).concat(added, lines.slice(last));
      if (next.length === 0) next = [''];
      if (marks) marks.remember(sheet.name, sheet.code);      // the base of the proposal (step 3b)
      const error = editor.aiSetSheetCode(sheet.name, next.join('\n'), tag);
      if (error) return { content: 'Error: ' + error, report: null };
      if (marks) marks.refresh();

      let what;
      if (removed === 0) what = plural(added.length, 'line') + ' inserted at line ' + first;
      else if (added.length === 0) what = (removed === 1 ? 'line ' + first : 'lines ' + first + '\u2013' + last) + ' deleted';
      else what = (removed === 1 ? 'line ' + first : 'lines ' + first + '\u2013' + last) + ' replaced' +
        (added.length !== removed ? ' by ' + plural(added.length, 'line') : '');
      return {
        content: await evaluate(sheet.name),
        report: { text: 'Sheet ' + sheet.name + ': ' + what + '.', sheet: sheet.name, line: first }
      };
    }

    async function createSheet(args, tag) {
      const text = typeof args.text === 'string' ? args.text.replace(/\r\n?/g, '\n') : '';
      const problem = badLines(text.split('\n'));
      if (problem) return { content: 'Error: ' + problem, report: null };
      const error = editor.aiAddSheet(args.name, text, tag);
      if (error) return { content: 'Error: ' + error, report: null };
      if (marks) { marks.rememberCreated(args.name); marks.refresh(); }
      return {
        content: await evaluate(args.name),
        report: { text: 'New sheet ' + args.name + ' (' + plural(text.split('\n').length, 'line') + ').',
          sheet: args.name, line: 1 }
      };
    }

    async function run(name, argumentsJson, tag) {
      let args;
      try { args = argumentsJson ? JSON.parse(argumentsJson) : {}; } catch (e) { args = null; }
      if (!args || typeof args !== 'object') {
        return { content: 'Error: the arguments are not valid JSON.', report: null };
      }
      try {
        if (name === 'read_workbook') return await readWorkbook();
        if (name === 'replace_lines') return await replaceLines(args, tag);
        if (name === 'create_sheet') return await createSheet(args, tag);
        return { content: 'Error: there is no tool "' + name + '".', report: null };
      } catch (e) {
        if (e && e.name === 'AbortError') throw e;
        return { content: 'Error: ' + (e && e.message ? e.message : String(e)), report: null };
      }
    }

    return { definitions: DEFINITIONS, run: run };
  }

  window.EngiPadAITools = { definitions: DEFINITIONS, create: create };
})();
