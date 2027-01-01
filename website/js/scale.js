const metric = new Map([
  ['g', ['g', 'kg', 1]], ['kg', ['g', 'kg', 1000]],
  ['ml', ['ml', 'L', 1]], ['l', ['ml', 'L', 1000]],
]);
const fractions = new Map([
  [0.125, '⅛'], [0.25, '¼'], [1 / 3, '⅓'], [0.375, '⅜'], [0.5, '½'],
  [0.625, '⅝'], [2 / 3, '⅔'], [0.75, '¾'], [0.875, '⅞'],
]);

export function formatNumber(value, locale, useFractions = false) {
  const whole = Math.floor(value);
  if (useFractions && value > 0 && value < 10) {
    for (const [part, glyph] of fractions) {
      if (Math.abs(value - whole - part) < 1e-8) {
        return (whole ? new Intl.NumberFormat(locale).format(whole) + ' ' : '') + glyph;
      }
    }
  }
  const precision = Math.abs(value) < 0.1
    ? { maximumSignificantDigits: 2 }
    : { maximumFractionDigits: Math.abs(value) < 10 ? 1 : 0 };
  return new Intl.NumberFormat(locale, precision).format(value);
}

export function displayQuantity(quantity, factor, locale) {
  const { value, fixed } = quantity;
  let { unit } = quantity;
  if (typeof value === 'string') return [value, unit].filter(Boolean).join(' ');
  let amounts = (Array.isArray(value) ? value : [value]).map(n => n * (fixed ? 1 : factor));
  const conversion = metric.get(unit.toLowerCase());
  if (conversion) {
    const [small, large, multiplier] = conversion;
    amounts = amounts.map(n => n * multiplier);
    const divisor = amounts[0] >= 1000 ? 1000 : 1;
    unit = divisor === 1000 ? large : small;
    amounts = amounts.map(n => n / divisor);
  }
  const text = amounts.map(n => formatNumber(n, locale, !conversion)).join('–');
  return [text, unit].filter(Boolean).join(' ');
}

export function compatibleUnits(unit) {
  const conversion = metric.get(unit.toLowerCase());
  return conversion ? conversion.slice(0, 2) : [unit];
}

export function referenceFactor(quantity, available, unit) {
  if (!quantity || quantity.fixed || typeof quantity.value !== 'number' ||
      quantity.value <= 0 || !Number.isFinite(available) || available <= 0) return null;
  const from = metric.get(unit.toLowerCase());
  const to = metric.get(quantity.unit.toLowerCase());
  if (from && to && from[0] === to[0]) {
    return available * from[2] / (quantity.value * to[2]);
  }
  return unit === quantity.unit ? available / quantity.value : null;
}
