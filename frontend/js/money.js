// Display-only helpers. The server is the authority on totals; this just
// previews them while the worker types.

const ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');
const TENS = '_ _ twenty thirty forty fifty sixty seventy eighty ninety'.split(' ');

function belowHundred(n) {
  if (n < 20) return ONES[n];
  const t = Math.floor(n / 10), o = n % 10;
  return TENS[t] + (o ? '-' + ONES[o] : '');
}

function belowThousand(n) {
  const h = Math.floor(n / 100), r = n % 100, parts = [];
  if (h) parts.push(ONES[h] + ' hundred');
  if (r) parts.push(belowHundred(r));
  return parts.join(' ');
}

function integerWords(n) {
  if (n === 0) return 'zero';
  const parts = [];
  for (const [unit, size] of [['crore', 1e7], ['lakh', 1e5], ['thousand', 1e3]]) {
    const count = Math.floor(n / size);
    n %= size;
    if (count) parts.push(integerWords(count) + ' ' + unit);
  }
  if (n) parts.push(belowThousand(n));
  return parts.join(' ');
}

/** Whole paise, to avoid floating point drift. */
export function toPaise(value) {
  const n = Number(String(value).replace(/,/g, '').trim());
  return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : 0;
}

export function amountInWords(paiseTotal) {
  const rupees = Math.floor(paiseTotal / 100), paise = paiseTotal % 100;
  let text = 'Rupees ' + integerWords(rupees);
  if (paise) text += ' and ' + belowHundred(paise) + ' paise';
  return text + ' only';
}

/** 123456.5 -> "1,23,456.50"; whole rupees drop the decimals: "2,000". */
export function formatInr(paiseTotal, { forceDecimals = false } = {}) {
  const rupees = Math.floor(paiseTotal / 100), paise = paiseTotal % 100;
  const s = String(rupees);
  const grouped = s.length > 3 ? s.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',') + ',' + s.slice(-3) : s;
  return paise || forceDecimals ? `${grouped}.${String(paise).padStart(2, '0')}` : grouped;
}

export const rupees = (paise) => '₹' + formatInr(paise);
