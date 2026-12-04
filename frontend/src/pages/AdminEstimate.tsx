import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { EstimateCalculator, type CalculatorDraft } from '../components/EstimateCalculator';
import { ConvertEstimateDialog } from '../components/ConvertEstimateDialog';
import { estimatesApi, type EstimatePdfVersion } from '../api/estimates';
import { clientsApi, type ClientCreate } from '../api/clients';
import { useAuthStore } from '../store/authStore';
import { formatCurrency, formatDate } from '../lib/utils';
import {
  NEW_ESTIMATE_DRAFT_ID,
  clearEstimateDraft,
  estimateDraftKey,
  listEstimateDraftIds,
  loadEstimateDraft,
  storeCalculatorDraft,
  storeRecipientDraft,
  type EstimateDraft,
} from '../lib/estimateDraft';
import type { Estimate } from '../types';

const STATUS_COLORS: Record<string, string> = {
  draft: 'bg-gray-100 text-gray-700',
  sent: 'bg-blue-100 text-blue-700',
  accepted: 'bg-green-100 text-green-700',
  declined: 'bg-red-100 text-red-700',
};

const EMPTY_PROSPECT: ClientCreate = { name: '', address: '', phone_number: '', email: '' };

function formatDraftTime(savedAt: number): string {
  return new Intl.DateTimeFormat('en-CA', { dateStyle: 'medium', timeStyle: 'short' }).format(savedAt);
}

