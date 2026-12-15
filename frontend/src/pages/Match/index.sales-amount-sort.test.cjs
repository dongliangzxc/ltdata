const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8');
const start = source.indexOf('value={sortBy}');
const control = source.slice(start, source.indexOf('</Select>', start));
for (const [value, label] of [['sales_amount_desc', '销售额从高到低'], ['sales_amount_asc', '销售额从低到高']]) {
  assert.ok(control.includes(`{ value: '${value}', label: '${label}' }`));
  const calls = [];
  const onChange = control.match(/onChange=\{(v => \{[^}]+\})\}/)[1];
  const handler = vm.runInNewContext(`(${onChange})`, {
    setSortBy: v => calls.push(['sort', v]), setPage: v => calls.push(['page', v]),
    resetBatchSelection: () => calls.push(['reset']),
  });
  handler(value);
  assert.deepEqual(calls, [['sort', value], ['page', 1], ['reset']]);
}
const api = fs.readFileSync(path.join(__dirname, '../../services/api.ts'), 'utf8');
const filter = api.slice(api.indexOf('export type BatchConfirmFilter'), api.indexOf('export type BatchConfirmPayload'));
assert.match(filter, /'sales_amount_desc' \| 'sales_amount_asc'/);
const manual = JSON.parse(fs.readFileSync(path.join(__dirname, '../Manual/content.json'), 'utf8'));
const section = manual.sections.find(s => s.id === 'review');
const note = section.blocks.find(b => b.title === '按商品销售额排序');
for (const text of ['销售额从高到低', '销售额从低到高', 'sales_amount', '缺失销售额始终置后', '不修改销售额', '权限']) assert.ok(note.text.includes(text));
console.log('sales amount options, selection reset, batch types and manual passed');
