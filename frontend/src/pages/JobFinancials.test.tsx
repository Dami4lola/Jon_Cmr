import { describe, expect, it } from 'vitest';
import { quoteVarianceLabel } from './JobFinancials';

describe('quoteVarianceLabel', () => {
  it('says money still under the quotes is under quote', () => {
    expect(quoteVarianceLabel('10771.00')).toBe('$10,771.00 under quote');
  });

  it('says billing past the quotes is over quote, without a minus sign', () => {
    expect(quoteVarianceLabel('-250.50')).toBe('$250.50 over quote');
  });

  it('says when billing matches the quotes exactly', () => {
    expect(quoteVarianceLabel('0.00')).toBe('Billed exactly to quote');
  });
});
