import { describe, it, expect, beforeEach } from 'vitest';
import { LAST_ACTIVITY_KEY, formatCountdown, idleState, lastActivityAt, recordActivity } from './session';

const MINUTE = 60_000;
const settings = { timeoutMinutes: 30, warningMinutes: 5 };
const start = 1_000_000_000_000;

describe('idle sign-out rules', () => {
  it('stays signed in while there has been recent activity', () => {
    expect(idleState(start + 24 * MINUTE, start, settings, true)).toEqual({ kind: 'active' });
  });

  it('warns for the last five minutes, counting down to the timeout', () => {
    expect(idleState(start + 25 * MINUTE, start, settings, true)).toEqual({ kind: 'warning', msUntilSignOut: 5 * MINUTE });
    expect(idleState(start + 29 * MINUTE, start, settings, true)).toEqual({ kind: 'warning', msUntilSignOut: MINUTE });
  });

  it('signs out at thirty minutes idle', () => {
    expect(idleState(start + 30 * MINUTE, start, settings, true)).toEqual({ kind: 'expired' });
  });

  it('never signs anyone out while offline, however long they have been idle', () => {
    expect(idleState(start + 5 * 60 * MINUTE, start, settings, false)).toEqual({ kind: 'active' });
  });

  it('signs out as soon as signal returns if they are still idle', () => {
    expect(idleState(start + 5 * 60 * MINUTE, start, settings, true)).toEqual({ kind: 'expired' });
  });
});

describe('activity tracking', () => {
  beforeEach(() => localStorage.removeItem(LAST_ACTIVITY_KEY));

  it('writes at most every fifteen seconds while someone is using the app', () => {
    recordActivity(start);
    recordActivity(start + 10_000);
    expect(lastActivityAt()).toBe(start);

    recordActivity(start + 15_000);
    expect(lastActivityAt()).toBe(start + 15_000);
  });

  it('treats a device with no record yet as active now, not idle since 1970', () => {
    expect(Date.now() - lastActivityAt()).toBeLessThan(1000);
  });
});

describe('countdown', () => {
  it('shows minutes and seconds, rounding up', () => {
    expect(formatCountdown(5 * MINUTE)).toBe('5:00');
    expect(formatCountdown(61_500)).toBe('1:02');
    expect(formatCountdown(-1)).toBe('0:00');
  });
});
