import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  discardPendingInspection,
  listPendingInspectionSummaries,
  pendingInspectionsQueryKey,
  retryPendingInspection,
  type PendingInspectionSummary,
} from '../lib/offlineInspections';
import type { Job } from '../types';

export function usePendingInspections() {
  return useQuery({
    queryKey: pendingInspectionsQueryKey,
    queryFn: listPendingInspectionSummaries,
    networkMode: 'always',
    staleTime: 0,
  });
}

const RETRY_RESULT_MESSAGES: Record<string, string> = {
  sent: 'Sent.',
  'retry-later': "No connection right now. It will send by itself once there's signal.",
  rejected: 'The server refused it again. See the reason below.',
  missing: 'Already sent.',
};

function inspectionTypeLabel(type: PendingInspectionSummary['type']) {
  return type === 'pre' ? 'Pre-Inspection' : 'Post-Inspection';
}

function pendingStatusText(pending: PendingInspectionSummary) {
  if (pending.rejectionReason) return `Not sent: ${pending.rejectionReason}`;
  if (pending.isCreatedOnServer) {
    return `Inspection sent. ${pending.photoCount} photo${pending.photoCount === 1 ? '' : 's'} waiting for signal.`;
  }
  return 'Waiting for signal. It will send by itself.';
}

function PendingInspectionRow({ pending, job }: { pending: PendingInspectionSummary; job?: Job }) {
  const queryClient = useQueryClient();
  const [retryMessage, setRetryMessage] = useState<string | null>(null);

  const refreshInspections = () => {
    queryClient.invalidateQueries({ queryKey: pendingInspectionsQueryKey });
    queryClient.invalidateQueries({ queryKey: ['inspections'] });
  };

  const retryMutation = useMutation({
    networkMode: 'always',
    mutationFn: () => retryPendingInspection(pending.id),
    onSuccess: (status) => {
      setRetryMessage(RETRY_RESULT_MESSAGES[status]);
      refreshInspections();
    },
  });

  const discardMutation = useMutation({
    networkMode: 'always',
    mutationFn: () => discardPendingInspection(pending.id),
    onSuccess: refreshInspections,
  });

  const confirmDiscard = () => {
    const confirmed = window.confirm(
      'Delete this inspection and its photos from this device? It has not reached the office and cannot be recovered.'
    );
    if (confirmed) discardMutation.mutate();
  };

  return (
    <li className="border rounded-lg p-3 space-y-1">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-medium text-gray-900">
            {inspectionTypeLabel(pending.type)} - {job?.title ?? `Job #${pending.jobId}`}
          </p>
          <p className="text-sm text-gray-600">
            {pending.customerName} | {pending.photoCount} photo{pending.photoCount === 1 ? '' : 's'} | saved{' '}
            {new Date(pending.savedAt).toLocaleString()}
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
          {pending.rejectionReason && (
            <button
              type="button"
              onClick={confirmDiscard}
              disabled={discardMutation.isPending}
              className="text-sm text-red-600 px-3 py-1 rounded hover:bg-red-50 disabled:opacity-50"
            >
              Delete
            </button>
          )}
        </div>
      </div>
      <p className={`text-sm ${pending.rejectionReason ? 'text-red-600' : 'text-amber-700'}`}>
        {pendingStatusText(pending)}
      </p>
      {retryMessage && <p className="text-sm text-gray-600">{retryMessage}</p>}
    </li>
  );
}

export function PendingInspections({ jobs }: { jobs: Job[] }) {
  const { data: pendingInspections = [] } = usePendingInspections();
  if (pendingInspections.length === 0) return null;

  return (
    <section className="bg-amber-50 border border-amber-200 rounded-lg p-4 space-y-3">
      <div>
        <h2 className="font-semibold text-gray-900">Saved on this device</h2>
        <p className="text-sm text-gray-600">
          These haven't reached the office yet. Keep the app installed and they will send when there's signal.
        </p>
      </div>
      <ul className="space-y-2">
        {pendingInspections.map((pending) => (
          <PendingInspectionRow
            key={pending.id}
            pending={pending}
            job={jobs.find((job) => job.id === pending.jobId)}
          />
        ))}
      </ul>
    </section>
  );
}
