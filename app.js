(function () {
  const S = window.Scrambler;
  const $ = id => document.getElementById(id);
  let data, plan, result;

  const el = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  };
  const row = (tag, cells) => {
    const tr = el('tr');
    cells.forEach(c => tr.appendChild(c instanceof Node ? c : el(tag, c)));
    return tr;
  };
  const select = (label, options, value, onChange) => {
    const s = el('select');
    s.setAttribute('aria-label', label);
    Object.entries(options).forEach(([k, v]) => s.add(new Option(v, k)));
    s.value = value;
    s.onchange = () => onChange(s.value);
    const td = el('td');
    td.appendChild(s);
    return td;
  };

  function load(text) {
    try {
      data = S.parseCSV(text);
    } catch (e) {
      $('msg').textContent = e.message;
      data = null;
      $('colSec').classList.add('hidden');
      $('prevSec').classList.add('hidden');
      return;
    }
    plan = data.headers.map((h, i) => {
      const type = S.detect(h, data.rows.map(r => r[i]));
      return { type, method: S.SUGGEST[type] };
    });
    $('msg').textContent = `Loaded ${data.rows.length} rows, ${data.headers.length} columns.`;
    $('colSec').classList.remove('hidden');
    $('prevSec').classList.remove('hidden');
    renderColumns();
    run();
  }

  function renderColumns() {
    const t = $('cols');
    t.replaceChildren(row('th', ['Column', 'Example', 'Detected as', 'Method']));
    data.headers.forEach((h, i) => {
      t.appendChild(row('td', [
        h,
        data.rows.find(r => r[i])?.[i] ?? '',
        select('Type of ' + h, S.TYPES, plan[i].type, v => { plan[i] = { type: v, method: S.SUGGEST[v] }; renderColumns(); run(); }),
        select('Method for ' + h, S.METHODS, plan[i].method, v => { plan[i].method = v; run(); })
      ]));
    });
  }

  function run() {
    result = S.scramble(data, plan);
    renderPreview();
  }

  function renderPreview() {
    const t = $('preview'), original = $('orig').checked;
    const headers = original ? data.headers : result.headers;
    const rows = (original ? data.rows : result.rows).slice(0, 10);
    t.replaceChildren(row('th', headers));
    rows.forEach((r, n) => t.appendChild(row('td', r.map((v, c) =>
      el('td', v, !original && v !== data.rows[n][result.kept[c]] ? 'changed' : '')))));
  }

  $('file').onchange = async e => { const f = e.target.files[0]; if (f) load(await f.text()); };
  $('load').onclick = () => load($('paste').value);
  $('sample').onclick = () => load([
    'id,full_name,email,phone,dob,salary,department',
    'E001,Sok Dara,dara@company.test,012 345 678,1995-03-14,850,Sales',
    'E002,Chan Bopha,bopha@company.test,096 111 2233,1990-11-02,1200,IT',
    'E003,Kim Visal,visal@company.test,017 555 010,1988-07-21,990,Sales',
    'E004,Ly Malis,malis@company.test,010 222 333,1999-01-30,720,IT',
    'E005,Heng Rithy,rithy@company.test,078 909 090,1993-09-09,1050,Sales'
  ].join('\n'));
  $('orig').onchange = renderPreview;
  $('again').onclick = run;
  $('download').onclick = () => {
    const a = el('a');
    a.href = URL.createObjectURL(new Blob(['\uFEFF' + S.toCSV(result.headers, result.rows)], { type: 'text/csv;charset=utf-8' }));
    a.download = 'scrambled.csv';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
})();
