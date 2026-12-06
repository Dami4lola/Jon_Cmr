// Tokens, activity tracking and the idle sign-out rules. The rules are pure functions of
// "now", so the warning and sign-out are decided from timestamps: a phone that slept
// through a timer still signs out correctly when it wakes.

export const ACCESS_TOKEN_KEY = 'access_token';
export const REFRESH_TOKEN_KEY = 'refresh_token';
export const LAST_ACTIVITY_KEY = 'obatek-last-activity';

const ACTIVITY_WRITE_INTERVAL_MS = 15_000;
const MINUTE_MS = 60_000;

export interface IdleSettings {
  timeoutMinutes: number;
  warningMinutes: number;
}

export const DEFAULT_IDLE_SETTINGS: IdleSettings = { timeoutMinutes: 30, warningMinutes: 5 };

export type IdleState =
  | { kind: 'active' }
  | { kind: 'warning'; msUntilSignOut: number }
  | { kind: 'expired' };

export function storeTokens(accessToken: string, refreshToken?: string) {
  localStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
  if (refreshToken) localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
}

export function clearTokens() {
  localStorage.removeItem(ACCESS_TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
}

export function lastActivityAt(): number {
  const stored = Number(localStorage.getItem(LAST_ACTIVITY_KEY));
  return Number.isFinite(stored) && stored > 0 ? stored : Date.now();
}

// Writes are throttled, but always land at least every ACTIVITY_WRITE_INTERVAL_MS while
// someone is using the app, which is far finer than the minutes the timeout counts in.
export function recordActivity(now: number = Date.now()) {
  const stored = Number(localStorage.getItem(LAST_ACTIVITY_KEY)) || 0;
  if (now - stored < ACTIVITY_WRITE_INTERVAL_MS) return;
  localStorage.setItem(LAST_ACTIVITY_KEY, String(now));
}

export function resetActivity(now: number = Date.now()) {
  localStorage.setItem(LAST_ACTIVITY_KEY, String(now));
}

// Offline, nobody is signed out: the app can't check a password without signal, so a
// worker signed out in the field couldn't get back in. The idle time keeps counting,
// and they are signed out once signal returns if they are still idle.
export function idleState(
  now: number,
  lastActivity: number,
  settings: IdleSettings,
  isOnline: boolean
): IdleState {
  if (!isOnline) return { kind: 'active' };
  const idleMs = now - lastActivity;
  const timeoutMs = settings.timeoutMinutes * MINUTE_MS;
  if (idleMs >= timeoutMs) return { kind: 'expired' };
  const warningStartMs = timeoutMs - settings.warningMinutes * MINUTE_MS;
  if (idleMs >= warningStartMs) return { kind: 'warning', msUntilSignOut: timeoutMs - idleMs };
  return { kind: 'active' };
}

export function formatCountdown(ms: number): string {
  const totalSeconds = Math.max(0, Math.ceil(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}
