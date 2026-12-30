const assert = require('assert');
const S = require('./scrambler.js');

const d = S.parseCSV('id,firstName,email,phone,dob,salary,team,note\n' +
  [1, 2, 3, 4, 5, 6].map(i => `E00${i},Dara,a${i}@x.test,012 345 67${i},1990-01-1${i},"1,20${i}",IT,"hi, ""there"" ${i}"`).join('\n'));
const types = d.headers.map((h, i) => S.detect(h, d.rows.map(r => r[i])));
assert.deepStrictEqual(types, ['id', 'name', 'email', 'phone', 'date', 'money', 'category', 'text']);
assert.strictEqual(d.rows[0][7], 'hi, "there" 1');

const out = S.scramble(d, types.map(type => ({ type, method: S.SUGGEST[type] })));
const r = out.rows[0];
assert.match(r[0], /^[A-Z]\d{3}$/);
assert.match(r[2], /@example\.com$/);
assert.match(r[3], /^012 \d{3} \d{3}$/);
assert.match(r[4], /^\d{4}-\d{2}-\d{2}$/);
assert.match(r[5], /^1,\d{3}$/);
assert.strictEqual(r[6], 'IT');
assert.strictEqual(r[7], '[redacted]');
assert.strictEqual(new Set(out.rows.map(x => x[1])).size, 1);

const gone = S.scramble(d, types.map((type, i) => ({ type, method: i ? 'keep' : 'remove' })));
assert.strictEqual(gone.headers.length, 7);
assert.strictEqual(S.toCSV(['a'], [['=1+1'], ['+855 12 345'], ['x,y']]), 'a\r\n\'=1+1\r\n+855 12 345\r\n"x,y"');
assert.throws(() => S.parseCSV('a,b'));
console.log('All tests passed');
