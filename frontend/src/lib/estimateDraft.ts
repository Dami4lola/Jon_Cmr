import type { ClientCreate } from '../api/clients';
import type { CalculatorDraft } from '../components/EstimateCalculator';

const DRAFT_KEY_PREFIX = 'obatek-estimate-draft:';
export const NEW_ESTIMATE_DRAFT_ID = 'new';

export interface RecipientDraft {
  clientMode: 'existing' | 'prospect';
  selectedClientId: number | null;
  prospectDraft: ClientCreate;
}

export interface EstimateDraft {
  savedAt: number;
  calculator: CalculatorDraft | null;
  recipient: RecipientDraft | null;
}

export function estimateDraftKey(userId: number, estimateId: number | typeof NEW_ESTIMATE_DRAFT_ID): string {
  return `${DRAFT_KEY_PREFIX}${userId}:${estimateId}`;
}

export function loadEstimateDraft(key: string): EstimateDraft | null {
  try {
    const stored = window.localStorage.getItem(key);
    if (!stored) return null;
    const draft = JSON.parse(stored) as EstimateDraft;
    return typeof draft?.savedAt === 'number' ? draft : null;
  } catch {
    return null;
  }
}

export function clearEstimateDraft(key: string) {
  window.localStorage.removeItem(key);
}

function isBlankRecipient(recipient: RecipientDraft | null): boolean {
  if (!recipient) return true;
  const prospectTyped = Object.values(recipient.prospectDraft).some((value) => value?.trim());
  return recipient.selectedClientId === null && !prospectTyped;
}

function writeEstimateDraft(key: string, calculator: CalculatorDraft | null, recipient: RecipientDraft | null) {
  if (!calculator && isBlankRecipient(recipient)) {
    clearEstimateDraft(key);
    return;
  }
  const stored = loadEstimateDraft(key);
  const unchanged = stored
    && JSON.stringify(stored.calculator) === JSON.stringify(calculator)
    && JSON.stringify(stored.recipient) === JSON.stringify(recipient);
  if (unchanged) return;
  try {
    window.localStorage.setItem(key, JSON.stringify({ savedAt: Date.now(), calculator, recipient }));
  } catch {
    // A full localStorage must not break the estimator; the work is still on screen and can be saved.
  }
}

export function storeCalculatorDraft(key: string, calculator: CalculatorDraft | null) {
  writeEstimateDraft(key, calculator, loadEstimateDraft(key)?.recipient ?? null);
}

export function storeRecipientDraft(key: string, recipient: RecipientDraft) {
  writeEstimateDraft(key, loadEstimateDraft(key)?.calculator ?? null, recipient);
}

export function listEstimateDraftIds(userId: number): Set<number> {
  const userPrefix = `${DRAFT_KEY_PREFIX}${userId}:`;
  const estimateIds = new Set<number>();
  for (let index = 0; index < window.localStorage.length; index++) {
    const key = window.localStorage.key(index);
    if (!key?.startsWith(userPrefix)) continue;
    const estimateId = Number(key.slice(userPrefix.length));
    if (Number.isInteger(estimateId)) estimateIds.add(estimateId);
  }
  return estimateIds;
}

export function clearAllEstimateDrafts() {
  const draftKeys: string[] = [];
  for (let index = 0; index < window.localStorage.length; index++) {
    const key = window.localStorage.key(index);
    if (key?.startsWith(DRAFT_KEY_PREFIX)) draftKeys.push(key);
  }
  draftKeys.forEach((key) => window.localStorage.removeItem(key));
}
