import { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { invoicesApi, settingsApi, type InvoicePdfVersion } from '../api/invoices';
import {
  InvoiceEstimateCharges,
  NO_ESTIMATE_CHARGES,
  estimateChargeAmounts,
  sumEstimateCharges,
  type EstimateChargeAmounts,
} from '../components/InvoiceEstimateCharges';
import { useAuthStore } from '../store/authStore';
import { timesheetsApi } from '../api/timesheets';
import { jobsApi } from '../api/jobs';
import { useCompanyRates } from '../api/company';
import { formatBillingPeriod, formatCurrency, formatDate } from '../lib/utils';
import { INVOICE_TEMPLATES_FEATURE } from '../types';
import type {
  EstimateCharges,
  Invoice,
  InvoicePreview,
  InvoiceUpdate,
  Job,
  RateSource,
  Timesheet,
  Receipt,
} from '../types';

const STATUS_COLORS: Record<string, string> = {
  draft: 'bg-gray-100 text-gray-700',
  sent: 'bg-blue-100 text-blue-700',
  paid: 'bg-green-100 text-green-700',
  overdue: 'bg-red-100 text-red-700',
};

const PDF_BUTTONS: { version: InvoicePdfVersion; label: string; title: string }[] = [
  { version: 'full', label: 'Full', title: 'Full PDF for internal use: every charge line and the hours from each timesheet' },
  { version: 'customer', label: 'Customer', title: 'Client invoice PDF: scope and totals only, no cost breakdown' },
  { version: 'detailed', label: 'Detailed', title: 'Client invoice PDF with every charge line itemized, no hours' },
];

const RATE_SOURCE_LABELS: Record<RateSource, string> = {
  job: "this job's rate",
  estimate: "the estimate's rate",
  default: 'standard rate',
  invoice: "this invoice's rate",
};


export function Invoices() {
  const queryClient = useQueryClient();
  const companyRates = useCompanyRates();
  const { isAdmin, hasFeature } = useAuthStore();
  const showInvoiceTemplates = hasFeature(INVOICE_TEMPLATES_FEATURE);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [step, setStep] = useState<'select' | 'details'>('select');
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [periodStart, setPeriodStart] = useState('');
  const [periodEnd, setPeriodEnd] = useState('');
  const [allowOverlap, setAllowOverlap] = useState(false);

  // Editable form fields
  const [labourAmount, setLabourAmount] = useState(0);
  const [labourHours, setLabourHours] = useState(0);
  const [travelAmount, setTravelAmount] = useState(0);
  const [travelKm, setTravelKm] = useState(0);
  const [materialsAmount, setMaterialsAmount] = useState(0);
  const [inventoryMaterials, setInventoryMaterials] = useState(0);
  const [dumpFee, setDumpFee] = useState(0);
  const [adminFee, setAdminFee] = useState(0);
  const [estimateCharges, setEstimateCharges] = useState<EstimateChargeAmounts>(NO_ESTIMATE_CHARGES);
  const [estimateReference, setEstimateReference] = useState<EstimateCharges | null>(null);
  const [redsealAmount, setRedsealAmount] = useState(0);
  const [kmRate, setKmRate] = useState('');
  const [rate, setRate] = useState(0);
  const [includeHst, setIncludeHst] = useState(true);
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [invoiceStartNumberInput, setInvoiceStartNumberInput] = useState('');
  const [scopeOfWork, setScopeOfWork] = useState('');
  const [notes, setNotes] = useState('');
  const [invoiceNumber, setInvoiceNumber] = useState('');
  const [showTimesheets, setShowTimesheets] = useState(false);
  const [expandedReceipts, setExpandedReceipts] = useState<Record<number, Receipt[]>>({});

  // Edit invoice state
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingInvoice, setEditingInvoice] = useState<Invoice | null>(null);

  // Fetch invoices
  const { data: invoices = [], isLoading: loadingInvoices } = useQuery({
    queryKey: ['invoices'],
    queryFn: () => invoicesApi.list(),
  });

  // Fetch jobs for creation
  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs', 'all'],
    queryFn: () => jobsApi.list(),
  });

  // Fetch preview when job is selected. The period is part of the key: changing either
  // date re-prices the invoice against a different set of timesheets.
  const { data: preview, isFetching: loadingPreview } = useQuery<InvoicePreview>({
    queryKey: ['invoice-preview', selectedJobId, periodStart, periodEnd],
    queryFn: () =>
      invoicesApi.previewForJob(selectedJobId!, {
        period_start: periodStart || undefined,
        period_end: periodEnd || undefined,
      }),
    enabled: !!selectedJobId && step === 'select',
  });

  const { data: jobInvoices = [] } = useQuery<Invoice[]>({
    queryKey: ['invoices-by-job', selectedJobId],
    queryFn: () => invoicesApi.listForJob(selectedJobId!),
    enabled: !!selectedJobId && step === 'select',
  });

  const { data: jobTimesheets = [] } = useQuery<Timesheet[]>({
    queryKey: ['timesheets-by-job', selectedJobId],
    queryFn: () => timesheetsApi.listByJob(selectedJobId!),
    enabled: !!selectedJobId && step === 'details',
  });

  // Note: Form values are populated in handleNext() to avoid overwriting user edits

  // Auto-fetch receipts when the timesheets panel is opened in invoice creation
  useEffect(() => {
    if (!showTimesheets) return;
    const withReceipts = jobTimesheets.filter((ts: Timesheet) => ts.receipt_count > 0);
    if (withReceipts.length === 0) return;
    Promise.all(
      withReceipts.map((ts: Timesheet) =>
        timesheetsApi.getReceipts(ts.id).then((receipts) => ({ id: ts.id, receipts }))
      )
    ).then((results) => {
      setExpandedReceipts((prev) => {
        const next = { ...prev };
        results.forEach(({ id, receipts }) => { next[id] = receipts; });
        return next;
      });
    });
  }, [showTimesheets, jobTimesheets]);

  // Pre-populate scope of work from job description when job is selected
  useEffect(() => {
    if (selectedJobId) {
      const job = jobs.find((j: Job) => j.id === selectedJobId);
      if (job?.details || job?.title) {
        const parts = [job.title, job.details].filter(Boolean);
      setScopeOfWork(parts.join('\n\n'));
      }
    }
  }, [selectedJobId, jobs]);

  // Every job is invoiceable, at any point in its life. A job is billed as many times as
  // it takes, and completing it is a scheduling decision with no bearing on billing.
  const invoiceableJobs = jobs;

  // Calculated totals
  // The Red Seal share is inside labourAmount, so it is not added again.
  const subtotal = labourAmount + travelAmount + materialsAmount + inventoryMaterials + dumpFee + adminFee
    + sumEstimateCharges(estimateCharges);
  const hstAmount = includeHst ? subtotal * companyRates.hstRate : 0;
  const total = subtotal + hstAmount;

  const createMutation = useMutation({
    mutationFn: () =>
      invoicesApi.createForJob(selectedJobId!, {
        invoice_number: invoiceNumber || undefined,
        scope_of_work: scopeOfWork || undefined,
        period_start: periodStart || undefined,
        period_end: periodEnd || undefined,
        allow_overlap: allowOverlap || undefined,
        labour_amount: labourAmount,
        travel_amount: travelAmount,
        materials_amount: materialsAmount,
        inventory_materials: inventoryMaterials,
        dump_fee: dumpFee,
        admin_fee: adminFee,
        ...(showInvoiceTemplates
          ? { ...estimateCharges, redseal_amount: Math.min(redsealAmount, labourAmount) }
          : {}),
        total_labour_hours: labourHours,
        total_distance_km: travelKm,
        km_rate: parseFloat(kmRate) || companyRates.billableKmRate,
        include_hst: includeHst,
        notes: notes || undefined,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['invoices-by-job'] });
      queryClient.invalidateQueries({ queryKey: ['financials'] });
      handleCloseModal();
    },
  });

  const toggleMinHoursMutation = useMutation({
    mutationFn: ({ id, currentOverride }: { id: number; currentOverride: string | null }) =>
      timesheetsApi.update(id, {
        minimum_hours_override: currentOverride === null || parseFloat(currentOverride) > 0 ? 0 : null,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['timesheets-by-job', selectedJobId] });
      queryClient.invalidateQueries({ queryKey: ['financials'] });
      queryClient.invalidateQueries({ queryKey: ['invoice-preview', selectedJobId] });
    },
  });

  const updateStatusMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: Invoice['status'] }) =>
      invoicesApi.updateStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['financials'] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: invoicesApi.delete,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['financials'] });
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: InvoiceUpdate }) =>
      invoicesApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['financials'] });
      handleCloseEditModal();
    },
  });

  const saveStartNumberMutation = useMutation({
    mutationFn: (value: number) => settingsApi.setInvoiceStartNumber(value),
    onSuccess: () => {
      setShowSettingsModal(false);
    },
  });

  const handleOpenSettings = async () => {
    try {
      const data = await settingsApi.getInvoiceStartNumber();
      setInvoiceStartNumberInput(String(data.value));
    } catch {
      setInvoiceStartNumberInput('1');
    }
    setShowSettingsModal(true);
  };

  const handleDownload = async (invoice: Invoice, version: InvoicePdfVersion) => {
    try {
      await invoicesApi.downloadPdfToFile(invoice.id, invoice.invoice_number, version);
    } catch (error) {
      alert('Failed to download PDF');
    }
  };

  const handleDownloadReceipts = async (invoice: Invoice) => {
    try {
      await invoicesApi.downloadReceiptsToFile(invoice.id, invoice.invoice_number);
    } catch {
      alert('Failed to download receipts');
    }
  };

  const handleCloseModal = () => {
    setShowCreateModal(false);
    setStep('select');
    setSelectedJobId(null);
    setPeriodStart('');
    setPeriodEnd('');
    setAllowOverlap(false);
    setLabourAmount(0);
    setLabourHours(0);
    setRate(companyRates.labourRate);
    setTravelAmount(0);
    setTravelKm(0);
    setMaterialsAmount(0);
    setInventoryMaterials(0);
    setDumpFee(0);
    setAdminFee(0);
    setEstimateCharges(NO_ESTIMATE_CHARGES);
    setEstimateReference(null);
    setRedsealAmount(0);
    setKmRate(companyRates.billableKmRate.toFixed(2));
    setIncludeHst(true);
    setScopeOfWork('');
    setNotes('');
    setInvoiceNumber('');
    setShowTimesheets(false);
    setExpandedReceipts({});
  };

  const handleOpenEdit = (invoice: Invoice) => {
    setEditingInvoice(invoice);
    const hours = parseFloat(invoice.total_labour_hours);
    const amount = parseFloat(invoice.labour_amount);
    setLabourHours(hours);
    setLabourAmount(amount);
    setRate(hours > 0 ? Math.round((amount / hours) * 100) / 100 : companyRates.labourRate);
    setTravelAmount(parseFloat(invoice.travel_amount));
    setTravelKm(parseFloat(invoice.total_distance_km));
    setKmRate(parseFloat(invoice.km_rate).toFixed(2));
    setMaterialsAmount(parseFloat(invoice.materials_amount));
    setInventoryMaterials(parseFloat(invoice.inventory_materials));
    setDumpFee(parseFloat(invoice.dump_fee));
    setAdminFee(parseFloat(invoice.admin_fee));
    setEstimateCharges(estimateChargeAmounts(invoice));
    setRedsealAmount(parseFloat(invoice.redseal_amount) || 0);
    setIncludeHst(parseFloat(invoice.hst_amount) > 0);
    setScopeOfWork(invoice.scope_of_work || '');
    setNotes(invoice.notes || '');
    setShowEditModal(true);
  };

  const handleCloseEditModal = () => {
    setShowEditModal(false);
    setEditingInvoice(null);
    setLabourAmount(0);
    setLabourHours(0);
    setRate(companyRates.labourRate);
    setTravelAmount(0);
    setTravelKm(0);
    setMaterialsAmount(0);
    setInventoryMaterials(0);
    setDumpFee(0);
    setAdminFee(0);
    setEstimateCharges(NO_ESTIMATE_CHARGES);
    setEstimateReference(null);
    setRedsealAmount(0);
    setKmRate(companyRates.billableKmRate.toFixed(2));
    setIncludeHst(true);
    setScopeOfWork('');
    setNotes('');
  };

  const handleNext = () => {
    if (selectedJobId && preview) {
      setLabourAmount(parseFloat(preview.labour_amount));
      setLabourHours(parseFloat(preview.labour_hours));
      setTravelAmount(parseFloat(preview.travel_amount));
      setTravelKm(parseFloat(preview.travel_km));
      setMaterialsAmount(parseFloat(preview.materials_amount));
      setInventoryMaterials(parseFloat(preview.inventory_materials));
      setEstimateCharges(estimateChargeAmounts(preview.suggested_charges));
      setEstimateReference(preview.estimate_charges);
      setRedsealAmount(parseFloat(preview.redseal_amount) || 0);
      // Seeded from the resolved rate, not left at the hardcoded default: the form posts
      // this value back, so a job or estimate km rate would otherwise be silently
      // re-priced to the company's standard km rate on submit.
      setKmRate(preview.km_rate);
      const hours = parseFloat(preview.labour_hours);
      const amount = parseFloat(preview.labour_amount);
      setRate(hours > 0 ? Math.round((amount / hours) * 100) / 100 : companyRates.labourRate);
      setInvoiceNumber(preview.invoice_number);
      setStep('details');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Invoices</h1>
        <div className="flex items-center gap-2">
          <button
            onClick={handleOpenSettings}
            className="p-2 text-gray-400 hover:text-gray-600 transition-colors"
            title="Invoice settings"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.066 2.573c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.573 1.066c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.066-2.573c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
            </svg>
          </button>
          <button
            onClick={() => setShowCreateModal(true)}
            className="bg-obatek text-white px-4 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors"
          >
            Create Invoice
          </button>
        </div>
      </div>

      {/* Invoice List */}
      <div className="bg-white rounded-lg shadow">
        {loadingInvoices ? (
          <div className="p-8 text-center text-gray-500">Loading...</div>
        ) : invoices.length === 0 ? (
          <div className="p-8 text-center text-gray-500">
            No invoices yet.{' '}
            <button
              onClick={() => setShowCreateModal(true)}
              className="text-obatek hover:underline"
            >
              Create one
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Invoice #</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Job</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Period</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Date</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Total</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Status</th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {invoices.map((invoice: Invoice) => (
                  <tr key={invoice.id} className="hover:bg-gray-50">
                    <td className="px-4 py-3 text-sm font-medium text-gray-900">
                      {invoice.invoice_number}
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">
                      {invoice.client?.name || invoice.job?.client?.name} - {invoice.job?.title}
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">
                      {formatBillingPeriod(invoice)}
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">
                      {formatDate(invoice.created_date)}
                    </td>
                    <td className="px-4 py-3 text-sm font-medium text-gray-900 text-right">
                      {formatCurrency(invoice.total)}
                    </td>
                    <td className="px-4 py-3 text-center">
                      <select
                        value={invoice.status}
                        onChange={(e) =>
                          updateStatusMutation.mutate({
                            id: invoice.id,
                            status: e.target.value as Invoice['status'],
                          })
                        }
                        className={`text-xs font-medium px-2 py-1 rounded-full border-0 cursor-pointer ${STATUS_COLORS[invoice.status]}`}
                      >
                        <option value="draft">Draft</option>
                        <option value="sent">Sent</option>
                        <option value="paid">Paid</option>
                        <option value="overdue">Overdue</option>
                      </select>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex items-center justify-end gap-2">
                        {showInvoiceTemplates ? PDF_BUTTONS.map(({ version, label, title }) => (
                          <button
                            key={version}
                            onClick={() => handleDownload(invoice, version)}
                            className="text-obatek hover:text-obatek-dark transition-colors text-xs font-medium"
                            title={title}
                          >
                            {label}
                          </button>
                        )) : (
                          <button
                            onClick={() => handleDownload(invoice, 'full')}
                            className="text-obatek hover:text-obatek-dark transition-colors"
                            title="Download PDF"
                          >
                            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                            </svg>
                          </button>
                        )}
                        {isAdmin() && (
                          <button
                            onClick={() => handleDownloadReceipts(invoice)}
                            className="text-gray-500 hover:text-gray-700 transition-colors"
                            title="Download Receipts ZIP"
                          >
                            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8l1 12a2 2 0 002 2h8a2 2 0 002-2L19 8M10 12v4m4-4v4" />
                            </svg>
                          </button>
                        )}
                        <button
                          onClick={() => handleOpenEdit(invoice)}
                          className="text-gray-500 hover:text-gray-700 transition-colors"
                          title="Edit invoice"
                        >
                          <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                          </svg>
                        </button>
                        <button
                          onClick={() => {
                            if (window.confirm('Are you sure you want to delete this invoice?')) {
                              deleteMutation.mutate(invoice.id);
                            }
                          }}
                          className="text-red-400 hover:text-red-600 transition-colors"
                          title="Delete invoice"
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

      {/* Create Invoice Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 bg-black/50 flex items-start justify-center p-4 z-50 overflow-y-auto">
          <div className="bg-white rounded-lg shadow-xl max-w-2xl w-full p-6 my-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-gray-900">
                {step === 'select' ? 'Create Invoice — Select Job' : 'Create Invoice — Review & Edit'}
              </h3>
              <button onClick={handleCloseModal} className="text-gray-400 hover:text-gray-600">
                <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            {createMutation.isError && (
              <div className="bg-red-50 text-red-600 p-3 rounded-lg text-sm mb-4">
                {(createMutation.error as any)?.response?.data?.detail ||
                  'Failed to create invoice. Please try again.'}
              </div>
            )}

            {/* Step 1: Job Selection */}
            {step === 'select' && (
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Select Job</label>
                  <select
                    value={selectedJobId || ''}
                    onChange={(e) => setSelectedJobId(Number(e.target.value) || null)}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                  >
                    <option value="">Choose a job...</option>
                    {invoiceableJobs.map((job: Job) => (
                      <option key={job.id} value={job.id}>
                        {job.client?.name} - {job.title}
                        {job.is_completed ? '' : ' (in progress)'}
                      </option>
                    ))}
                  </select>
                </div>

                {selectedJobId && (
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      Billing Period
                    </label>
                    <div className="grid grid-cols-2 gap-3">
                      <input
                        type="date"
                        value={periodStart}
                        onChange={(e) => setPeriodStart(e.target.value)}
                        className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                      <input
                        type="date"
                        value={periodEnd}
                        onChange={(e) => setPeriodEnd(e.target.value)}
                        className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <p className="text-xs text-gray-500 mt-1">
                      Bills the hours and expenses filed in this range. Leave both blank to bill
                      the whole job.
                    </p>
                  </div>
                )}

                {selectedJobId && jobInvoices.length > 0 && (
                  <div className="bg-gray-50 rounded-lg p-4">
                    <h4 className="text-sm font-semibold text-gray-700 mb-2">
                      Already invoiced ({jobInvoices.length})
                    </h4>
                    <div className="space-y-1 text-sm">
                      {jobInvoices.map((inv: Invoice) => (
                        <div key={inv.id} className="flex justify-between text-gray-600">
                          <span>
                            {inv.invoice_number} - {formatBillingPeriod(inv)}
                          </span>
                          <span className="font-medium">{formatCurrency(inv.total)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {preview && preview.overlapping_invoice_numbers.length > 0 && (
                  <div className="bg-red-50 border border-red-200 rounded-lg p-3 text-sm">
                    <p className="text-red-700 font-medium">
                      This period overlaps {preview.overlapping_invoice_numbers.join(', ')}.
                    </p>
                    <p className="text-red-600 mt-1">
                      Any work already billed there would be billed a second time.
                    </p>
                    <label className="flex items-center gap-2 mt-2 text-red-700">
                      <input
                        type="checkbox"
                        checked={allowOverlap}
                        onChange={(e) => setAllowOverlap(e.target.checked)}
                        className="w-4 h-4"
                      />
                      Bill it again anyway
                    </label>
                  </div>
                )}

                {/* Preview panel */}
                {selectedJobId && (
                  <div className="bg-gray-50 rounded-lg p-4">
                    <h4 className="text-sm font-semibold text-gray-700 mb-2">Auto-Calculated Preview</h4>
                    {loadingPreview ? (
                      <p className="text-sm text-gray-500">Calculating...</p>
                    ) : preview ? (
                      <div className="grid grid-cols-2 gap-2 text-sm">
                        <span className="text-gray-600">Timesheets in period</span>
                        <span className="text-right font-medium">{preview.timesheet_count}</span>
                        <span className="text-gray-600">Labour ({preview.labour_hours} hrs)</span>
                        <span className="text-right font-medium">{formatCurrency(preview.labour_amount)}</span>
                        <span className="text-gray-600">Travel ({preview.travel_km} km)</span>
                        <span className="text-right font-medium">{formatCurrency(preview.travel_amount)}</span>
                        <span className="text-gray-600">Materials</span>
                        <span className="text-right font-medium">{formatCurrency(preview.materials_amount)}</span>
                        <div className="col-span-2 border-t mt-1 pt-1"></div>
                        <span className="text-gray-600">Subtotal</span>
                        <span className="text-right font-medium">{formatCurrency(preview.subtotal)}</span>
                        <span className="text-gray-600">HST (13%)</span>
                        <span className="text-right font-medium">{formatCurrency(preview.hst_amount)}</span>
                        <span className="font-semibold text-gray-900">Total</span>
                        <span className="text-right font-bold text-gray-900">{formatCurrency(preview.total)}</span>
                        <span className="col-span-2 text-xs text-gray-500 border-t pt-2 mt-1">
                          Billing at {formatCurrency(preview.labour_rate)}/hr
                          {' and '}{formatCurrency(preview.km_rate)}/km
                          {' ('}{RATE_SOURCE_LABELS[preview.rate_source]}{')'}
                        </span>
                      </div>
                    ) : null}
                  </div>
                )}

                <div className="flex justify-end gap-3 mt-6">
                  <button
                    onClick={handleCloseModal}
                    className="px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 transition-colors"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleNext}
                    disabled={!selectedJobId || loadingPreview || !preview}
                    className="bg-obatek text-white px-6 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors disabled:opacity-50"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}

            {/* Step 2: Editable Details */}
            {step === 'details' && (
              <div className="space-y-5">
                {/* Invoice Number */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Invoice Number</label>
                  <input
                    type="text"
                    value={invoiceNumber}
                    onChange={(e) => setInvoiceNumber(e.target.value)}
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                  />
                </div>

                {/* Charges */}
                <div>
                  <h4 className="text-sm font-semibold text-gray-900 mb-3">Charges</h4>
                  <div className="space-y-3">
                    <div className="grid grid-cols-3 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Labour Hours</label>
                        <input
                          type="number"
                          step="0.25"
                          value={labourHours}
                          onChange={(e) => {
                            const h = parseFloat(e.target.value) || 0;
                            setLabourHours(h);
                            setLabourAmount(Math.round(h * rate * 100) / 100);
                          }}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Rate ($/hr)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={rate}
                          onChange={(e) => {
                            const r = parseFloat(e.target.value) || 0;
                            setRate(r);
                            setLabourAmount(Math.round(labourHours * r * 100) / 100);
                          }}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Labour Amount ($)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={labourAmount}
                          onChange={(e) => {
                            const a = parseFloat(e.target.value) || 0;
                            setLabourAmount(a);
                            setRate(labourHours > 0 ? Math.round((a / labourHours) * 100) / 100 : 0);
                          }}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                    </div>
                    <div className="grid grid-cols-3 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Travel (km)</label>
                        <input
                          type="number"
                          step="0.1"
                          value={travelKm}
                          onChange={(e) => setTravelKm(parseFloat(e.target.value) || 0)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">KM Rate ($/km)</label>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={kmRate}
                          onChange={(e) => setKmRate(e.target.value)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Travel Amount ($)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={travelAmount}
                          onChange={(e) => setTravelAmount(parseFloat(e.target.value) || 0)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Materials — before tax ($)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={materialsAmount}
                        onChange={(e) => setMaterialsAmount(parseFloat(e.target.value) || 0)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Inventory Materials ($)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={inventoryMaterials}
                          onChange={(e) => setInventoryMaterials(parseFloat(e.target.value) || 0)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">Dump Fee ($)</label>
                        <input
                          type="number"
                          step="0.01"
                          value={dumpFee}
                          onChange={(e) => setDumpFee(parseFloat(e.target.value) || 0)}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Admin Fee ($)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={adminFee}
                        onChange={(e) => setAdminFee(parseFloat(e.target.value) || 0)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    {showInvoiceTemplates && (
                      <>
                      <div>
                        <label htmlFor="invoice-redseal-share" className="block text-xs font-medium text-gray-600 mb-1">Red Seal share of labour ($)</label>
                        <input
                          id="invoice-redseal-share"
                          type="number"
                          step="0.01"
                          min="0"
                          max={labourAmount}
                          value={redsealAmount}
                          onChange={(e) => setRedsealAmount(Math.max(parseFloat(e.target.value) || 0, 0))}
                          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                        />
                        <p className="mt-0.5 text-xs text-gray-400">Already inside the labour amount. The PDF shows it on its own line.</p>
                      </div>
                      <InvoiceEstimateCharges amounts={estimateCharges} onChange={setEstimateCharges} estimate={estimateReference} />
                      </>
                    )}
                  </div>
                </div>

                {/* Timesheets & Receipts */}
                {jobTimesheets.length > 0 && (
                  <div className="border border-gray-200 rounded-lg overflow-hidden">
                    <button
                      type="button"
                      onClick={() => setShowTimesheets(!showTimesheets)}
                      className="w-full flex items-center justify-between px-4 py-3 bg-gray-50 hover:bg-gray-100 transition-colors text-sm font-medium text-gray-700"
                    >
                      <span>Timesheets &amp; Receipts ({jobTimesheets.length})</span>
                      <svg className={`w-4 h-4 transition-transform ${showTimesheets ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                      </svg>
                    </button>
                    {showTimesheets && (
                      <div className="divide-y divide-gray-100">
                        {jobTimesheets.map((ts: Timesheet) => {
                          const hours = parseFloat(ts.hours_worked);
                          const breakHrs = parseFloat(ts.break_duration);
                          const netHours = Math.max(hours - breakHrs, 0);
                          const override = ts.minimum_hours_override;
                          const hasMinimum = override == null || parseFloat(override) > 0;
                          return (
                            <div key={ts.id} className="px-4 py-3">
                              <div className="flex items-center justify-between text-sm">
                                <div className="flex items-center gap-2">
                                  <span className="font-medium text-gray-900">{ts.worker?.name || 'Unknown'}</span>
                                  <button
                                    type="button"
                                    onClick={() => toggleMinHoursMutation.mutate({ id: ts.id, currentOverride: ts.minimum_hours_override ?? null })}
                                    className={`px-2 py-0.5 rounded text-xs font-medium transition-colors ${
                                      hasMinimum
                                        ? 'bg-obatek/10 text-obatek hover:bg-obatek/20'
                                        : 'bg-gray-100 text-gray-500 hover:bg-gray-200'
                                    }`}
                                  >
                                    4hr Min {hasMinimum ? 'ON' : 'OFF'}
                                  </button>
                                </div>
                                <span className="text-gray-500">{formatDate(ts.date)}</span>
                              </div>
                              <div className="mt-1 grid grid-cols-3 gap-2 text-xs text-gray-600">
                                <span>Hours: {hours}h</span>
                                <span>Break: {breakHrs}h</span>
                                <span>Net: {netHours.toFixed(2)}h</span>
                              </div>
                              {(parseFloat(ts.personal_materials) > 0 || parseFloat(ts.company_materials) > 0) && (
                                <div className="mt-1 text-xs text-gray-600">
                                  {parseFloat(ts.personal_materials) > 0 && <span className="mr-3">Materials: ${ts.personal_materials}</span>}
                                  {parseFloat(ts.company_materials) > 0 && <span>Inventory: ${ts.company_materials}</span>}
                                </div>
                              )}
                              {ts.notes && <p className="mt-1 text-xs text-gray-500 italic">{ts.notes}</p>}
                              {ts.receipt_count > 0 && (
                                <div className="mt-2">
                                  {expandedReceipts[ts.id] ? (
                                    <div className="flex flex-wrap gap-2">
                                      {expandedReceipts[ts.id].map((r: Receipt) => (
                                        <a key={r.id} href={r.image_url} target="_blank" rel="noopener noreferrer" className="block">
                                          <div className="w-20 h-20 rounded border border-gray-200 overflow-hidden bg-gray-100">
                                            <img src={r.image_url} alt={r.description || 'Receipt'} className="w-full h-full object-cover" />
                                          </div>
                                          {r.amount && <p className="text-xs text-center text-gray-600 mt-1">${r.amount}</p>}
                                        </a>
                                      ))}
                                    </div>
                                  ) : (
                                    <p className="text-xs text-gray-400">Loading {ts.receipt_count} receipt(s)...</p>
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}

                {/* Live Totals */}
                <div className="bg-gray-50 rounded-lg p-4">
                  <div className="grid grid-cols-2 gap-1 text-sm">
                    <span className="text-gray-600">Subtotal</span>
                    <span className="text-right font-medium">${subtotal.toFixed(2)}</span>
                    <span className="text-gray-600">HST (13%)</span>
                    <span className="text-right font-medium">${hstAmount.toFixed(2)}</span>
                    <span className="font-semibold text-gray-900 pt-1 border-t mt-1">Total Due</span>
                    <span className="text-right font-bold text-gray-900 pt-1 border-t mt-1">${total.toFixed(2)}</span>
                  </div>
                </div>

                {/* HST Toggle */}
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={includeHst}
                    onChange={(e) => setIncludeHst(e.target.checked)}
                    className="w-4 h-4 text-obatek rounded border-gray-300 focus:ring-obatek"
                  />
                  <span className="text-sm text-gray-700">Include HST (13%)</span>
                </label>

                {/* Scope of Work */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Scope of Work</label>
                  <textarea
                    rows={5}
                    value={scopeOfWork}
                    onChange={(e) => setScopeOfWork(e.target.value)}
                    placeholder="Describe the work performed..."
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none resize-y"
                  />
                </div>

                {/* Notes */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Notes (optional)</label>
                  <textarea
                    rows={2}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Additional notes for the invoice..."
                    className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none resize-y"
                  />
                </div>

                {/* Actions */}
                <div className="flex justify-between pt-2">
                  <button
                    onClick={() => setStep('select')}
                    className="px-4 py-2 text-sm text-gray-600 hover:text-gray-900 transition-colors"
                  >
                    Back
                  </button>
                  <div className="flex gap-3">
                    <button
                      onClick={handleCloseModal}
                      className="px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 transition-colors"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={() => createMutation.mutate()}
                      disabled={createMutation.isPending}
                      className="bg-obatek text-white px-6 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors disabled:opacity-50"
                    >
                      {createMutation.isPending ? 'Creating...' : 'Create Invoice'}
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
      {/* Edit Invoice Modal */}
      {showEditModal && editingInvoice && (
        <div className="fixed inset-0 bg-black/50 flex items-start justify-center p-4 z-50 overflow-y-auto">
          <div className="bg-white rounded-lg shadow-xl max-w-2xl w-full p-6 my-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-gray-900">
                Edit Invoice — {editingInvoice.invoice_number}
              </h3>
              <button onClick={handleCloseEditModal} className="text-gray-400 hover:text-gray-600">
                <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            {updateMutation.isError && (
              <div className="bg-red-50 text-red-600 p-3 rounded-lg text-sm mb-4">
                Failed to update invoice. Please try again.
              </div>
            )}

            <div className="space-y-5">
              {/* Charges */}
              <div>
                <h4 className="text-sm font-semibold text-gray-900 mb-3">Charges</h4>
                <div className="space-y-3">
                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Labour Hours</label>
                      <input
                        type="number"
                        step="0.25"
                        value={labourHours}
                        onChange={(e) => {
                          const h = parseFloat(e.target.value) || 0;
                          setLabourHours(h);
                          setLabourAmount(Math.round(h * rate * 100) / 100);
                        }}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Rate ($/hr)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={rate}
                        onChange={(e) => {
                          const r = parseFloat(e.target.value) || 0;
                          setRate(r);
                          setLabourAmount(Math.round(labourHours * r * 100) / 100);
                        }}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Labour Amount ($)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={labourAmount}
                        onChange={(e) => {
                          const a = parseFloat(e.target.value) || 0;
                          setLabourAmount(a);
                          setRate(labourHours > 0 ? Math.round((a / labourHours) * 100) / 100 : 0);
                        }}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Travel (km)</label>
                      <input
                        type="number"
                        step="0.1"
                        value={travelKm}
                        onChange={(e) => setTravelKm(parseFloat(e.target.value) || 0)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">KM Rate ($/km)</label>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        value={kmRate}
                        onChange={(e) => setKmRate(e.target.value)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Travel Amount ($)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={travelAmount}
                        onChange={(e) => setTravelAmount(parseFloat(e.target.value) || 0)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">Materials — before tax ($)</label>
                    <input
                      type="number"
                      step="0.01"
                      value={materialsAmount}
                      onChange={(e) => setMaterialsAmount(parseFloat(e.target.value) || 0)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Inventory Materials ($)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={inventoryMaterials}
                        onChange={(e) => setInventoryMaterials(parseFloat(e.target.value) || 0)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">Dump Fee ($)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={dumpFee}
                        onChange={(e) => setDumpFee(parseFloat(e.target.value) || 0)}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">Admin Fee ($)</label>
                    <input
                      type="number"
                      step="0.01"
                      value={adminFee}
                      onChange={(e) => setAdminFee(parseFloat(e.target.value) || 0)}
                      className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                    />
                  </div>
                  {showInvoiceTemplates && (
                    <>
                    <div>
                      <label htmlFor="invoice-redseal-share" className="block text-xs font-medium text-gray-600 mb-1">Red Seal share of labour ($)</label>
                      <input
                        id="invoice-redseal-share"
                        type="number"
                        step="0.01"
                        min="0"
                        max={labourAmount}
                        value={redsealAmount}
                        onChange={(e) => setRedsealAmount(Math.max(parseFloat(e.target.value) || 0, 0))}
                        className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
                      />
                      <p className="mt-0.5 text-xs text-gray-400">Already inside the labour amount. The PDF shows it on its own line.</p>
                    </div>
                    <InvoiceEstimateCharges amounts={estimateCharges} onChange={setEstimateCharges} />
                    </>
                  )}
                </div>
              </div>

              {/* Live Totals */}
              <div className="bg-gray-50 rounded-lg p-4">
                <div className="grid grid-cols-2 gap-1 text-sm">
                  <span className="text-gray-600">Subtotal</span>
                  <span className="text-right font-medium">${subtotal.toFixed(2)}</span>
                  <span className="text-gray-600">HST (13%)</span>
                  <span className="text-right font-medium">${hstAmount.toFixed(2)}</span>
                  <span className="font-semibold text-gray-900 pt-1 border-t mt-1">Total Due</span>
                  <span className="text-right font-bold text-gray-900 pt-1 border-t mt-1">${total.toFixed(2)}</span>
                </div>
              </div>

              {/* HST Toggle */}
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeHst}
                  onChange={(e) => setIncludeHst(e.target.checked)}
                  className="w-4 h-4 text-obatek rounded border-gray-300 focus:ring-obatek"
                />
                <span className="text-sm text-gray-700">Include HST (13%)</span>
              </label>

              {/* Scope of Work */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Scope of Work</label>
                <textarea
                  rows={5}
                  value={scopeOfWork}
                  onChange={(e) => setScopeOfWork(e.target.value)}
                  placeholder="Describe the work performed..."
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none resize-y"
                />
              </div>

              {/* Notes */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Notes (optional)</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Additional notes for the invoice..."
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none resize-y"
                />
              </div>

              {/* Actions */}
              <div className="flex justify-end gap-3 pt-2">
                <button
                  onClick={handleCloseEditModal}
                  className="px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  onClick={() =>
                    updateMutation.mutate({
                      id: editingInvoice.id,
                      data: {
                        labour_amount: labourAmount,
                        travel_amount: travelAmount,
                        materials_amount: materialsAmount,
                        inventory_materials: inventoryMaterials,
                        dump_fee: dumpFee,
                        admin_fee: adminFee,
                        ...(showInvoiceTemplates
                          ? { ...estimateCharges, redseal_amount: Math.min(redsealAmount, labourAmount) }
                          : {}),
                        total_labour_hours: labourHours,
                        total_distance_km: travelKm,
                        km_rate: parseFloat(kmRate) || companyRates.billableKmRate,
                        scope_of_work: scopeOfWork || undefined,
                        notes: notes || undefined,
                        include_hst: includeHst,
                      },
                    })
                  }
                  disabled={updateMutation.isPending}
                  className="bg-obatek text-white px-6 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors disabled:opacity-50"
                >
                  {updateMutation.isPending ? 'Saving...' : 'Save Changes'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Settings Modal */}
      {showSettingsModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-lg shadow-xl max-w-sm w-full p-6">
            <h3 className="text-lg font-semibold text-gray-900 mb-4">Invoice Settings</h3>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Next invoice number starts at
              </label>
              <input
                type="number"
                min={0}
                value={invoiceStartNumberInput}
                onChange={(e) => setInvoiceStartNumberInput(e.target.value)}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
              />
              <p className="text-xs text-gray-500 mt-1">
                New invoices will use at least this number (e.g., 18 gives INV-2026-0018).
              </p>
            </div>
            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => setShowSettingsModal(false)}
                className="px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={() => saveStartNumberMutation.mutate(parseInt(invoiceStartNumberInput) || 0)}
                disabled={saveStartNumberMutation.isPending}
                className="bg-obatek text-white px-6 py-2 rounded-lg font-medium hover:bg-obatek-dark transition-colors disabled:opacity-50"
              >
                {saveStartNumberMutation.isPending ? 'Saving...' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
