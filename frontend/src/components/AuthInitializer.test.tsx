import { act, render, screen } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { AuthInitializer } from './AuthInitializer';
import { authApi } from '../api/auth';
import { useAuthStore } from '../store/authStore';
import type { User } from '../types';

vi.mock('../api/auth', () => ({ authApi: { me: vi.fn() } }));

const SAVED_USER = { id: 5, username: 'jon', roles: ['manager'], features: ['invoice_templates'] } as unknown as User;

function FeatureProbe() {
  const hasFeature = useAuthStore((state) => state.hasFeature);
  useAuthStore((state) => state.user);
  return <p>{hasFeature('invoice_templates') ? 'invoice copies on' : 'invoice copies off'}</p>;
}

function renderApp() {
  render(
    <AuthInitializer>
      <FeatureProbe />
    </AuthInitializer>
  );
}

// Puts a signed-in user in the app's saved storage, then loads the store from it as the
// app does when it opens. The store saves itself on every change, so it is cleared first.
async function saveOnTheDevice(user: User) {
  useAuthStore.setState({ user: null, token: null, isAuthenticated: false });
  localStorage.setItem('obatek-auth', JSON.stringify({
    state: { user, token: 'saved-token', isAuthenticated: true },
    version: 0,
  }));
  await useAuthStore.persist.rehydrate();
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Opening the app', () => {
  it('shows the company features saved on the device with no signal, without asking the server', async () => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    await saveOnTheDevice(SAVED_USER);

    renderApp();

    expect(screen.getByText('invoice copies on')).toBeInTheDocument();
    expect(authApi.me).not.toHaveBeenCalled();
  });

  it('opens at once on a weak signal instead of waiting for the server', async () => {
    vi.mocked(authApi.me).mockReturnValue(new Promise(() => {}));
    await saveOnTheDevice(SAVED_USER);

    renderApp();

    expect(screen.getByText('invoice copies on')).toBeInTheDocument();
    expect(authApi.me).toHaveBeenCalledTimes(1);
  });

  it('keeps the saved features when the refresh fails', async () => {
    vi.mocked(authApi.me).mockRejectedValue(new Error('Network Error'));
    await saveOnTheDevice(SAVED_USER);

    renderApp();
    await act(async () => {});

    expect(screen.getByText('invoice copies on')).toBeInTheDocument();
  });

  it('takes a feature away once the server says it is off', async () => {
    vi.mocked(authApi.me).mockResolvedValue({ ...SAVED_USER, features: [] });
    await saveOnTheDevice(SAVED_USER);

    renderApp();

    expect(await screen.findByText('invoice copies off')).toBeInTheDocument();
  });

  it('reads a user saved before features existed as having none', async () => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    await saveOnTheDevice({ id: 5, username: 'jon', roles: ['manager'] } as unknown as User);

    renderApp();

    expect(screen.getByText('invoice copies off')).toBeInTheDocument();
  });
});
