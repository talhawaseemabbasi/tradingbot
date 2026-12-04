/**
 * API token storage: sessionStorage only (cleared when the tab closes), never localStorage or
 * cookies. Every access is wrapped in try/catch because storage can be blocked (private mode,
 * strict privacy settings); in that case the token simply lives in React state for this page.
 */

const KEY = 'trademind.dashboard.apiToken';

export function loadToken(): string | null {
  try {
    const v = window.sessionStorage.getItem(KEY);
    return v && v.trim() ? v : null;
  } catch {
    return null;
  }
}

export function saveToken(token: string): void {
  try {
    window.sessionStorage.setItem(KEY, token);
  } catch {
    // Storage unavailable: the token is kept in memory only.
  }
}

export function clearToken(): void {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    // Storage unavailable: nothing persisted to clear.
  }
}
