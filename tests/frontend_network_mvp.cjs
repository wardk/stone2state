// Execute the standalone viewer against real exported data, using a minimal
// DOM/canvas harness. Checks JavaScript behavior, not visual browser layout.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const directory = path.resolve(process.argv[2] || 'output/network_mvp');
const html = fs.readFileSync(path.join(directory, 'index.html'), 'utf8');
const data = JSON.parse(fs.readFileSync(path.join(directory, 'experiment.json'), 'utf8'));
let painted = 0;
const context = new Proxy({}, { get(target, name) {
  if (name in target) return target[name];
  return (...args) => {
    assert(args.every(v => typeof v !== 'number' || Number.isFinite(v)), `finite canvas arguments: ${name}`);
    painted++;
  };
}});
function element() { return {
  children: [], events: {}, value: '', checked: true, textContent: '',
  append(...items) { this.children.push(...items); },
  replaceChildren(...items) { this.children = items; },
  addEventListener(name, handler) { this.events[name] = handler; },
  getContext() { return context; },
  getBoundingClientRect() { return {left: 0, top: 0, width: 900, height: 900 * data.height_km / data.width_km}; },
}; }
const elements = Object.fromEntries(['round','roundLabel','colour','routes','local','clear','seed','legend','stats','before','after','detail','limits'].map(id=>[id,element()]));
elements.colour.value = 'uplift'; elements.local.checked = false;
const sandbox = { window: {NETWORK_EXPERIMENT: data}, document: {
  getElementById: id => { assert(id in elements, `known element ${id}`); return elements[id]; },
  createElement: element, createTextNode: text => text,
}, console };
vm.createContext(sandbox);
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
assert.equal(scripts.length, 1);
vm.runInContext(scripts[0][1], sandbox);
assert(painted > data.grid_width * data.grid_height * 2);
assert.equal(elements.stats.children.length, 5);
assert.equal(elements.limits.children.length, data.limitations.length);
for (const mode of ['cluster', 'occupation', 'uplift']) {
  elements.colour.value = mode; elements.colour.events.input();
  assert(elements.legend.textContent.length > 20);
}
elements.round.value = 0; elements.round.events.input();
assert.equal(elements.roundLabel.textContent, 0);
if (data.candidates.length) {
  const c = data.candidates[0];
  elements.after.events.click({clientX: c.x / data.width_km * 900, clientY: c.y / data.width_km * 900});
  assert(elements.detail.children.some(p => p.textContent.includes('Centre 0')));
  elements.clear.events.click();
  assert(elements.detail.textContent.includes('Select a centre'));
}
elements.routes.checked = false; elements.routes.events.input();
elements.local.checked = true; elements.local.events.input();
console.log(`Network viewer logic passed: ${data.candidates.length} centres, ${painted} canvas operations.`);
