import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Invoices } from './Invoices';
import { invoicesApi } from '../api/invoices';
import { jobsApi } from '../api/jobs';
import { timesheetsApi } from '../api/timesheets';
import { useAuthStore } from '../store/authStore';
import type { Invoice, InvoicePreview, Job, User } from '../types';

vi.mock('../api/invoices', () => ({
  invoicesApi: {
    list: vi.fn(),
    listForJob: vi.fn(),
    previewForJob: vi.fn(),
    createForJob: vi.fn(),
    updateStatus: vi.fn(),
    update: vi.fn(),
    delete: vi.fn(),
    downloadPdfToFile: vi.fn(),
    downloadReceiptsToFile: vi.fn(),
  },
  settingsApi: { getInvoiceStartNumber: vi.fn(), setInvoiceStartNumber: vi.fn() },
}));
vi.mock('../api/jobs', () => ({ jobsApi: { list: vi.fn() } }));
vi.mock('../api/company', () => ({
  useCompanyRates: () => ({ hstRate: 0.13, labourRate: 80, redsealRate: 100, billableKmRate: 1.5 }),
}));
vi.mock('../api/timesheets', () => ({
  timesheetsApi: { listByJob: vi.fn(), getReceipts: vi.fn(), update: vi.fn() },
}));

const NO_CHARGES = {
  scaffolding_amount: '0.00',
  tooling_amount: '0.00',
  heavy_equipment_amount: '0.00',
  rental_amount: '0.00',
  fuel_amount: '0.00',
  permits_fee: '0.00',
  engineering_fee: '0.00',
};

const INVOICE = {
  id: 3,
  job_id: 9,
  invoice_number: 'INV-2026-0003',
  created_date: '2026-12-01',
  subtotal: '1000.00',
  hst_amount: '130.00',
  total: '1130.00',
  status: 'draft',
  labour_amount: '800.00',
  travel_amount: '0.00',
  materials_amount: '0.00',
  inventory_materials: '0.00',
  dump_fee: '0.00',
  admin_fee: '0.00',
  ...NO_CHARGES,
  rental_amount: '200.00',
  redseal_amount: '400.00',
  total_labour_hours: '8.00',
  total_distance_km: '0.00',
  km_rate: '1.50',
  labour_rate: '80.00',
  redseal_rate: '100.00',
  job: { id: 9, title: 'Deck rebuild' },
  client: { id: 1, name: 'Acme' },
} as unknown as Invoice;

const JOB = { id: 9, title: 'Deck rebuild', client: { id: 1, name: 'Acme' }, is_completed: false } as unknown as Job;

const PREVIEW: InvoicePreview = {
  invoice_number: 'INV-2026-0004',
  period_start: null,
  period_end: null,
  timesheet_count: 1,
  labour_hours: '8.00',
  labour_amount: '800.00',
  travel_km: '0.00',
  travel_amount: '0.00',
  materials_amount: '0.00',
  inventory_materials: '0.00',
  admin_fee: '0.00',
  redseal_amount: '800.00',
  subtotal: '800.00',
  hst_amount: '104.00',
  total: '904.00',
  estimate_charges: { ...NO_CHARGES, scaffolding_amount: '500.00' },
  suggested_charges: { ...NO_CHARGES, scaffolding_amount: '500.00' },
  labour_rate: '100.00',
  redseal_rate: '100.00',
  km_rate: '1.50',
  rate_source: 'default',
  overlapping_invoice_numbers: [],
};

const JON_MANAGER = { id: 5, roles: ['manager'], features: ['invoice_templates'] } as unknown as User;
const OTHER_MANAGER = { id: 6, roles: ['manager'], features: [] } as unknown as User;

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>
        <Invoices />
      </QueryClientProvider>
    </MemoryRouter>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuthStore.setState({ user: JON_MANAGER, isAuthenticated: true });
  vi.mocked(invoicesApi.list).mockResolvedValue([INVOICE]);
  vi.mocked(invoicesApi.listForJob).mockResolvedValue([]);
  vi.mocked(invoicesApi.previewForJob).mockResolvedValue(PREVIEW);
  vi.mocked(invoicesApi.createForJob).mockResolvedValue(INVOICE);
  vi.mocked(invoicesApi.update).mockResolvedValue(INVOICE);
  vi.mocked(jobsApi.list).mockResolvedValue([JOB]);
  vi.mocked(timesheetsApi.listByJob).mockResolvedValue([]);
});

