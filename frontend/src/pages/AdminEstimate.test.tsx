import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { AdminEstimate } from './AdminEstimate';
import { estimatesApi } from '../api/estimates';
import { clientsApi } from '../api/clients';
import { useAuthStore } from '../store/authStore';
import type { Estimate, EstimateListItem, QuickQuoteRates, User } from '../types';

vi.mock('../api/estimates', () => ({
  estimatesApi: {
    list: vi.fn(),
    get: vi.fn(),
    getRates: vi.fn(),
    distancePreview: vi.fn(),
    searchMaterials: vi.fn(),
    create: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
    duplicate: vi.fn(),
    downloadPdfToFile: vi.fn(),
  },
}));
vi.mock('../api/clients', () => ({
  clientsApi: { list: vi.fn(), create: vi.fn() },
}));

const SAVED_ESTIMATE = {
  id: 7,
  estimate_number: 'EST-0007',
  client: null,
  job: null,
  client_name_override: null,
  address_override: null,
  scope_of_work: 'Repoint the chimney',
  crew_size: 1,
  techs_traveling: 1,
  distance_km: null,
  redseal_techs: 0,
  redseal_rate: '100.00',
  dump_fee: '0.00',
  permits_fee: '0.00',
  engineering_fee: '0.00',
  admin_fee: '50.00',
  heavy_equipment_rate: '120.00',
  include_admin_fee: true,
  include_hst: true,
  tasks: [],
  equipment_rows: [],
  material_rows: [],
  scaffolding_rows: [],
  tooling_rows: [],
} as unknown as Estimate;

const SAVED_LIST_ROW: EstimateListItem = {
  id: 7,
  estimate_number: 'EST-0007',
  created_date: '2026-11-30',
  status: 'draft',
  job_id: null,
  client_name: null,
  total: '0.00',
};

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>
        <AdminEstimate />
      </QueryClientProvider>
    </MemoryRouter>
  );
}

const scopeBox = () => screen.getByPlaceholderText(/pick up materials/) as HTMLTextAreaElement;
const backToList = () => screen.getByRole('button', { name: /back to estimates/i });

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  useAuthStore.setState({ user: { id: 5, roles: ['manager'] } as unknown as User, isAuthenticated: true });
  vi.mocked(estimatesApi.list).mockResolvedValue([SAVED_LIST_ROW]);
  vi.mocked(estimatesApi.get).mockResolvedValue(SAVED_ESTIMATE);
  vi.mocked(estimatesApi.getRates).mockResolvedValue({} as QuickQuoteRates);
  vi.mocked(clientsApi.list).mockResolvedValue([]);
});

describe('AdminEstimate unsaved work', () => {
  it('brings back a new estimate and its prospect after closing without saving', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole('button', { name: 'New Estimate' }));
    await user.click(screen.getByLabelText('New prospect'));
    await user.type(screen.getByPlaceholderText('Prospect name'), 'Jane Prospect');
    await user.type(scopeBox(), 'Rebuild the porch steps');
    await user.click(backToList());

    expect(await screen.findByText(/Unsaved estimate from/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Resume' }));

    expect(scopeBox().value).toBe('Rebuild the porch steps');
    expect((screen.getByPlaceholderText('Prospect name') as HTMLInputElement).value).toBe('Jane Prospect');
  });

  it('forgets a new estimate that is discarded from the list', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole('button', { name: 'New Estimate' }));
    await user.type(scopeBox(), 'Rebuild the porch steps');
    await user.click(backToList());
    await user.click(await screen.findByRole('button', { name: 'Discard' }));

    expect(screen.queryByText(/Unsaved estimate from/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'New Estimate' }));
    expect(scopeBox().value).toBe('');
  });

  it('marks a saved estimate with unsaved changes and restores or discards them on reopening', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole('button', { name: 'EST-0007' }));
    await user.type(await screen.findByDisplayValue('Repoint the chimney'), ' and flashing');
    await user.click(backToList());

    const row = (await screen.findByRole('button', { name: 'EST-0007' })).closest('tr') as HTMLElement;
    expect(within(row).getByText('Unsaved changes')).toBeInTheDocument();

    await user.click(within(row).getByRole('button', { name: 'EST-0007' }));
    expect(await screen.findByText(/Restored unsaved changes from/)).toBeInTheDocument();
    expect(scopeBox().value).toBe('Repoint the chimney and flashing');

    await user.click(screen.getByRole('button', { name: 'Discard changes' }));
    expect(scopeBox().value).toBe('Repoint the chimney');
    await user.click(backToList());
    expect(await screen.findByRole('button', { name: 'EST-0007' })).toBeInTheDocument();
    expect(screen.queryByText('Unsaved changes')).not.toBeInTheDocument();
  });

  it('leaves no draft behind once the estimate is saved', async () => {
    const user = userEvent.setup();
    vi.mocked(estimatesApi.create).mockResolvedValue(SAVED_ESTIMATE);
    renderPage();

    await user.click(screen.getByRole('button', { name: 'New Estimate' }));
    await user.type(scopeBox(), 'Repoint the chimney');
    await user.click(screen.getByRole('button', { name: 'Save Estimate' }));
    await waitFor(() => expect(estimatesApi.create).toHaveBeenCalled());
    await screen.findByText(/Estimate — EST-0007/);
    await user.click(backToList());

    expect(await screen.findByRole('button', { name: 'EST-0007' })).toBeInTheDocument();
    expect(screen.queryByText(/Unsaved estimate from/)).not.toBeInTheDocument();
    expect(screen.queryByText('Unsaved changes')).not.toBeInTheDocument();
  });
});
