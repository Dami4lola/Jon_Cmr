import 'fake-indexeddb/auto';
import { IDBFactory } from 'fake-indexeddb';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

const inspectionsApiMock = vi.hoisted(() => ({
  create: vi.fn(),
  listForJob: vi.fn(),
  uploadPhotos: vi.fn(),
}));
vi.mock('../api/inspections', () => ({ inspectionsApi: inspectionsApiMock }));

import {
  listPendingInspectionSummaries,
  retryPendingInspection,
  sendPendingInspections,
  submitInspection,
} from './offlineInspections';
import type { InspectionCreate } from '../types';

const inspectionData: InspectionCreate = {
  date: '2026-12-05',
  customer_name: 'Pat Client',
  is_company_truck_required: false,
  existing_damage_notes: 'Scuffed baseboard by the stairs',
};

const photo = (name: string, content: string) => new File([content], name, { type: 'image/jpeg' });

const networkError = () => Object.assign(new Error('Network Error'), { isAxiosError: true });
const httpError = (status: number, detail: string) =>
  Object.assign(new Error(detail), { isAxiosError: true, response: { status, data: { detail } } });

function setOnline(online: boolean) {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(online);
}

async function uploadedPhotoNames() {
  return inspectionsApiMock.uploadPhotos.mock.calls.map(([, files]) => (files as File[]).map((file) => file.name));
}

describe('inspections saved offline', () => {
  beforeEach(() => {
    globalThis.indexedDB = new IDBFactory();
    inspectionsApiMock.create.mockReset();
    inspectionsApiMock.listForJob.mockReset();
    inspectionsApiMock.uploadPhotos.mockReset();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('keeps the inspection and its photos on the device when there is no signal', async () => {
    setOnline(false);

    const submission = await submitInspection(7, 'pre', inspectionData, [photo('front.jpg', 'a'), photo('back.jpg', 'b')]);

    expect(submission).toEqual({ status: 'saved-on-device' });
    expect(inspectionsApiMock.create).not.toHaveBeenCalled();
    expect(await listPendingInspectionSummaries()).toMatchObject([
      { jobId: 7, type: 'pre', customerName: 'Pat Client', photoCount: 2, isCreatedOnServer: false },
    ]);
  });

  it('sends straight away when online, one photo per upload, and clears the device copy', async () => {
    setOnline(true);
    inspectionsApiMock.create.mockResolvedValue({ id: 41 });
    inspectionsApiMock.uploadPhotos.mockResolvedValue([]);

    const submission = await submitInspection(7, 'pre', inspectionData, [photo('front.jpg', 'a'), photo('back.jpg', 'b')]);

    expect(submission).toEqual({ status: 'sent', inspectionId: 41 });
    expect(inspectionsApiMock.create).toHaveBeenCalledWith(7, 'pre', inspectionData, { background: true });
    expect(await uploadedPhotoNames()).toEqual([['front.jpg'], ['back.jpg']]);
    expect(await listPendingInspectionSummaries()).toEqual([]);
  });

  it('sends the photo bytes that were saved on the device', async () => {
    setOnline(false);
    await submitInspection(7, 'post', inspectionData, [photo('damage.jpg', 'photo-bytes')]);
    setOnline(true);
    inspectionsApiMock.create.mockResolvedValue({ id: 42 });
    inspectionsApiMock.uploadPhotos.mockResolvedValue([]);

    await sendPendingInspections();

    const [inspectionId, files] = inspectionsApiMock.uploadPhotos.mock.calls[0] as [number, File[]];
    expect(inspectionId).toBe(42);
    expect(files[0].type).toBe('image/jpeg');
    expect(new TextDecoder().decode(await files[0].arrayBuffer())).toBe('photo-bytes');
  });

  it('falls back to the device when the signal is too weak for the request to finish', async () => {
    setOnline(true);
    inspectionsApiMock.create.mockRejectedValue(networkError());

    const submission = await submitInspection(7, 'pre', inspectionData, []);

    expect(submission).toEqual({ status: 'saved-on-device' });
    expect(await listPendingInspectionSummaries()).toHaveLength(1);
  });

  it('resumes with the remaining photos after the signal drops mid-upload, without creating it twice', async () => {
    setOnline(true);
    inspectionsApiMock.create.mockResolvedValue({ id: 43 });
    inspectionsApiMock.uploadPhotos.mockResolvedValueOnce([]).mockRejectedValueOnce(networkError());
    await submitInspection(7, 'pre', inspectionData, [photo('one.jpg', '1'), photo('two.jpg', '2'), photo('three.jpg', '3')]);

    expect(await listPendingInspectionSummaries()).toMatchObject([{ photoCount: 2, isCreatedOnServer: true }]);

    inspectionsApiMock.uploadPhotos.mockReset().mockResolvedValue([]);
    await sendPendingInspections();

    expect(inspectionsApiMock.create).toHaveBeenCalledTimes(1);
    expect(await uploadedPhotoNames()).toEqual([['two.jpg'], ['three.jpg']]);
    expect(await listPendingInspectionSummaries()).toEqual([]);
  });

  it('adds the photos to the inspection the server already has when the first response was lost', async () => {
    setOnline(false);
    await submitInspection(7, 'pre', inspectionData, [photo('front.jpg', 'a')]);
    setOnline(true);
    inspectionsApiMock.create.mockRejectedValue(httpError(400, 'Pre-inspection already exists for this job'));
    inspectionsApiMock.listForJob.mockResolvedValue([{ id: 44, type: 'pre' }]);
    inspectionsApiMock.uploadPhotos.mockResolvedValue([]);

    expect(await sendPendingInspections()).toEqual({ sent: 1, rejected: 0 });
    expect(inspectionsApiMock.uploadPhotos).toHaveBeenCalledWith(44, expect.any(Array), { background: true });
  });

  it('keeps an inspection the server refuses, with the reason, instead of deleting it', async () => {
    setOnline(false);
    await submitInspection(7, 'pre', inspectionData, [photo('front.jpg', 'a')]);
    setOnline(true);
    inspectionsApiMock.create.mockRejectedValue(httpError(403, 'Not assigned to this job'));

    expect(await sendPendingInspections()).toEqual({ sent: 0, rejected: 1 });
    expect(await listPendingInspectionSummaries()).toMatchObject([
      { rejectionReason: 'Not assigned to this job', photoCount: 1 },
    ]);

    await sendPendingInspections();
    expect(inspectionsApiMock.create).toHaveBeenCalledTimes(1);
  });

  it('sends a refused inspection again when the worker asks to', async () => {
    setOnline(false);
    await submitInspection(7, 'pre', inspectionData, []);
    setOnline(true);
    inspectionsApiMock.create.mockRejectedValueOnce(httpError(403, 'Not assigned to this job'));
    await sendPendingInspections();
    const [refused] = await listPendingInspectionSummaries();
    inspectionsApiMock.create.mockResolvedValue({ id: 45 });

    expect(await retryPendingInspection(refused.id)).toBe('sent');
    expect(await listPendingInspectionSummaries()).toEqual([]);
  });

  it('waits for the next login rather than marking an expired session as refused', async () => {
    setOnline(false);
    await submitInspection(7, 'pre', inspectionData, []);
    setOnline(true);
    inspectionsApiMock.create.mockRejectedValue(httpError(401, 'Could not validate credentials'));

    expect(await sendPendingInspections()).toEqual({ sent: 0, rejected: 0 });
    const [waiting] = await listPendingInspectionSummaries();
    expect(waiting.rejectionReason).toBeUndefined();
  });
});
