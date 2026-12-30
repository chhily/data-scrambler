// Core logic: CSV parsing, column detection, scrambling. No dependencies.
(function (root) {
  const rand = n => { const a = new Uint32Array(1); crypto.getRandomValues(a); return a[0] % n; };
  const pick = list => list[rand(list.length)];
  const FIRST = ['Dara', 'Sophea', 'Vibol', 'Bopha', 'Rithy', 'Sreyneang', 'Visal', 'Chanthou', 'Piseth', 'Malis', 'Kosal', 'Theary'];
  const LAST = ['Sok', 'Chan', 'Kim', 'Chea', 'Ly', 'Heng', 'Meas', 'Keo', 'Nhem', 'Pich', 'Seng', 'Touch'];
  const PLACES = ['Phnom Penh', 'Siem Reap', 'Battambang', 'Kampot', 'Takeo', 'Kandal', 'Kratie', 'Pursat'];

  function parseCSV(text) {
    text = text.replace(/^\uFEFF/, '');
    const head = text.split(/\r?\n/, 1)[0];
    const delim = [',', '\t', ';'].sort((a, b) => head.split(b).length - head.split(a).length)[0];
    const rows = [];
    let row = [], cell = '', quoted = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (quoted) {
        if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
        else if (c === '"') quoted = false;
        else cell += c;
      } else if (c === '"' && cell === '') quoted = true;
      else if (c === delim) { row.push(cell); cell = ''; }
      else if (c === '\n' || c === '\r') {
        if (c === '\r' && text[i + 1] === '\n') i++;
        row.push(cell); rows.push(row); row = []; cell = '';
      } else cell += c;
    }
    if (quoted) throw new Error('A quoted value is never closed.');
    if (cell !== '' || row.length) { row.push(cell); rows.push(row); }
    const data = rows.filter(r => r.some(v => v.trim() !== ''));
    if (data.length < 2) throw new Error('Need a header row and at least one data row.');
    const headers = data.shift();
    if (data.some(r => r.length > headers.length)) throw new Error('Some rows have more values than there are column names.');
    return { headers, rows: data.map(r => headers.map((_, i) => r[i] ?? '')) };
  }

  function toCSV(headers, rows) {
    const esc = v => {
      // Stop spreadsheet apps from running a cell as a formula.
      if (/^[=@\t\r]/.test(v) || /^[+-](?![\d\s().,-]*$)/.test(v)) v = "'" + v;
      return /[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
    };
    return [headers, ...rows].map(r => r.map(esc).join(',')).join('\r\n');
  }

  const TYPES = {
    email: 'Email', phone: 'Phone', name: 'Name', id: 'ID / account', date: 'Date',
    money: 'Money', number: 'Number', address: 'Address', category: 'Category', text: 'Text'
  };
  const SUGGEST = {
    email: 'fake', phone: 'fake', name: 'fake', id: 'fake', date: 'jitter', money: 'jitter',
    number: 'jitter', address: 'fake', category: 'keep', text: 'redact'
  };
  const METHODS = {
    fake: 'Replace with fake', mask: 'Mask', shuffle: 'Shuffle rows', jitter: 'Nudge value',
    redact: 'Redact', remove: 'Remove column', keep: 'Keep as is'
  };

  const isNumber = v => /^-?[$€£៛]?\s?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?$/.test(v);
  const isDate = v => /^(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})$/.test(v);
  const isPhone = v => /^\+?[\d\s().-]+$/.test(v) && /^(\+|0|\()/.test(v) && v.replace(/\D/g, '').length >= 8;
  const isEmail = v => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v);

  function detect(header, values) {
    const vals = values.map(v => v.trim()).filter(Boolean);
    const most = test => vals.length > 0 && vals.filter(test).length / vals.length >= 0.8;
    // Split camelCase and snake_case so "firstName" and "first_name" match the same words.
    const h = ' ' + header.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ').trim() + ' ';
    const has = words => new RegExp(' (' + words + ') ').test(h);
    if (most(isEmail) || has('e ?mail')) return 'email';
    if (has('phone|mobile|tel|telephone|contact|លេខទូរស័ព្ទ')) return 'phone';
    if (has('id|uuid|passport|nid|ssn|account|acc|iban|card|code|no|number')) return 'id';
    if (has('dob|birthday|date') || most(isDate)) return 'date';
    if (has('salary|price|amount|balance|income|wage|cost|total|pay')) return 'money';
    if (has('(product|company|item|file) name')) return 'text';
    if (has('name|fullname|firstname|lastname|surname|customer|employee|ឈ្មោះ')) return 'name';
    if (has('address|city|province|street|village|location|អាសយដ្ឋាន')) return 'address';
    if (most(isPhone)) return 'phone';
    if (most(v => /^0\d+$/.test(v))) return 'id';
    if (most(isNumber)) return 'number';
    if (vals.length >= 5 && new Set(vals).size <= Math.min(10, vals.length / 2)) return 'category';
    return 'text';
  }

  // Keeps the shape of a value: digits stay digits, letters stay letters.
  const reshape = (v, keepDigits = 0) => {
    let seen = 0;
    return v.replace(/[0-9A-Za-z]/g, c => {
      if (/\d/.test(c)) return seen++ < keepDigits ? c : String(rand(10));
      return String.fromCharCode((c <= 'Z' ? 65 : 97) + rand(26));
    });
  };

  function fake(type, v, header) {
    if (type === 'email') return (pick(FIRST) + '.' + pick(LAST)).toLowerCase() + rand(10000) + '@example.com';
    if (type === 'phone') return reshape(v, v.startsWith('+') ? 5 : 3);
    if (type === 'name') {
      if (/first/i.test(header)) return pick(FIRST);
      if (/last|surname|family/i.test(header)) return pick(LAST);
      return pick(LAST) + ' ' + pick(FIRST);
    }
    if (type === 'address') return pick(PLACES);
    const out = reshape(v);
    return out === v && !/[0-9A-Za-z]/.test(v) ? '[redacted]' : out;
  }

  function mask(type, v) {
    if (type === 'email' && v.includes('@')) return v[0] + '***' + v.slice(v.lastIndexOf('@'));
    const chars = Array.from(v);
    const show = chars.length > 6 ? 3 : chars.length > 3 ? 1 : 0;
    return chars.map((c, i) => (i < show || c === ' ' || c === '-' ? c : '*')).join('');
  }

  function jitter(v) {
    let m = v.match(/^(\d{4})([-/])(\d{1,2})[-/](\d{1,2})$/), dmy = false;
    if (!m) {
      const d = v.match(/^(\d{1,2})([-/])(\d{1,2})[-/](\d{4})$/);
      // Day-first unless the second part can only be a day.
      if (d) { dmy = +d[3] > 12 ? 'mdy' : 'dmy'; m = [v, d[4], d[2], dmy === 'mdy' ? d[1] : d[3], dmy === 'mdy' ? d[3] : d[1]]; }
    }
    if (m) {
      const date = new Date(Date.UTC(+m[1], m[3] - 1, +m[4] + (rand(2) ? 1 : -1) * (1 + rand(30))));
      const y = date.getUTCFullYear(), mo = String(date.getUTCMonth() + 1).padStart(2, '0'), d = String(date.getUTCDate()).padStart(2, '0');
      if (!dmy) return [y, mo, d].join(m[2]);
      return (dmy === 'dmy' ? [d, mo, y] : [mo, d, y]).join(m[2]);
    }
    if (!isNumber(v)) return '[redacted]';
    const raw = v.match(/[\d,]+(\.\d+)?/)[0];
    const decimals = (raw.split('.')[1] || '').length;
    const n = +raw.replace(/,/g, '') * (0.9 + rand(2001) / 10000);
    let out = n.toFixed(decimals);
    if (raw.includes(',')) out = (+out).toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    return v.replace(raw, out);
  }

  // plan: [{type, method}] in column order.
  function scramble(data, plan) {
    const columns = data.headers.map((header, i) => {
      const { type, method } = plan[i];
      const values = data.rows.map(r => r[i]);
      if (method === 'keep') return values;
      if (method === 'shuffle') {
        const s = values.slice();
        for (let j = s.length - 1; j > 0; j--) { const k = rand(j + 1); [s[j], s[k]] = [s[k], s[j]]; }
        return s;
      }
      const seen = new Map(); // same input, same output, so links between rows survive
      return values.map(v => {
        const t = v.trim();
        if (t === '' || method === 'remove') return '';
        if (method === 'redact') return '[redacted]';
        if (!seen.has(t)) seen.set(t, method === 'mask' ? mask(type, t) : method === 'jitter' ? jitter(t) : fake(type, t, header));
        return seen.get(t);
      });
    });
    const kept = data.headers.map((_, i) => i).filter(i => plan[i].method !== 'remove');
    return {
      headers: kept.map(i => data.headers[i]),
      rows: data.rows.map((_, r) => kept.map(i => columns[i][r])),
      kept
    };
  }

  const api = { parseCSV, toCSV, detect, scramble, TYPES, SUGGEST, METHODS };
  if (typeof module !== 'undefined') module.exports = api;
  else root.Scrambler = api;
})(this);
