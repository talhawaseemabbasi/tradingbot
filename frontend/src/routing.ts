/**
 * Client-side hash routing (no router library) and the endpoint set each page polls.
 *
 * Pure module: no React, no DOM access, so it is unit tested directly.
 */

/** Every endpoint the dashboard can poll. `health` is unauthenticated and always polled. */
export const DATA_KEYS = [
  'health',
  'overview',
  'trades',
  'decisions',
  'events',
  'model',
  'logs',
  'performance',
  'scanner',
  'positions',
  'riskV2',
  'models',
  'system',
  'deployment',
  'reports',
  'experiments',
  'comparison',
] as const;

export type DataKey = (typeof DATA_KEYS)[number];

/** Endpoint path per key, for panel headers and error messages. */
export const ENDPOINTS: Record<DataKey, string> = {
  health: '/api/health',
  overview: '/api/overview',
  trades: '/api/trades?limit=100',
  decisions: '/api/decisions?limit=100',
  events: '/api/events?limit=100',
  model: '/api/model',
  logs: '/api/logs?lines=200',
  performance: '/api/v2/performance',
  scanner: '/api/v2/scanner',
  positions: '/api/v2/positions',
  riskV2: '/api/v2/risk',
  models: '/api/v2/models',
  system: '/api/v2/system',
  deployment: '/api/v2/deployment',
  reports: '/api/v2/reports?limit=30',
  experiments: '/api/v3/experiments',
  comparison: '/api/v3/comparison',
};

export interface PageDef {
  id: string;
  label: string;
  /** Short label for the narrow (375 px) navigation grid. */
  short: string;
  /** Endpoints this page needs, excluding the always-polled `health`. */
  keys: readonly DataKey[];
}

export const PAGES = [
  { id: 'overview', label: 'Overview', short: 'Overview', keys: ['overview', 'performance', 'positions'] },
  { id: 'performance', label: 'Performance', short: 'Perf.', keys: ['performance'] },
  { id: 'scanner', label: 'Market scanner', short: 'Scanner', keys: ['scanner'] },
  { id: 'trades', label: 'Trades', short: 'Trades', keys: ['positions', 'trades'] },
  { id: 'models', label: 'AI model centre', short: 'Models', keys: ['models', 'model'] },
  { id: 'risk', label: 'Risk centre', short: 'Risk', keys: ['riskV2', 'decisions', 'events'] },
  { id: 'system', label: 'System health', short: 'System', keys: ['system', 'logs'] },
  { id: 'deployment', label: 'Deployment centre', short: 'Deploy', keys: ['deployment', 'reports'] },
  { id: 'experiments', label: 'Experiments', short: 'Experiments', keys: ['experiments', 'comparison'] },
] as const satisfies readonly PageDef[];

export type PageId = (typeof PAGES)[number]['id'];

export const DEFAULT_PAGE: PageId = 'overview';

export function isPageId(v: unknown): v is PageId {
  return typeof v === 'string' && PAGES.some((p) => p.id === v);
}

/**
 * Page for a location hash. Accepts "#/risk", "#risk", "#/risk/" and "#/risk?x=1";
 * anything empty or unknown falls back to the overview.
 */
export function pageFromHash(hash: unknown): PageId {
  if (typeof hash !== 'string') return DEFAULT_PAGE;
  const id = hash
    .replace(/^#/, '')
    .replace(/^\/+/, '')
    .split(/[/?]/)[0]
    ?.trim()
    .toLowerCase();
  return isPageId(id) ? id : DEFAULT_PAGE;
}

export function hashForPage(id: PageId): string {
  return `#/${id}`;
}

export function pageDef(id: PageId): PageDef {
  return PAGES.find((p) => p.id === id) ?? PAGES[0];
}

/** Endpoints polled while a page is active: its own plus `health` (mode banner). No duplicates. */
export function keysForPage(id: PageId): DataKey[] {
  return Array.from(new Set<DataKey>(['health', ...pageDef(id).keys]));
}