export function AdminEstimate() {
  const queryClient = useQueryClient();
  const [view, setView] = useState<'list' | 'builder'>('list');
  const [openEstimate, setOpenEstimate] = useState<Estimate | null>(null);
  const [clientMode, setClientMode] = useState<'existing' | 'prospect'>('existing');
  const [selectedClientId, setSelectedClientId] = useState<number | null>(null);
  const [prospectDraft, setProspectDraft] = useState<ClientCreate>(EMPTY_PROSPECT);
  const [showConverted, setShowConverted] = useState(false);
  const [convertingId, setConvertingId] = useState<number | null>(null);
  const [convertedBanner, setConvertedBanner] = useState<{ jobId: number; estimateNumber: string } | null>(null);
  const [restoredDraft, setRestoredDraft] = useState<EstimateDraft | null>(null);
  const [calculatorRevision, setCalculatorRevision] = useState(0);
  const [, setDraftListRevision] = useState(0);
  const { isManager, user } = useAuthStore();
  const userId = user?.id ?? null;
  const newEstimateDraftKey = userId == null ? null : estimateDraftKey(userId, NEW_ESTIMATE_DRAFT_ID);
  const openDraftKey = userId == null ? null : estimateDraftKey(userId, openEstimate?.id ?? NEW_ESTIMATE_DRAFT_ID);

  const handleCalculatorDraftChange = useCallback((calculator: CalculatorDraft | null) => {
    if (openDraftKey) storeCalculatorDraft(openDraftKey, calculator);
  }, [openDraftKey]);

  // Who a new estimate is for lives on this page, not in the calculator, so it is kept
  // in the same draft or a resumed estimate would come back without its client.
  useEffect(() => {
    if (view !== 'builder' || openEstimate || !newEstimateDraftKey) return;
    storeRecipientDraft(newEstimateDraftKey, { clientMode, selectedClientId, prospectDraft });
  }, [view, openEstimate, newEstimateDraftKey, clientMode, selectedClientId, prospectDraft]);

  // Converted estimates have a job_id, so the standalone filter hides them. The
  // toggle keeps them reachable - this is the only estimates list in the app.
  const { data: estimates = [], isLoading } = useQuery({
    queryKey: ['estimates', 'list', showConverted],
    queryFn: () => estimatesApi.list(showConverted ? {} : { standalone: true }),
  });

  const { data: clients = [] } = useQuery({
    queryKey: ['clients'],
    queryFn: () => clientsApi.list(),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => estimatesApi.remove(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['estimates'] }),
  });

  // The copy opens straight in the builder, so editing it is the next step.
  const duplicateMutation = useMutation({
    mutationFn: (id: number) => estimatesApi.duplicate(id),
    onSuccess: (copy) => {
      queryClient.invalidateQueries({ queryKey: ['estimates'] });
      setRestoredDraft(null);
      setOpenEstimate(copy);
      setView('builder');
    },
    onError: () => alert('Failed to duplicate estimate'),
  });

  const handleDownload = async (estimate: { id: number; estimate_number: string }, version: EstimatePdfVersion) => {
    try {
      await estimatesApi.downloadPdfToFile(estimate.id, estimate.estimate_number, version);
    } catch {
      alert('Failed to download PDF');
    }
  };

  // Starting a new estimate resumes an unsaved one rather than silently replacing it.
  const handleNew = () => {
    const draft = newEstimateDraftKey ? loadEstimateDraft(newEstimateDraftKey) : null;
    setOpenEstimate(null);
    setSelectedClientId(draft?.recipient?.selectedClientId ?? null);
    setProspectDraft(draft?.recipient?.prospectDraft ?? EMPTY_PROSPECT);
    setClientMode(draft?.recipient?.clientMode ?? 'existing');
    setRestoredDraft(draft);
    setView('builder');
  };

  const handleOpen = async (id: number) => {
    const full = await estimatesApi.get(id);
    setRestoredDraft(userId == null ? null : loadEstimateDraft(estimateDraftKey(userId, id)));
    setOpenEstimate(full);
    setView('builder');
  };

  const handleClose = () => {
    setView('list');
    setOpenEstimate(null);
    setRestoredDraft(null);
  };

  const handleDiscardOpenDraft = () => {
    if (!window.confirm('Discard your unsaved changes?')) return;
    if (openDraftKey) clearEstimateDraft(openDraftKey);
    if (!openEstimate) {
      setSelectedClientId(null);
      setProspectDraft(EMPTY_PROSPECT);
      setClientMode('existing');
    }
    setRestoredDraft(null);
    setCalculatorRevision((revision) => revision + 1);
  };

  const handleDiscardNewEstimateDraft = () => {
    if (!window.confirm('Discard this unsaved estimate?')) return;
    if (newEstimateDraftKey) clearEstimateDraft(newEstimateDraftKey);
    setDraftListRevision((revision) => revision + 1);
  };

  const clearSavedEstimateDrafts = (saved: Estimate) => {
    if (userId == null) return;
    clearEstimateDraft(estimateDraftKey(userId, saved.id));
    clearEstimateDraft(estimateDraftKey(userId, NEW_ESTIMATE_DRAFT_ID));
  };

  const handleSaved = () => {
    queryClient.invalidateQueries({ queryKey: ['estimates'] });
  };

  if (view === 'builder') {
    const clientId = openEstimate ? openEstimate.client?.id ?? null : clientMode === 'existing' ? selectedClientId : null;
    const pendingProspect =
      !openEstimate && clientMode === 'prospect' && prospectDraft.name.trim() ? prospectDraft : null;

    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-gray-900">
            {openEstimate ? `Estimate — ${openEstimate.estimate_number}` : 'New Estimate'}
          </h1>
          <div className="flex items-center gap-4">
            {openEstimate && (
              <button
                onClick={() => duplicateMutation.mutate(openEstimate.id)}
                disabled={duplicateMutation.isPending}
                className="text-sm text-obatek hover:underline disabled:opacity-50"
                title="Make a copy of this estimate as a new draft"
              >
                {duplicateMutation.isPending ? 'Duplicating...' : 'Duplicate'}
              </button>
            )}
            <button onClick={handleClose} className="text-sm text-obatek hover:underline">
              &larr; Back to estimates
            </button>
          </div>
        </div>

        {restoredDraft && (
          <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 flex items-center justify-between gap-4">
            <p className="text-sm text-amber-800">
              Restored unsaved changes from {formatDraftTime(restoredDraft.savedAt)}.
            </p>
            <button
              onClick={handleDiscardOpenDraft}
              className="text-sm font-medium text-amber-700 hover:text-amber-900"
            >
              Discard changes
            </button>
          </div>
        )}

        {!openEstimate && (
          <div className="bg-white rounded-lg shadow p-4 space-y-3">
            <p className="text-sm font-medium text-gray-700">Who is this estimate for?</p>
            <div className="flex gap-4 text-sm">
              <label className="flex items-center gap-1">
                <input
                  type="radio"
                  checked={clientMode === 'existing'}
                  onChange={() => setClientMode('existing')}
                />
                Existing client
              </label>
              <label className="flex items-center gap-1">
                <input
                  type="radio"
                  checked={clientMode === 'prospect'}
                  onChange={() => setClientMode('prospect')}
                />
                New prospect
              </label>
            </div>
            {clientMode === 'existing' ? (
              <select
                value={selectedClientId ?? ''}
                onChange={(e) => setSelectedClientId(Number(e.target.value) || null)}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
              >
                <option value="">Choose a client...</option>
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            ) : (
              <div className="grid grid-cols-2 gap-3">
                <input
                  type="text"
                  placeholder="Prospect name"
                  value={prospectDraft.name}
                  onChange={(e) => setProspectDraft((d) => ({ ...d, name: e.target.value }))}
                  className="col-span-2 w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                />
                <input
                  type="text"
                  placeholder="Address"
                  value={prospectDraft.address}
                  onChange={(e) => setProspectDraft((d) => ({ ...d, address: e.target.value }))}
                  className="col-span-2 w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                />
                <input
                  type="tel"
                  placeholder="Phone"
                  maxLength={20}
                  value={prospectDraft.phone_number}
                  onChange={(e) => setProspectDraft((d) => ({ ...d, phone_number: e.target.value }))}
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                />
                <input
                  type="email"
                  placeholder="Email"
                  value={prospectDraft.email}
                  onChange={(e) => setProspectDraft((d) => ({ ...d, email: e.target.value }))}
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                />
                <p className="col-span-2 text-xs text-gray-500">
                  A phone number or an email - either one, so the client can be reached.
                </p>
              </div>
            )}
          </div>
        )}

        <div className="bg-white rounded-lg shadow p-6">
          <EstimateCalculator
            key={`${openEstimate?.id ?? NEW_ESTIMATE_DRAFT_ID}:${calculatorRevision}`}
            initialEstimate={openEstimate || undefined}
            initialDraft={restoredDraft?.calculator ?? undefined}
            onDraftChange={handleCalculatorDraftChange}
            // Without this the calculator saves job_id: null and silently unlinks
            // an estimate that has already been converted to a job.
            jobId={openEstimate?.job?.id ?? null}
            clientId={clientId}
            pendingProspect={pendingProspect}
            initialAddress={
              openEstimate?.address_override
              || (clientMode === 'existing' && selectedClientId ? clients.find((c) => c.id === selectedClientId)?.address : undefined)
              || (clientMode === 'prospect' ? prospectDraft.address : undefined)
            }
            onSaved={(saved) => {
              clearSavedEstimateDrafts(saved);
              setRestoredDraft(null);
              setOpenEstimate(saved);
              handleSaved();
            }}
            onClose={handleClose}
          />
        </div>
      </div>
    );
  }

  const newEstimateDraft = newEstimateDraftKey ? loadEstimateDraft(newEstimateDraftKey) : null;
  const estimateIdsWithDrafts = userId == null ? new Set<number>() : listEstimateDraftIds(userId);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Estimates</h1>
          <p className="text-sm text-gray-500 mt-1">
            Build a full estimate — scope of work, phased hours, and cost breakdown — without needing a job first.
          </p>
        </div>
        <button
          onClick={handleNew}
          className="bg-obatek text-white px-4 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors"
        >
          New Estimate
        </button>
      </div>

      {newEstimateDraft && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg p-4 flex items-center justify-between gap-4">
          <p className="text-sm text-amber-800">
            Unsaved estimate from {formatDraftTime(newEstimateDraft.savedAt)}.
          </p>
          <div className="flex items-center gap-4">
            <button onClick={handleNew} className="text-sm font-medium text-obatek hover:underline">
              Resume
            </button>
            <button onClick={handleDiscardNewEstimateDraft} className="text-sm text-gray-500 hover:text-gray-700">
              Discard
            </button>
          </div>
        </div>
      )}

      {convertedBanner && (
        <div className="bg-green-50 border border-green-200 rounded-lg p-4 flex items-center justify-between gap-4">
          <p className="text-sm text-green-800">
            Job #{convertedBanner.jobId} created from {convertedBanner.estimateNumber}.{' '}
            <Link to="/manager" className="font-medium underline">
              View jobs
            </Link>
          </p>
          <button
            onClick={() => setConvertedBanner(null)}
            className="text-green-700 hover:text-green-900 text-sm"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="flex gap-2">
        {([
          { value: false, label: 'Open' },
          { value: true, label: 'All' },
        ] as const).map((option) => (
          <button
            key={option.label}
            onClick={() => setShowConverted(option.value)}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
              showConverted === option.value
                ? 'bg-obatek text-white'
                : 'bg-white text-gray-600 hover:bg-gray-50 border border-gray-300'
            }`}
          >
            {option.label}
          </button>
        ))}
      </div>

      <div className="bg-white rounded-lg shadow">
        {isLoading ? (
          <div className="p-8 text-center text-gray-500">Loading...</div>
        ) : estimates.length === 0 ? (
          <div className="p-8 text-center text-gray-500">
            No estimates yet.{' '}
            <button onClick={handleNew} className="text-obatek hover:underline">
              Create one
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Estimate #</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Client</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Total</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {estimates.map((e) => (
                  <tr key={e.id} className="hover:bg-gray-50">
                    <td className="px-4 py-3 text-sm font-medium text-gray-900">
                      <button onClick={() => handleOpen(e.id)} className="hover:underline">
                        {e.estimate_number}
                      </button>
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">{e.client_name || '—'}</td>
                    <td className="px-4 py-3 text-sm text-gray-600">{formatDate(e.created_date)}</td>
                    <td className="px-4 py-3 text-sm font-medium text-gray-900 text-right">
                      {formatCurrency(e.total)}
                    </td>
                    <td className="px-4 py-3 text-center">
                      <span className={`text-xs font-medium px-2 py-1 rounded-full ${STATUS_COLORS[e.status] || STATUS_COLORS.draft}`}>
                        {e.status}
                      </span>
                      {estimateIdsWithDrafts.has(e.id) && (
                        <span className="ml-2 text-xs font-medium px-2 py-1 rounded-full bg-amber-100 text-amber-800">
                          Unsaved changes
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex items-center justify-end gap-2">
                        {e.job_id == null ? (
                          isManager() && (
                            <button
                              onClick={() => setConvertingId(e.id)}
                              className="text-obatek hover:text-obatek-dark transition-colors text-xs font-medium"
                              title="Create a job from this estimate"
                            >
                              Convert
                            </button>
                          )
                        ) : (
                          <span className="text-xs text-gray-500">Job #{e.job_id}</span>
                        )}
                        <button
                          onClick={() => handleDownload(e, 'full')}
                          className="text-obatek hover:text-obatek-dark transition-colors text-xs font-medium"
                          title="Download full PDF (internal use, includes the hour and cost breakdown)"
                        >
                          Full
                        </button>
                        <button
                          onClick={() => handleDownload(e, 'customer')}
                          className="text-obatek hover:text-obatek-dark transition-colors text-xs font-medium"
                          title="Client quote PDF: scope and totals only, no cost breakdown"
                        >
                          Customer
                        </button>
                        <button
                          onClick={() => handleDownload(e, 'detailed')}
                          className="text-obatek hover:text-obatek-dark transition-colors text-xs font-medium"
                          title="Client quote PDF with every charge line itemized, no hour breakdown"
                        >
                          Detailed
                        </button>
                        <button
                          onClick={() => duplicateMutation.mutate(e.id)}
                          disabled={duplicateMutation.isPending}
                          className="text-obatek hover:text-obatek-dark transition-colors text-xs font-medium disabled:opacity-50"
                          title="Make a copy of this estimate as a new draft"
                        >
                          Duplicate
                        </button>
                        <button
                          onClick={() => handleOpen(e.id)}
                          className="text-gray-500 hover:text-gray-700 transition-colors"
                          title="Edit estimate"
                        >
                          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                          </svg>
                        </button>
                        <button
                          onClick={() => {
                            if (window.confirm('Are you sure you want to delete this estimate?')) {
                              deleteMutation.mutate(e.id);
                            }
                          }}
                          className="text-red-400 hover:text-red-600 transition-colors"
                          title="Delete estimate"
                        >
                          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                          </svg>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {convertingId != null && (
        <ConvertEstimateDialog
          estimateId={convertingId}
          onClose={() => setConvertingId(null)}
          onConverted={(job, estimateNumber) => {
            setConvertingId(null);
            setConvertedBanner({ jobId: job.id, estimateNumber });
            queryClient.invalidateQueries({ queryKey: ['estimates'] });
            queryClient.invalidateQueries({ queryKey: ['estimate'] });
            queryClient.invalidateQueries({ queryKey: ['jobs'] });
            queryClient.invalidateQueries({ queryKey: ['clients'] });
            queryClient.invalidateQueries({ queryKey: ['financials'] });
          }}
        />
      )}
    </div>
  );
}
