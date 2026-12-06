import { QueryClient } from '@tanstack/react-query';
import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister';
import api, { BACKGROUND } from '../api/client';
import { rejectionMessage, shouldRetryLater } from './offlineErrors';
import { pendingInspectionsQueryKey, sendPendingInspections } from './offlineInspections';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutes
      gcTime: 1000 * 60 * 60 * 24, // 24 hours (cache time)
      retry: 1,
      networkMode: 'offlineFirst',
      refetchOnWindowFocus: false,
    },
    mutations: {
      networkMode: 'offlineFirst',
      retry: 1,
    },
  },
});

export const persister = createSyncStoragePersister({
  storage: window.localStorage,
  key: 'obatek-query-cache',
});

export const MUTATION_QUEUE_KEY = 'obatek-mutation-queue';
const OFFLINE_RETRY_INTERVAL_MS = 60_000;
export const MUTATION_QUEUE_CHANGED_EVENT = 'obatek-mutation-queue-changed';

export interface QueuedMutation {
  id: string;
  endpoint: string;
  method: 'POST' | 'PUT' | 'DELETE';
  data?: unknown;
  timestamp: number;
  rejectionReason?: string;
}

function writeMutationQueue(queue: QueuedMutation[]) {
  localStorage.setItem(MUTATION_QUEUE_KEY, JSON.stringify(queue));
  window.dispatchEvent(new Event(MUTATION_QUEUE_CHANGED_EVENT));
}

export function addToMutationQueue(mutation: Omit<QueuedMutation, 'id' | 'timestamp'>) {
  const newMutation: QueuedMutation = {
    ...mutation,
    id: crypto.randomUUID(),
    timestamp: Date.now(),
  };
  writeMutationQueue([...getMutationQueue(), newMutation]);
  return newMutation;
}

export function getMutationQueue(): QueuedMutation[] {
  try {
    const stored = localStorage.getItem(MUTATION_QUEUE_KEY);
    return stored ? JSON.parse(stored) : [];
  } catch {
    return [];
  }
}

export function removeFromMutationQueue(id: string) {
  writeMutationQueue(getMutationQueue().filter((m) => m.id !== id));
}

export function clearMutationQueue() {
  localStorage.removeItem(MUTATION_QUEUE_KEY);
  window.dispatchEvent(new Event(MUTATION_QUEUE_CHANGED_EVENT));
}

function setMutationRejectionReason(id: string, rejectionReason: string | undefined) {
  writeMutationQueue(getMutationQueue().map((m) => (m.id === id ? { ...m, rejectionReason } : m)));
}

type MutationOutcome = 'sent' | 'retry-later' | 'rejected';

async function sendMutation(mutation: QueuedMutation) {
  switch (mutation.method) {
    case 'POST':
      await api.post(mutation.endpoint, mutation.data, BACKGROUND);
      break;
    case 'PUT':
      await api.put(mutation.endpoint, mutation.data, BACKGROUND);
      break;
    case 'DELETE':
      await api.delete(mutation.endpoint, BACKGROUND);
      break;
  }
}

// A refused change stays on the device with the server's reason until the worker sends
// it again or deletes it; nothing saved offline is ever dropped automatically.
async function processMutation(mutation: QueuedMutation): Promise<MutationOutcome> {
  try {
    await sendMutation(mutation);
    removeFromMutationQueue(mutation.id);
    return 'sent';
  } catch (error) {
    if (import.meta.env.DEV) {
      console.error(`Failed to process mutation ${mutation.id}:`, error);
    }
    if (shouldRetryLater(error)) return 'retry-later';
    setMutationRejectionReason(mutation.id, rejectionMessage(error, 'The server refused this change.'));
    return 'rejected';
  }
}

export async function processMutationQueue(): Promise<{ processed: number; rejected: number }> {
  const waiting = getMutationQueue().filter((m) => !m.rejectionReason);
  const result = { processed: 0, rejected: 0 };

  for (const mutation of waiting) {
    const outcome = await processMutation(mutation);
    if (outcome === 'retry-later') break;
    if (outcome === 'sent') result.processed++;
    else result.rejected++;
  }

  if (result.processed > 0) {
    queryClient.invalidateQueries();
  }
  return result;
}

// Clearing the refusal first puts the change back in the automatic queue, so if there is
// no signal right now it still goes out once there is.
export async function retryQueuedMutation(id: string): Promise<MutationOutcome | 'missing'> {
  const mutation = getMutationQueue().find((m) => m.id === id);
  if (!mutation) return 'missing';
  setMutationRejectionReason(id, undefined);
  const outcome = await processMutation({ ...mutation, rejectionReason: undefined });
  if (outcome === 'sent') queryClient.invalidateQueries();
  return outcome;
}

let syncInProgress = false;

function alertRefusedWork(refusedCount: number) {
  if (refusedCount === 0) return;
  alert(
    `The server refused ${refusedCount} item(s) saved on this device. They are still saved: ` +
      'check "Saved on this device" on the Dashboard and Inspections pages.'
  );
}

async function sendSavedInspections() {
  const result = await sendPendingInspections();
  if (result.sent > 0 || result.rejected > 0) {
    queryClient.invalidateQueries({ queryKey: ['inspections'] });
    queryClient.invalidateQueries({ queryKey: pendingInspectionsQueryKey });
  }
  return result;
}

export async function syncOfflineWork() {
  if (syncInProgress) return;
  syncInProgress = true;
  try {
    const timesheetResult = await processMutationQueue();
    const inspectionResult = await sendSavedInspections();
    alertRefusedWork(timesheetResult.rejected + inspectionResult.rejected);
  } catch (error) {
    if (import.meta.env.DEV) {
      console.error('Error sending work saved offline:', error);
    }
  } finally {
    syncInProgress = false;
  }
}

// The online event never fires when the phone has a weak signal or the server was down,
// so saved work is also retried on a timer.
export function setupOfflineSync() {
  const retryWhenOnline = () => {
    if (navigator.onLine) syncOfflineWork();
  };
  window.addEventListener('online', syncOfflineWork);
  const retryTimer = window.setInterval(retryWhenOnline, OFFLINE_RETRY_INTERVAL_MS);
  retryWhenOnline();

  return () => {
    window.removeEventListener('online', syncOfflineWork);
    window.clearInterval(retryTimer);
  };
}

export function queueMutationIfOffline(
  endpoint: string,
  method: 'POST' | 'PUT' | 'DELETE',
  data?: unknown
): boolean {
  if (!navigator.onLine) {
    addToMutationQueue({ endpoint, method, data });
    return true;
  }
  return false;
}