describe('Invoice PDF copies', () => {
  it.each([
    ['Full', 'full'],
    ['Customer', 'customer'],
    ['Detailed', 'detailed'],
  ])('downloads the %s copy', async (label, version) => {
    const user = userEvent.setup();
    renderPage();

    const row = (await screen.findByText('INV-2026-0003')).closest('tr') as HTMLElement;
    await user.click(within(row).getByRole('button', { name: label }));

    expect(invoicesApi.downloadPdfToFile).toHaveBeenCalledWith(3, 'INV-2026-0003', version);
  });
});

describe('The estimate charge lines in the invoice builder', () => {
  it('starts from the estimate figures and sends them, with the Red Seal share, on create', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole('button', { name: 'Create Invoice' }));
    const jobPicker = (await screen.findByRole('option', { name: /Deck rebuild/ })).closest('select') as HTMLSelectElement;
    await user.selectOptions(jobPicker, '9');
    await user.click(await screen.findByRole('button', { name: 'Next' }));

    expect(screen.getByLabelText('Scaffolding ($)')).toHaveValue(500);
    expect(screen.getByText('Estimate: $500.00')).toBeInTheDocument();
    expect(screen.getByLabelText('Red Seal share of labour ($)')).toHaveValue(800);

    await user.clear(screen.getByLabelText('Rental ($)'));
    await user.type(screen.getByLabelText('Rental ($)'), '150');
    expect(screen.getByText('$1450.00')).toBeInTheDocument();

    const createButtons = screen.getAllByRole('button', { name: 'Create Invoice' });
    await user.click(createButtons[createButtons.length - 1]);

    expect(invoicesApi.createForJob).toHaveBeenCalledWith(9, expect.objectContaining({
      scaffolding_amount: 500,
      rental_amount: 150,
      redseal_amount: 800,
    }));
  });

  it('loads and saves the lines when editing an invoice', async () => {
    const user = userEvent.setup();
    renderPage();

    const row = (await screen.findByText('INV-2026-0003')).closest('tr') as HTMLElement;
    await user.click(within(row).getByTitle('Edit invoice'));

    expect(screen.getByLabelText('Rental ($)')).toHaveValue(200);
    expect(screen.getByLabelText('Red Seal share of labour ($)')).toHaveValue(400);

    await user.clear(screen.getByLabelText('Fuel ($)'));
    await user.type(screen.getByLabelText('Fuel ($)'), '40');
    await user.click(screen.getByRole('button', { name: 'Save Changes' }));

    expect(invoicesApi.update).toHaveBeenCalledWith(3, expect.objectContaining({
      rental_amount: 200,
      fuel_amount: 40,
      redseal_amount: 400,
    }));
  });
});

describe('A company without the invoice copies feature', () => {
  beforeEach(() => {
    useAuthStore.setState({ user: OTHER_MANAGER, isAuthenticated: true });
  });

  it('keeps the single PDF button', async () => {
    const user = userEvent.setup();
    renderPage();

    const row = (await screen.findByText('INV-2026-0003')).closest('tr') as HTMLElement;
    expect(within(row).queryByRole('button', { name: 'Detailed' })).not.toBeInTheDocument();
    await user.click(within(row).getByTitle('Download PDF'));

    expect(invoicesApi.downloadPdfToFile).toHaveBeenCalledWith(3, 'INV-2026-0003', 'full');
  });

  it('shows no estimate charge lines in the builder and sends none', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole('button', { name: 'Create Invoice' }));
    const jobPicker = (await screen.findByRole('option', { name: /Deck rebuild/ })).closest('select') as HTMLSelectElement;
    await user.selectOptions(jobPicker, '9');
    await user.click(await screen.findByRole('button', { name: 'Next' }));

    expect(screen.queryByLabelText('Scaffolding ($)')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Red Seal share of labour ($)')).not.toBeInTheDocument();
    const createButtons = screen.getAllByRole('button', { name: 'Create Invoice' });
    await user.click(createButtons[createButtons.length - 1]);

    const sent = vi.mocked(invoicesApi.createForJob).mock.calls[0][1];
    expect(sent).not.toHaveProperty('scaffolding_amount');
    expect(sent).not.toHaveProperty('redseal_amount');
  });
});
