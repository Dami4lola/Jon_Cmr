import api from './client';
import type { Invoice, InvoiceCreate, InvoicePreview, InvoiceUpdate } from '../types';

// full: internal, with the hours from each timesheet. customer: subtotal, HST and total
// only. detailed: the client's itemized Work Estimate layout, every charge line and no hours.
export type InvoicePdfVersion = 'full' | 'customer' | 'detailed';

const PDF_FILENAME_SUFFIX: Record<InvoicePdfVersion, string> = {
  full: '',
  customer: '-Customer',
  detailed: '-Detailed',
};

export const invoicesApi = {
  list: async (params?: {
    skip?: number;
    limit?: number;
    status?: string;
  }): Promise<Invoice[]> => {
    const response = await api.get('/invoices/', { params });
    return response.data;
  },

  get: async (id: number): Promise<Invoice> => {
    const response = await api.get(`/invoices/${id}`);
    return response.data;
  },

  listForJob: async (jobId: number): Promise<Invoice[]> => {
    const response = await api.get(`/invoices/job/${jobId}`);
    return response.data;
  },

  previewForJob: async (
    jobId: number,
    params?: { period_start?: string; period_end?: string }
  ): Promise<InvoicePreview> => {
    const response = await api.get(`/invoices/preview/job/${jobId}`, { params });
    return response.data;
  },

  createForJob: async (jobId: number, data?: InvoiceCreate): Promise<Invoice> => {
    const response = await api.post(`/invoices/job/${jobId}`, data || {});
    return response.data;
  },

  updateStatus: async (id: number, status: Invoice['status']): Promise<Invoice> => {
    const response = await api.put(`/invoices/${id}/status`, { status });
    return response.data;
  },

  update: async (id: number, data: InvoiceUpdate): Promise<Invoice> => {
    const response = await api.patch(`/invoices/${id}`, data);
    return response.data;
  },

  delete: async (id: number): Promise<void> => {
    await api.delete(`/invoices/${id}`);
  },

  downloadPdf: async (id: number, version: InvoicePdfVersion = 'full'): Promise<Blob> => {
    const response = await api.get(`/invoices/${id}/pdf`, {
      params: { version },
      responseType: 'blob',
    });
    return response.data;
  },

  downloadPdfToFile: async (id: number, invoiceNumber: string, version: InvoicePdfVersion = 'full'): Promise<void> => {
    const blob = await invoicesApi.downloadPdf(id, version);
    const filename = `Invoice-${invoiceNumber}${PDF_FILENAME_SUFFIX[version]}.pdf`;

    if ('showSaveFilePicker' in window) {
      try {
        const handle = await (window as any).showSaveFilePicker({
          suggestedName: filename,
          types: [{ description: 'PDF', accept: { 'application/pdf': ['.pdf'] } }],
        });
        const writable = await handle.createWritable();
        await writable.write(blob);
        await writable.close();
        return;
      } catch (e: any) {
        if (e?.name === 'AbortError') return;
      }
    }

    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);
  },

  downloadReceipts: async (id: number): Promise<Blob> => {
    const response = await api.get(`/invoices/${id}/receipts/download`, {
      responseType: 'blob',
    });
    return response.data;
  },

  downloadReceiptsToFile: async (id: number, invoiceNumber: string): Promise<void> => {
    const blob = await invoicesApi.downloadReceipts(id);
    const filename = `Invoice-${invoiceNumber}-receipts.zip`;

    if ('showSaveFilePicker' in window) {
      try {
        const handle = await (window as any).showSaveFilePicker({
          suggestedName: filename,
          types: [{ description: 'ZIP archive', accept: { 'application/zip': ['.zip'] } }],
        });
        const writable = await handle.createWritable();
        await writable.write(blob);
        await writable.close();
        return;
      } catch (e: any) {
        if (e?.name === 'AbortError') return;
      }
    }

    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);
  },
};

export const settingsApi = {
  getInvoiceStartNumber: async (): Promise<{ value: number }> => {
    const response = await api.get('/settings/invoice-start-number');
    return response.data;
  },

  setInvoiceStartNumber: async (value: number): Promise<{ value: number }> => {
    const response = await api.put('/settings/invoice-start-number', { value });
    return response.data;
  },
};
