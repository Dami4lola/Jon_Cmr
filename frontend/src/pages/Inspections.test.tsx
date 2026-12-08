import { describe, expect, it } from 'vitest';
import { viewLabel } from './Inspections';

describe('viewLabel', () => {
  it('leaves out the count when there are no photos', () => {
    expect(viewLabel(0)).toBe('View');
  });

  it('counts photos, singular and plural', () => {
    expect(viewLabel(1)).toBe('View (1 photo)');
    expect(viewLabel(4)).toBe('View (4 photos)');
  });
});
