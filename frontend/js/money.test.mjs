import test from 'node:test';
import assert from 'node:assert/strict';
import { amountInWords, formatInr, toPaise } from './money.js';

test('amount in words matches the server', () => {
  assert.equal(amountInWords(0), 'Rupees zero only');
  assert.equal(amountInWords(200000), 'Rupees two thousand only');
  assert.equal(amountInWords(125000), 'Rupees one thousand two hundred fifty only');
  assert.equal(amountInWords(12345600), 'Rupees one lakh twenty-three thousand four hundred fifty-six only');
  assert.equal(amountInWords(1050), 'Rupees ten and fifty paise only');
});

test('indian grouping', () => {
  assert.equal(formatInr(500), '5');
  assert.equal(formatInr(100000), '1,000');
  assert.equal(formatInr(12345650), '1,23,456.50');
  assert.equal(formatInr(1234567800), '1,23,45,678');
  assert.equal(formatInr(500, { forceDecimals: true }), '5.00');
});

test('toPaise avoids float drift and rejects junk', () => {
  assert.equal(toPaise('450'), 45000);
  assert.equal(toPaise('300.50'), 30050);
  assert.equal(toPaise('1,500'), 150000);
  assert.equal(toPaise('0.07'), 7);
  assert.equal(toPaise('abc'), 0);
  assert.equal(toPaise('-5'), 0);
});
