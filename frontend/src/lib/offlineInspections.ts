import axios from 'axios';
import { inspectionsApi } from '../api/inspections';
import type { InspectionCreate } from '../types';

const OFFLINE_DATABASE_NAME = 'obatek-offline';
const OFFLINE_DATABASE_VERSION = 1;
const PENDING_INSPECTIONS_STORE = 'pending-inspections';

export const pendingInspectionsQueryKey = ['pending-inspections'];

export type InspectionType = 'pre' | 'post';

export interface PendingInspectionPhoto {
  id: string;
  name: string;
  type: string;
  // Stored as bytes rather than a Blob: older iOS Safari loses Blobs kept in IndexedDB.
  bytes: ArrayBuffer;
}

export interface PendingInspection {
  id: string;
  jobId: number;
  type: InspectionType;
  data: InspectionCreate;
  photos: PendingInspectionPhoto[];
  serverInspectionId?: number;
  savedAt: number;
  rejectionReason?: string;
}

export interface PendingInspectionSummary {
  id: string;
  jobId: number;
  type: InspectionType;
  customerName: string;
  photoCount: number;
  isCreatedOnServer: boolean;
  savedAt: number;
  rejectionReason?: string;
}

type SendOutcome =
  | { status: 'sent'; inspectionId: number }
  | { status: 'retry-later' }
  | { status: 'rejected' };

export type InspectionSubmission =
  | { status: 'sent'; inspectionId: number }
  | { status: 'saved-on-device' }
  | { status: 'needs-attention' };

function openOfflineDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(OFFLINE_DATABASE_NAME, OFFLINE_DATABASE_VERSION);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(PENDING_INSPECTIONS_STORE, { keyPath: 'id' });
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

// Resolves only once the transaction commits, so a caller never reports work as saved
// before it is actually on disk.
async function runInPendingInspectionsStore<T>(
  mode: IDBTransactionMode,
  operation: (store: IDBObjectStore) => IDBRequest<T>
): Promise<T> {
  const database = await openOfflineDatabase();
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = database.transaction(PENDING_INSPECTIONS_STORE, mode);
      const request = operation(transaction.objectStore(PENDING_INSPECTIONS_STORE));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  } finally {
    database.close();
  }
}

function putPendingInspection(pending: PendingInspection): Promise<IDBValidKey> {
  return runInPendingInspectionsStore('readwrite', (store) => store.put(pending));
}

function getPendingInspection(id: string): Promise<PendingInspection | undefined> {
  return runInPendingInspectionsStore('readonly', (store) => store.get(id));
}

async function getAllPendingInspections(): Promise<PendingInspection[]> {
  const pendingInspections = await runInPendingInspectionsStore<PendingInspection[]>(
    'readonly',
    (store) => store.getAll()
  );
  return pendingInspections.sort((a, b) => a.savedAt - b.savedAt);
}

export async function discardPendingInspection(id: string): Promise<void> {
  await runInPendingInspectionsStore('readwrite', (store) => store.delete(id));
}

// Without this the browser may clear IndexedDB when the phone runs low on space.
function requestPersistentStorage(): void {
  navigator.storage?.persist?.().catch(() => undefined);
}

function toPendingPhotos(files: File[]): Promise<PendingInspectionPhoto[]> {
  return Promise.all(
    files.map(async (file) => ({
      id: crypto.randomUUID(),
      name: file.name,
      type: file.type,
      bytes: await file.arrayBuffer(),
    }))
  );
}

export async function savePendingInspection(
  jobId: number,
  type: InspectionType,
  data: InspectionCreate,
  files: File[]
): Promise<PendingInspection> {
  const pending: PendingInspection = {
    id: crypto.randomUUID(),
    jobId,
    type,
    data,
    photos: await toPendingPhotos(files),
    savedAt: Date.now(),
  };
  await putPendingInspection(pending);
  requestPersistentStorage();
  return pending;
}

function toSummary(pending: PendingInspection): PendingInspectionSummary {
  return {
    id: pending.id,
    jobId: pending.jobId,
    type: pending.type,
    customerName: pending.data.customer_name,
    photoCount: pending.photos.length,
    isCreatedOnServer: pending.serverInspectionId !== undefined,
    savedAt: pending.savedAt,
    rejectionReason: pending.rejectionReason,
  };
}

export async function listPendingInspectionSummaries(): Promise<PendingInspectionSummary[]> {
  return (await getAllPendingInspections()).map(toSummary);
}

