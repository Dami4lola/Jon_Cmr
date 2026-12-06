import { QueryClient } from '@tanstack/react-query';
import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister';
import axios from 'axios';
import api from '../api/client';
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

// Mutation queue for offline support
const MUTATION_QUEUE_KEY = 'obatek-mutation-queue';

export interface QueuedMutation {
  id: string;
  endpoint: string;
  method: 'POST' | 'PUT' | 'DELETE';
  data?: unknown;
  timestamp: number;
  retryCount?: number;
}

export function addToMutationQueue(mutation: Omit<QueuedMutation, 'id' | 'timestamp'>) {
  const queue = getMutationQueue();
  const newMutation: QueuedMutation = {
    ...mutation,
    id: crypto.randomUUID(),
    timestamp: Date.now(),
    retryCount: 0,
  };
  queue.push(newMutation);
  localStorage.setItem(MUTATION_QUEUE_KEY, JSON.stringify(queue));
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
  const queue = getMutationQueue().filter((m) => m.id !== id);
  localStorage.setItem(MUTATION_QUEUE_KEY, JSON.stringify(queue));
}

export function clearMutationQueue() {
  localStorage.removeItem(MUTATION_QUEUE_KEY);
}

type MutationOutcome = 'sent' | 'offline' | 'rejected';

// A request that never got a response leaves the mutation queued without spending a
// retry: a worker on a patchy site connection must not lose a timesheet that way.
async function processMutation(mutation: QueuedMutation): Promise<MutationOutcome> {
  try {
    switch (mutation.method) {
      case 'POST':
        await api.post(mutation.endpoint, mutation.data);
        break;
      case 'PUT':
        await api.put(mutation.endpoint, mutation.data);
        break;
      case 'DELETE':
        await api.delete(mutation.endpoint);
        break;
    }
    return 'sent';
  } catch (error) {
    if (import.meta.env.DEV) {
      console.error(`Failed to process mutation ${mutation.id}:`, error);
    }
    return axios.isAxiosError(error) && !error.response ? 'offline' : 'rejected';
  }
}

export async function processMutationQueue(): Promise<{
  processed: number;
  failed: number;
  discarded: number;
}> {
  const queue = getMutationQueue();
  if (queue.length === 0) {
    return { processed: 0, failed: 0, discarded: 0 };
  }

  let processed = 0;
  let failed = 0;
  let discarded = 0;
  const MAX_RETRIES = 3;

  for (const mutation of queue) {
    const outcome = await processMutation(mutation);

    if (outcome === 'sent') {
      removeFromMutationQueue(mutation.id);
      processed++;
    } else if (outcome === 'offline') {
      failed++;
      break;
    } else {
      const retryCount = (mutation.retryCount || 0) + 1;
      failed++;
      if (retryCount >= MAX_RETRIES) {
        removeFromMutationQueue(mutation.id);
        discarded++;
      } else {
        const updatedQueue = getMutationQueue().map((m) =>
          m.id === mutation.id ? { ...m, retryCount } : m
        );
        localStorage.setItem(MUTATION_QUEUE_KEY, JSON.stringify(updatedQueue));
      }
    }
  }

  if (processed > 0) {
    queryClient.invalidateQueries();
  }

  return { processed, failed, discarded };
}

let syncInProgress = false;

function alertDiscardedTimesheets(discarded: number) {
  if (discarded === 0) return;
  alert(
    `${discarded} change(s) saved while offline were rejected by the server and could not be sent. ` +
      'Please check your timesheets and re-enter anything missing.'
  );
}

async function sendSavedInspections() {
  const result = await sendPendingInspections();
  if (result.sent > 0 || result.rejected > 0) {
    queryClient.invalidateQueries({ queryKey: ['inspections'] });
    queryClient.invalidateQueries({ queryKey: pendingInspectionsQueryKey });
  }
}

export async function syncOfflineWork() {
  if (syncInProgress) return;
  syncInProgress = true;
  try {
    alertDiscardedTimesheets((await processMutationQueue()).discarded);
    await sendSavedInspections();
  } catch (error) {
    if (import.meta.env.DEV) {
      console.error('Error sending work saved offline:', error);
    }
  } finally {
    syncInProgress = false;
  }
}

export function setupOfflineSync() {
  window.addEventListener('online', syncOfflineWork);

  if (navigator.onLine) {
    syncOfflineWork();
  }

  return () => {
    window.removeEventListener('online', syncOfflineWork);
  };
}

// Helper to queue a mutation when offline
export function queueMutationIfOffline(
  endpoint: string,
  method: 'POST' | 'PUT' | 'DELETE',
  data?: unknown
): boolean {
  if (!navigator.onLine) {
    addToMutationQueue({ endpoint, method, data });
    return true; // Queued
  }
  return false; // Not queued, proceed with regular API call
}
