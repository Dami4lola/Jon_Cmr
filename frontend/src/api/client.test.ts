import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import axios, { AxiosError, type AxiosAdapter, type InternalAxiosRequestConfig } from 'axios';
import api, { BACKGROUND, onSessionEnded } from './client';
import { ACCESS_TOKEN_KEY, LAST_ACTIVITY_KEY, REFRESH_TOKEN_KEY } from '../lib/session';

function respond(config: InternalAxiosRequestConfig, status: number, data: unknown = {}) {
  const response = { status, statusText: String(status), data, headers: {}, config };
  if (status >= 400) {
    return Promise.reject(new AxiosError(`Request failed with status code ${status}`, undefined, config, null, response));
  }
  return Promise.resolve(response);
}

// The server accepts only the token the refresh hands out.
const serverAcceptingToken = (accepted: string): AxiosAdapter =>
  vi.fn((config: InternalAxiosRequestConfig) =>
    respond(config, config.headers.Authorization === `Bearer ${accepted}` ? 200 : 401, { ok: true })
  );

const refreshResponse = (access: string, refresh: string) => ({ data: { access_token: access, refresh_token: refresh } });
const refusal = () => new AxiosError('refused', undefined, undefined, null, { status: 401 } as never);
const noSignal = () => new AxiosError('Network Error');

describe('silent session refresh', () => {
  let sessionEnded: ReturnType<typeof vi.fn>;
  let originalAdapter: typeof api.defaults.adapter;

  beforeEach(() => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'expired-access');
    localStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-1');
    localStorage.setItem(LAST_ACTIVITY_KEY, String(Date.parse('2026-12-05T10:00:00Z')));
    sessionEnded = vi.fn();
    onSessionEnded(sessionEnded);
    originalAdapter = api.defaults.adapter;
  });

  afterEach(() => {
    api.defaults.adapter = originalAdapter;
    vi.restoreAllMocks();
  });

  it('renews an expired access token and retries the request', async () => {
    api.defaults.adapter = serverAcceptingToken('fresh-access');
    const refresh = vi.spyOn(axios, 'post').mockResolvedValue(refreshResponse('fresh-access', 'refresh-2'));

    const response = await api.get('/jobs/');

    expect(response.data).toEqual({ ok: true });
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBe('fresh-access');
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-2');
    expect(refresh).toHaveBeenCalledWith(
      expect.stringContaining('/auth/refresh'),
      { refresh_token: 'refresh-1', last_activity_at: '2026-12-05T10:00:00.000Z' },
      expect.anything()
    );
    expect(sessionEnded).not.toHaveBeenCalled();
  });

  it('shares one refresh between requests that expire together', async () => {
    api.defaults.adapter = serverAcceptingToken('fresh-access');
    const refresh = vi.spyOn(axios, 'post').mockResolvedValue(refreshResponse('fresh-access', 'refresh-2'));

    await Promise.all([api.get('/jobs/'), api.get('/timesheets/'), api.get('/clients/')]);

    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it('ends the session when the server refuses the refresh', async () => {
    api.defaults.adapter = serverAcceptingToken('never');
    vi.spyOn(axios, 'post').mockRejectedValue(refusal());

    await expect(api.get('/jobs/')).rejects.toMatchObject({ response: { status: 401 } });
    expect(sessionEnded).toHaveBeenCalledTimes(1);
  });

  it('keeps the session when the refresh cannot reach the server', async () => {
    api.defaults.adapter = serverAcceptingToken('never');
    vi.spyOn(axios, 'post').mockRejectedValue(noSignal());

    await expect(api.get('/jobs/')).rejects.toMatchObject({ response: { status: 401 } });
    expect(sessionEnded).not.toHaveBeenCalled();
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-1');
  });

  it('leaves the page alone when work saved on the device cannot be sent', async () => {
    api.defaults.adapter = serverAcceptingToken('never');
    vi.spyOn(axios, 'post').mockRejectedValue(refusal());

    await expect(api.post('/timesheets/', {}, BACKGROUND)).rejects.toMatchObject({ response: { status: 401 } });
    expect(sessionEnded).not.toHaveBeenCalled();
  });

  it('treats a wrong password as an answer, not an expired session', async () => {
    api.defaults.adapter = vi.fn((config: InternalAxiosRequestConfig) => respond(config, 401));
    const refresh = vi.spyOn(axios, 'post');

    await expect(api.post('/auth/login', 'username=sam&password=wrong')).rejects.toBeTruthy();
    expect(refresh).not.toHaveBeenCalled();
    expect(sessionEnded).not.toHaveBeenCalled();
  });
});
