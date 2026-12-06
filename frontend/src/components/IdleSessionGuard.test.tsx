import { act, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { IdleSessionGuard } from './IdleSessionGuard';
import { useAuthStore } from '../store/authStore';
import { LAST_ACTIVITY_KEY, REFRESH_TOKEN_KEY } from '../lib/session';
import { estimateDraftKey, storeCalculatorDraft } from '../lib/estimateDraft';
import type { User } from '../types';

// Signing in starts sending offline work, which needs IndexedDB; that is tested elsewhere.
vi.mock('../lib/queryClient', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../lib/queryClient')>()),
  syncOfflineWork: vi.fn(),
}));

const MINUTE = 60_000;
const user = { id: 3, username: 'sam', email: 'sam@example.com', is_active: true, created_at: '', roles: ['worker'] } as User;
const QUEUE_KEY = 'obatek-mutation-queue';

function setOnline(online: boolean) {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(online);
}

function renderSignedIn() {
  useAuthStore.getState().login('access', user, 'refresh');
  return render(
    <MemoryRouter initialEntries={['/dashboard']}>
      <Routes>
        <Route path="/dashboard" element={<IdleSessionGuard />} />
        <Route path="/login" element={<p>Login page</p>} />
      </Routes>
    </MemoryRouter>
  );
}

function wait(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

describe('IdleSessionGuard', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout', 'Date'] });
    vi.setSystemTime(new Date('2026-12-05T09:00:00Z'));
    localStorage.clear();
    setOnline(true);
  });

  afterEach(() => {
    useAuthStore.getState().endSession();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('shows nothing while the person is active', () => {
    renderSignedIn();
    wait(24 * MINUTE);

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('warns at twenty-five minutes with a countdown to sign-out', () => {
    renderSignedIn();
    wait(25 * MINUTE);

    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    expect(screen.getByText('5:00')).toBeInTheDocument();

    wait(61_000);
    expect(screen.getByText('3:59')).toBeInTheDocument();
  });

  it('signs out at thirty minutes and says why', () => {
    renderSignedIn();
    wait(30 * MINUTE);

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(screen.getByText('Login page')).toBeInTheDocument();
  });

  it('"Stay signed in" closes the warning and restarts the clock', () => {
    renderSignedIn();
    wait(26 * MINUTE);

    act(() => screen.getByRole('button', { name: 'Stay signed in' }).click());
    wait(20 * MINUTE);

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
  });

  it('any tap or keypress outside the warning counts as activity', () => {
    renderSignedIn();
    wait(26 * MINUTE);

    act(() => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' }));
    });

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('"Sign out now" signs out instead of counting as activity', () => {
    renderSignedIn();
    wait(26 * MINUTE);

    act(() => {
      screen.getByRole('button', { name: 'Sign out now' }).dispatchEvent(new Event('pointerdown', { bubbles: true }));
    });
    act(() => screen.getByRole('button', { name: 'Sign out now' }).click());

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  it('never signs out while offline, and signs out once signal returns if still idle', () => {
    setOnline(false);
    renderSignedIn();
    wait(3 * 60 * MINUTE);

    expect(useAuthStore.getState().isAuthenticated).toBe(true);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();

    setOnline(true);
    act(() => {
      window.dispatchEvent(new Event('online'));
    });

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  it('signs out at once when the phone wakes long past the timeout', () => {
    renderSignedIn();
    vi.setSystemTime(Date.now() + 2 * 60 * MINUTE);

    act(() => {
      document.dispatchEvent(new Event('visibilitychange'));
    });

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
  });

  it('keeps estimate drafts and queued timesheets when signing out for inactivity', () => {
    renderSignedIn();
    const draftKey = estimateDraftKey(user.id, 12);
    storeCalculatorDraft(draftKey, { items: [] } as never);
    localStorage.setItem(QUEUE_KEY, JSON.stringify([{ id: 'q1', endpoint: '/timesheets/', method: 'POST', data: {} }]));

    wait(30 * MINUTE);

    expect(useAuthStore.getState().isAuthenticated).toBe(false);
    expect(localStorage.getItem(draftKey)).not.toBeNull();
    expect(localStorage.getItem(QUEUE_KEY)).not.toBeNull();
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('shares the activity clock between tabs through the device', () => {
    renderSignedIn();
    wait(20 * MINUTE);
    localStorage.setItem(LAST_ACTIVITY_KEY, String(Date.now()));

    wait(10 * MINUTE);

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(useAuthStore.getState().isAuthenticated).toBe(true);
  });
});
