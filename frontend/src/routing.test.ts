import { describe, expect, it } from 'vitest';
import { DATA_KEYS, DEFAULT_PAGE, ENDPOINTS, PAGES, hashForPage, isPageId, keysForPage, pageFromHash } from './routing';

describe('hash routing', () => {
  it('maps hashes to pages', () => {
    expect(pageFromHash('#/risk')).toBe('risk');
    expect(pageFromHash('#risk')).toBe('risk');
    expect(pageFromHash('#/risk/')).toBe('risk');
    expect(pageFromHash('#/Deployment')).toBe('deployment');
    expect(pageFromHash('#/system?x=1')).toBe('system');
    expect(pageFromHash('#/experiments')).toBe('experiments');
    expect(pageFromHash('#Experiments/')).toBe('experiments');
  });

  it('falls back to the overview for empty or unknown hashes', () => {
    for (const h of ['', '#', '#/', '#/nope', '#/__proto__', '#/constructor', null, undefined, 42]) {
      expect(pageFromHash(h)).toBe(DEFAULT_PAGE);
    }
    expect(DEFAULT_PAGE).toBe('overview');
  });

  it('round-trips every page through its hash', () => {
    for (const p of PAGES) {
      expect(pageFromHash(hashForPage(p.id))).toBe(p.id);
      expect(isPageId(p.id)).toBe(true);
    }
    expect(PAGES.map((p) => p.id)).toEqual([
      'overview',
      'performance',
      'scanner',
      'trades',
      'models',
      'risk',
      'system',
      'deployment',
      'experiments',
    ]);
    expect(hashForPage('experiments')).toBe('#/experiments');
    expect(PAGES.find((p) => p.id === 'experiments')?.label).toBe('Experiments');
  });
});

describe('endpoints per page', () => {
  it('always polls /api/health and only the endpoints the page needs', () => {
    expect(keysForPage('overview')).toEqual(['health', 'overview', 'performance', 'positions']);
    expect(keysForPage('performance')).toEqual(['health', 'performance']);
    expect(keysForPage('scanner')).toEqual(['health', 'scanner']);
    expect(keysForPage('trades')).toEqual(['health', 'positions', 'trades']);
    expect(keysForPage('models')).toEqual(['health', 'models', 'model']);
    expect(keysForPage('risk')).toEqual(['health', 'riskV2', 'decisions', 'events']);
    expect(keysForPage('system')).toEqual(['health', 'system', 'logs']);
    expect(keysForPage('deployment')).toEqual(['health', 'deployment', 'reports']);
    expect(keysForPage('experiments')).toEqual(['health', 'experiments', 'comparison']);
  });

  it('polls the V3 research endpoints only on the experiments page', () => {
    expect(ENDPOINTS.experiments).toBe('/api/v3/experiments');
    expect(ENDPOINTS.comparison).toBe('/api/v3/comparison');
    for (const p of PAGES) {
      if (p.id === 'experiments') continue;
      expect(keysForPage(p.id)).not.toContain('experiments');
      expect(keysForPage(p.id)).not.toContain('comparison');
    }
  });

  it('has a GET endpoint path for every key, all under /api', () => {
    for (const k of DATA_KEYS) expect(ENDPOINTS[k]).toMatch(/^\/api\//);
    for (const p of PAGES) for (const k of p.keys) expect(DATA_KEYS).toContain(k);
  });
});
