import { describe, expect, it } from 'vitest';
import { ApiError, RATE_LIMITED_MESSAGE, UnauthorizedError, describeError, errorStatus } from './api';
import { isFresh, STALE_AFTER_MS } from './useDashboard';

describe('error classification', () => {
  it('describes a 429 as rate limited, retrying', () => {
    expect(describeError(new ApiError('HTTP 429: rate limit exceeded', 429))).toBe(RATE_LIMITED_MESSAGE);
    expect(RATE_LIMITED_MESSAGE).toMatch(/rate limited/i);
    expect(RATE_LIMITED_MESSAGE).toMatch(/retrying/i);
  });

  it('keeps 5xx / network messages as they are', () => {
    expect(describeError(new ApiError('HTTP 503: freqtrade down', 503))).toBe('HTTP 503: freqtrade down');
    expect(describeError(new ApiError('Backend API unreachable (network error)'))).toBe(
      'Backend API unreachable (network error)',
    );
  });

  it('reports the HTTP status of a failure', () => {
    expect(errorStatus(new UnauthorizedError('bad token'))).toBe(401);
    expect(errorStatus(new ApiError('x', 429))).toBe(429);
    expect(errorStatus(new ApiError('x', 500))).toBe(500);
    expect(errorStatus(new ApiError('network'))).toBeNull();
    expect(errorStatus(new Error('boom'))).toBeNull();
  });
});

describe('slot freshness', () => {
  const now = Date.UTC(2026, 11, 4, 12, 0, 0);
  const at = (msAgo: number) => new Date(now - msAgo);

  it('is fresh only with recent data and no error', () => {
    expect(isFresh({ data: {}, error: null, status: null, okAt: at(1000) }, now)).toBe(true);
    expect(isFresh({ data: {}, error: null, status: null, okAt: at(STALE_AFTER_MS + 1) }, now)).toBe(false);
    expect(isFresh({ data: {}, error: 'HTTP 500', status: 500, okAt: at(1000) }, now)).toBe(false);
    expect(isFresh({ data: null, error: null, status: null, okAt: null }, now)).toBe(false);
  });
});
