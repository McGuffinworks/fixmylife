// The phone page's touch rules and call listener, run on their own:  node tests/phone_logic.js
const fs = require('fs'), assert = require('assert');
const page = fs.readFileSync(__dirname + '/../phone/phone.html', 'utf8');
const block = page.split('// <logic>')[1].split('// </logic>')[0];
const {pressEnd, newVad, vadStep} = new Function(block + '; return {pressEnd, newVad, vadStep};')();

assert.strictEqual(pressEnd(150, false), 'tap');
assert.strictEqual(pressEnd(900, false), 'send');
assert.strictEqual(pressEnd(900, true), 'cancel');

// levels: [loudness, milliseconds]. -> when and what the listener decided
function run(parts, pause = 3500) {
  const v = newVad(0); let t = 0;
  for (const [level, ms] of parts) for (let i = 0; i < ms; i += 100) {
    t += 100;
    const r = vadStep(v, typeof level === 'function' ? level(i) : level, t, pause);
    if (r === 'send' || r === 'again') return [r, t];
  }
  return ['open', t];
}
assert.deepStrictEqual(run([[1, 40000]]), ['again', 30100], 'silence is never sent');
assert.deepStrictEqual(run([[1, 1000], [25, 200], [1, 8000]])[0], 'open', 'a door bang is not speech');
let [what, at] = run([[1, 1000], [20, 2000], [1, 6000]]);
assert.ok(what === 'send' && at > 6400 && at < 6900, 'sends one pause after talking: ' + at);
assert.strictEqual(run([[1, 500], [20, 1500], [1, 2000], [20, 1500], [1, 1000]])[0], 'open', 'a short think does not send');
assert.strictEqual(run([[1, 500], [20, 1500], [1, 2000]], 1500)[0], 'send', 'a shorter pause setting sends sooner');
assert.strictEqual(run([[18, 2000], [1, 5000]])[0], 'send', 'talking from the first moment still counts');
assert.strictEqual(run([[8, 40000]])[0], 'again', 'a steady fan is not speech');
assert.strictEqual(run([[8, 2000], [30, 2000], [8, 6000]])[0], 'send', 'speech over a fan');
console.log('phone logic: OK');
