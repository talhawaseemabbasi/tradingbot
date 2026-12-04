import { describe, expect, it } from 'vitest';
import { TD, TD_NUM, TD_WRAP, TH, TH_NUM, TH_WRAP, cls, whitespaceOf } from './tableClasses';

describe('table cell whitespace (Tailwind order bug)', () => {
  it('keeps only the last whitespace utility, so a later whitespace-normal really wins', () => {
    // Tailwind emits .whitespace-nowrap after .whitespace-normal: with both classes on one element
    // nowrap always wins, whatever their order in the attribute. cls() leaves exactly one.
    expect(cls('a whitespace-nowrap b', 'whitespace-normal')).toBe('a b whitespace-normal');
    expect(cls('whitespace-normal', 'x', 'whitespace-nowrap')).toBe('x whitespace-nowrap');
    expect(cls('a', false, null, undefined, '', 'b')).toBe('a b');
    // Variant-prefixed utilities are a different group and pass through.
    expect(cls('whitespace-nowrap md:whitespace-normal')).toBe('whitespace-nowrap md:whitespace-normal');
  });

  it('gives wrapping cells whitespace-normal only and numeric cells nowrap only', () => {
    expect(whitespaceOf(TD_WRAP)).toBe('whitespace-normal');
    expect(TD_WRAP).toContain('break-words');
    expect(whitespaceOf(TH_WRAP)).toBe('whitespace-normal');
    expect(whitespaceOf(TD)).toBe('whitespace-nowrap');
    expect(whitespaceOf(TD_NUM)).toBe('whitespace-nowrap');
    expect(TD_NUM).toContain('text-right');
    expect(whitespaceOf(TH)).toBe('whitespace-nowrap');
    expect(whitespaceOf(TH_NUM)).toBe('whitespace-nowrap');
  });

  it('detects the conflicting combination the old cells produced', () => {
    expect(whitespaceOf(`${TD} whitespace-normal`)).toBe('conflict');
    expect(whitespaceOf('px-3')).toBeNull();
  });

  it('keeps the cell styling apart from the whitespace utility', () => {
    const strip = (c: string) => c.split(' ').filter((t) => !t.startsWith('whitespace-') && t !== 'break-words').join(' ');
    expect(strip(TD_WRAP)).toBe(strip(TD));
    expect(strip(TH_WRAP)).toBe(strip(TH));
  });
});
