import {test} from 'node:test';
import assert from 'node:assert/strict';
import {niceMax, formatValue, timelineRange, hourLabel, paragraphs, emphasis, aiLabel} from '../src/chat-model.ts';

test('chart axis maximum rounds up to a tidy number', () => {
  assert.equal(niceMax(7), 10); assert.equal(niceMax(17), 20); assert.equal(niceMax(230), 250); assert.equal(niceMax(0), 1);
});
test('values and hours format for people', () => {
  assert.equal(formatValue(7558, '$'), '$7,558'); assert.equal(formatValue(2.25), '2.3'); assert.equal(formatValue(4), '4');
  assert.equal(hourLabel(14), '2p'); assert.equal(hourLabel(12), '12p'); assert.equal(hourLabel(9), '9a');
});
test('timeline covers every shift', () => {
  assert.deepEqual(timelineRange([{start:'2026-04-27T13:45:00', end:'2026-04-27T20:15:00'}, {start:'2026-04-27T15:00:00', end:'2026-04-27T18:00:00'}]), [13, 21]);
});
test('reply text splits into a lead and bullets', () => {
  const parts = paragraphs('Hi! Ask me:\n• One\n• Two\n\nUsing sample data.');
  assert.deepEqual(parts[0], {lead:'Hi! Ask me:', items:['One','Two']});
  assert.deepEqual(parts[1], {lead:'Using sample data.', items:[]});
});

test('AI markdown: dash and numbered bullets, headings and bold', () => {
  const parts = paragraphs('## Next week\nYou need **9 trainers** at peak.\n\nWhy:\n- Saturday is busy\n1. Book early');
  assert.deepEqual(parts[0], {lead:'Next week You need **9 trainers** at peak.', items:[]});
  assert.deepEqual(parts[1], {lead:'Why:', items:['Saturday is busy', 'Book early']});
  assert.deepEqual(emphasis('You need **9 trainers** now'), [{text:'You need ',bold:false},{text:'9 trainers',bold:true},{text:' now',bold:false}]);
  assert.equal(aiLabel(null), 'Built-in question rules (no AI model connected)');
  assert.equal(aiLabel({provider:'ollama', model:'qwen2.5:7b', local:true}), 'AI: local model qwen2.5:7b');
});
