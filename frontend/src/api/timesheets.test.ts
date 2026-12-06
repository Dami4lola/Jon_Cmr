import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

const { post } = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock('./client', () => ({ default: { post, put: vi.fn(), delete: vi.fn() }, BACKGROUND: { background: true } }));

import { timesheetsApi } from './timesheets';
import { clearMutationQueue, getMutationQueue, processMutationQueue, retryQueuedMutation } from '../lib/queryClient';
import type { TimesheetCreate } from '../types';

const timesheet = {
  job_id: 7,
  date: '2026-12-01',
  hours_worked: 6,
  break_duration: 0.5,
} as unknown as TimesheetCreate;

const networkError = () => Object.assign(new Error('Network Error'), { isAxiosError: true });
const httpError = (status: number, detail: string) =>
  Object.assign(new Error('Forbidden'), { isAxiosError: true, response: { status, data: { detail } } });
const rejection = () => httpError(403, 'Not assigned to this job');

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

    expect(getMutationQueue()).toHaveLength(1);
    expect(getMutationQueue()[0].rejectionReason).toBeUndefined();
  });

  it('sends a queued timesheet once the connection is back', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockResolvedValue({ data: { id: 1 } });

    const result = await processMutationQueue();

    expect(result).toEqual({ processed: 1, rejected: 0 });
    expect(post).toHaveBeenCalledWith('/timesheets/', timesheet, { background: true });
    expect(getMutationQueue()).toHaveLength(0);
  });

  it('keeps a timesheet the server refuses, with the reason, and stops sending it automatically', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockRejectedValue(rejection());

    expect(await processMutationQueue()).toEqual({ processed: 0, rejected: 1 });
    for (let attempt = 0; attempt < 5; attempt++) {
      await processMutationQueue();
    }

    expect(post).toHaveBeenCalledTimes(1);
    expect(getMutationQueue()).toMatchObject([{ data: timesheet, rejectionReason: 'Not assigned to this job' }]);
  });

  it('sends a refused timesheet again when the worker asks to', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockRejectedValueOnce(rejection());
    await processMutationQueue();
    post.mockResolvedValue({ data: { id: 2 } });

    expect(await retryQueuedMutation(getMutationQueue()[0].id)).toBe('sent');
    expect(getMutationQueue()).toHaveLength(0);
  });

  it('waits for the next login rather than marking an expired session as refused', async () => {
    setOnline(false);
    await timesheetsApi.createOrQueue(timesheet);
    post.mockRejectedValue(httpError(401, 'Could not validate credentials'));

    expect(await processMutationQueue()).toEqual({ processed: 0, rejected: 0 });
    expect(getMutationQueue()[0].rejectionReason).toBeUndefined();
  });

  it('saves the timesheet on the device when the signal is too weak for the request to finish', async () => {
    setOnline(true);
    post.mockRejectedValue(networkError());

    const result = await timesheetsApi.createOrQueue(timesheet);

    expect(result).toBeNull();
    expect(getMutationQueue()).toMatchObject([{ endpoint: '/timesheets/', data: timesheet }]);
  });

  it('shows a refusal straight away when online, leaving the form for the worker to fix', async () => {
    setOnline(true);
    post.mockRejectedValue(rejection());

    await expect(timesheetsApi.createOrQueue(timesheet)).rejects.toThrow('Forbidden');
    expect(getMutationQueue()).toHaveLength(0);
  });
});
