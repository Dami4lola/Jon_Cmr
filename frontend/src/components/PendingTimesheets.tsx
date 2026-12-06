import { useState, useSyncExternalStore } from 'react';
import { useMutation } from '@tanstack/react-query';
import {
  getMutationQueue,
  MUTATION_QUEUE_CHANGED_EVENT,
  MUTATION_QUEUE_KEY,
  removeFromMutationQueue,
  retryQueuedMutation,
  type QueuedMutation,
} from '../lib/queryClient';
import { formatDate } from '../lib/utils';
import type { Job, TimesheetCreate } from '../types';

function subscribeToMutationQueue(onQueueChange: () => void) {
  window.addEventListener(MUTATION_QUEUE_CHANGED_EVENT, onQueueChange);
  window.addEventListener('storage', onQueueChange);
  return () => {
    window.removeEventListener(MUTATION_QUEUE_CHANGED_EVENT, onQueueChange);
    window.removeEventListener('storage', onQueueChange);
  };
}

// useSyncExternalStore needs the same snapshot between changes, and getMutationQueue
// parses a fresh array on every call.
let cachedQueueJson: string | null = null;
let cachedQueue: QueuedMutation[] = [];
function mutationQueueSnapshot(): QueuedMutation[] {
  const queueJson = localStorage.getItem(MUTATION_QUEUE_KEY);
  if (queueJson !== cachedQueueJson) {
    cachedQueueJson = queueJson;
    cachedQueue = getMutationQueue();
  }
  return cachedQueue;
}

export function useQueuedTimesheets(): QueuedMutation[] {
  const queue = useSyncExternalStore(subscribeToMutationQueue, mutationQueueSnapshot);
  return queue.filter((mutation) => mutation.endpoint === '/timesheets/' && mutation.method === 'POST');
}

const RETRY_RESULT_MESSAGES: Record<string, string> = {
  sent: 'Sent.',
  'retry-later': "No connection right now. It will send by itself once there's signal.",
  rejected: 'The server refused it again. See the reason below.',
  missing: 'Already sent.',
};

function PendingTimesheetRow({ queued, job }: { queued: QueuedMutation; job?: Job }) {
  const timesheet = queued.data as TimesheetCreate;
  const [retryMessage, setRetryMessage] = useState<string | null>(null);

  const retryMutation = useMutation({
    networkMode: 'always',
    mutationFn: () => retryQueuedMutation(queued.id),
    onSuccess: (status) => setRetryMessage(RETRY_RESULT_MESSAGES[status]),
  });

  const confirmDiscard = () => {
    const confirmed = window.confirm(
      'Delete this timesheet from this device? It has not reached the office and cannot be recovered.'
    );
    if (confirmed) removeFromMutationQueue(queued.id);
  };

  return (
    <li className="border rounded-lg p-3 space-y-1">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-medium text-gray-900">
            {formatDate(timesheet.date)} - {job?.title ?? `Job #${timesheet.job_id}`}
          </p>
          <p className="text-sm text-gray-600">
            {timesheet.hours_worked} h | saved {new Date(queued.timestamp).toLocaleString()}
          </p>
        </div>
        <div className="flex gap-2 shrink-0">
          <button
            type="button"
            onClick={() => retryMutation.mutate()}
            disabled={retryMutation.isPending}
            className="text-sm bg-obatek/10 text-obatek px-3 py-1 rounded hover:bg-obatek/20 disabled:opacity-50"
          >
            {retryMutation.isPending ? 'Sending...' : 'Send now'}
          </button>
          {queued.rejectionReason && (
            <button
              type="button"
              onClick={confirmDiscard}
              className="text-sm text-red-600 px-3 py-1 rounded hover:bg-red-50"
            >
              Delete
            </button>
          )}
        </div>
      </div>
      <p className={`text-sm ${queued.rejectionReason ? 'text-red-600' : 'text-amber-700'}`}>
        {queued.rejectionReason
          ? `Not sent: ${queued.rejectionReason}`
          : 'Waiting for signal. It will send by itself.'}
      </p>
      {retryMessage && <p className="text-sm text-gray-600">{retryMessage}</p>}
    </li>
  );
}

export function PendingTimesheets({ jobs }: { jobs: Job[] }) {
  const queuedTimesheets = useQueuedTimesheets();
  if (queuedTimesheets.length === 0) return null;

  return (
    <section className="bg-amber-50 border border-amber-200 rounded-lg p-4 space-y-3">
      <div>
        <h2 className="font-semibold text-gray-900">Timesheets saved on this device</h2>
        <p className="text-sm text-gray-600">
          These haven't reached the office yet. Keep the app installed and they will send when there's signal.
        </p>
      </div>
      <ul className="space-y-2">
        {queuedTimesheets.map((queued) => (
          <PendingTimesheetRow
            key={queued.id}
            queued={queued}
            job={jobs.find((job) => job.id === (queued.data as TimesheetCreate).job_id)}
          />
        ))}
      </ul>
    </section>
  );
}
