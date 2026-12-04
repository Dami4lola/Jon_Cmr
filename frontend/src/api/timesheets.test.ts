import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

const { post } = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock('./client', () => ({ default: { post, put: vi.fn(), delete: vi.fn() } }));

import { timesheetsApi } from './timesheets';
import { clearMutationQueue, getMutationQueue, processMutationQueue } from '../lib/queryClient';
import type { TimesheetCreate } from '../types';

const timesheet = {
  job_id: 7,
  date: '2026-12-01',
  hours_worked: 6,
  break_duration: 0.5,
} as unknown as TimesheetCreate;

const networkError = () => Object.assign(new Error('Network Error'), { isAxiosError: true });
const rejection = () => Object.assign(new Error('Forbidden'), { isAxiosError: true, response: { status: 403 } });

function setOnline(online: boolean) {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(online);
}

describe('offline timesheet submission', () => {
  beforeEach(() => {
    clearMutationQueue();
    post.mockReset();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('saves the timesheet on the device instead of sending it when offline', async () => {
    setOnline(false);

    const result = await timesheetsApi.createOrQueue(timesheet);

    expect(result).toBeNull();
    expect(post).not.toHaveBeenCalled();
    expect(getMutationQueue()).toMatchObject([{ endpoint: '/timesheets/', method: 'POST', data: timesheet }]);
  });

  it('sends the timesheet straight away when online', async () => {
    setOnline(true);
    post.mockResolvedValue({ data: { id: 1 } });

    const result = await timesheetsApi.createOrQueue(timesheet);

    expect(result).toEqual({ id: 1 });
    expect(getMutationQueue()).toHaveLength(0);
  });

  it('keeps a queued timesheet without spending a retry when the connection drops again', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockRejectedValue(networkError());

    for (let attempt = 0; attempt < 5; attempt++) {
      await processMutationQueue();
    }

    expect(getMutationQueue()).toMatchObject([{ endpoint: '/timesheets/', retryCount: 0 }]);
  });

  it('sends a queued timesheet once the connection is back', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockResolvedValue({ data: { id: 1 } });

    const result = await processMutationQueue();

    expect(result).toMatchObject({ processed: 1, discarded: 0 });
    expect(post).toHaveBeenCalledWith('/timesheets/', timesheet);
    expect(getMutationQueue()).toHaveLength(0);
  });

  it('reports a timesheet the server keeps rejecting as discarded', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockRejectedValue(rejection());

    const results = [];
    for (let attempt = 0; attempt < 3; attempt++) {
      results.push(await processMutationQueue());
    }

    expect(results.map((r) => r.discarded)).toEqual([0, 0, 1]);
    expect(getMutationQueue()).toHaveLength(0);
  });
});