// Signal loss, an expired login and server outages say nothing about the inspection
// itself, so it stays queued for the next attempt instead of being marked as refused.
function shouldRetryLater(error: unknown): boolean {
  if (!axios.isAxiosError(error) || !error.response) return true;
  const status = error.response.status;
  return status === 401 || status === 408 || status === 429 || status >= 500;
}

function rejectionMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'The server refused this inspection.';
}

function isAlreadyCreated(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 400 && rejectionMessage(error).includes('already exists');
}

// A create whose response was lost to bad signal has still gone through, and the server
// allows one inspection of each type per job, so the existing one is ours to add photos to.
async function findExistingInspectionId(pending: PendingInspection, createError: unknown): Promise<number> {
  const inspections = await inspectionsApi.listForJob(pending.jobId);
  const existing = inspections.find((inspection) => inspection.type === pending.type);
  if (!existing) throw createError;
  return existing.id;
}

async function createServerInspection(pending: PendingInspection): Promise<number> {
  try {
    const inspection = await inspectionsApi.create(pending.jobId, pending.type, pending.data);
    return inspection.id;
  } catch (error) {
    if (!isAlreadyCreated(error)) throw error;
    return findExistingInspectionId(pending, error);
  }
}

function toFile(photo: PendingInspectionPhoto): File {
  return new File([photo.bytes], photo.name, { type: photo.type });
}

const inspectionsBeingSent = new Set<string>();

async function sendPendingInspection(pending: PendingInspection): Promise<SendOutcome> {
  let current: PendingInspection = { ...pending, rejectionReason: undefined };
  try {
    if (current.serverInspectionId === undefined) {
      current = { ...current, serverInspectionId: await createServerInspection(current) };
      await putPendingInspection(current);
    }
    // One photo per request, each removed once accepted, so a dropped connection
    // mid-upload never sends the same photo twice.
    while (current.photos.length > 0) {
      await inspectionsApi.uploadPhotos(current.serverInspectionId!, [toFile(current.photos[0])]);
      current = { ...current, photos: current.photos.slice(1) };
      await putPendingInspection(current);
    }
    await discardPendingInspection(current.id);
    return { status: 'sent', inspectionId: current.serverInspectionId! };
  } catch (error) {
    if (shouldRetryLater(error)) return { status: 'retry-later' };
    await putPendingInspection({ ...current, rejectionReason: rejectionMessage(error) });
    return { status: 'rejected' };
  }
}

// Two senders working on the same inspection would create it once and upload its photos twice.
async function sendPendingInspectionOnce(pending: PendingInspection): Promise<SendOutcome> {
  if (inspectionsBeingSent.has(pending.id)) return { status: 'retry-later' };
  inspectionsBeingSent.add(pending.id);
  try {
    return await sendPendingInspection(pending);
  } finally {
    inspectionsBeingSent.delete(pending.id);
  }
}

export async function submitInspection(
  jobId: number,
  type: InspectionType,
  data: InspectionCreate,
  files: File[]
): Promise<InspectionSubmission> {
  const pending = await savePendingInspection(jobId, type, data, files);
  if (!navigator.onLine) return { status: 'saved-on-device' };

  const outcome = await sendPendingInspectionOnce(pending);
  if (outcome.status === 'retry-later') return { status: 'saved-on-device' };
  if (outcome.status === 'rejected') return { status: 'needs-attention' };
  return outcome;
}

export interface PendingInspectionsSendResult {
  sent: number;
  rejected: number;
}

async function sendWaitingInspections(): Promise<PendingInspectionsSendResult> {
  const waiting = (await getAllPendingInspections()).filter((pending) => !pending.rejectionReason);
  const result = { sent: 0, rejected: 0 };
  for (const pending of waiting) {
    const outcome = await sendPendingInspectionOnce(pending);
    if (outcome.status === 'retry-later') break;
    if (outcome.status === 'sent') result.sent++;
    else result.rejected++;
  }
  return result;
}

let sendInProgress: Promise<PendingInspectionsSendResult> | null = null;

export function sendPendingInspections(): Promise<PendingInspectionsSendResult> {
  sendInProgress ??= sendWaitingInspections().finally(() => {
    sendInProgress = null;
  });
  return sendInProgress;
}

// Clearing the refusal first puts the inspection back in the automatic queue, so if there
// is no signal right now it still goes out once there is.
export async function retryPendingInspection(id: string): Promise<SendOutcome['status'] | 'missing'> {
  const pending = await getPendingInspection(id);
  if (!pending) return 'missing';
  const queuedAgain = { ...pending, rejectionReason: undefined };
  await putPendingInspection(queuedAgain);
  return (await sendPendingInspectionOnce(queuedAgain)).status;
}
