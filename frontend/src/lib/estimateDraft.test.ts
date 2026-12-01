import { describe, it, expect, beforeEach } from 'vitest';
import {
  NEW_ESTIMATE_DRAFT_ID,
  clearAllEstimateDrafts,
  estimateDraftKey,
  listEstimateDraftIds,
  loadEstimateDraft,
  storeCalculatorDraft,
  storeRecipientDraft,
  type RecipientDraft,
} from './estimateDraft';
import type { CalculatorDraft } from '../components/EstimateCalculator';

const calculatorDraft = { scopeOfWork: 'Repoint the chimney' } as CalculatorDraft;
const prospectRecipient: RecipientDraft = {
  clientMode: 'prospect',
  selectedClientId: null,
  prospectDraft: { name: 'Jane Prospect', address: '', phone_number: '', email: '' },
};
const blankRecipient: RecipientDraft = {
  clientMode: 'existing',
  selectedClientId: null,
  prospectDraft: { name: '', address: '', phone_number: '', email: '' },
};

beforeEach(() => window.localStorage.clear());

describe('estimate drafts', () => {
  it('keeps calculator work and who the estimate is for under one key', () => {
    const key = estimateDraftKey(5, NEW_ESTIMATE_DRAFT_ID);
    storeCalculatorDraft(key, calculatorDraft);
    storeRecipientDraft(key, prospectRecipient);

    const draft = loadEstimateDraft(key);
    expect(draft?.calculator).toEqual(calculatorDraft);
    expect(draft?.recipient).toEqual(prospectRecipient);
    expect(typeof draft?.savedAt).toBe('number');
  });

  it('removes the draft once neither the calculator nor the recipient holds any work', () => {
    const key = estimateDraftKey(5, NEW_ESTIMATE_DRAFT_ID);
    storeCalculatorDraft(key, calculatorDraft);
    storeRecipientDraft(key, blankRecipient);
    expect(loadEstimateDraft(key)).not.toBeNull();

    storeCalculatorDraft(key, null);
    expect(loadEstimateDraft(key)).toBeNull();
  });

  it('keeps a draft that only records a prospect being typed in', () => {
    const key = estimateDraftKey(5, NEW_ESTIMATE_DRAFT_ID);
    storeRecipientDraft(key, prospectRecipient);
    storeCalculatorDraft(key, null);
    expect(loadEstimateDraft(key)?.recipient).toEqual(prospectRecipient);
  });

  it('keeps the original time when the same work is stored again', () => {
    const key = estimateDraftKey(5, 12);
    window.localStorage.setItem(key, JSON.stringify({ savedAt: 1000, calculator: calculatorDraft, recipient: null }));
    storeCalculatorDraft(key, calculatorDraft);
    expect(loadEstimateDraft(key)?.savedAt).toBe(1000);
  });

  it('treats unreadable storage as no draft', () => {
    const key = estimateDraftKey(5, 12);
    window.localStorage.setItem(key, '{not json');
    expect(loadEstimateDraft(key)).toBeNull();
  });

  it('lists only saved estimates that have drafts for that user', () => {
    storeCalculatorDraft(estimateDraftKey(5, 12), calculatorDraft);
    storeCalculatorDraft(estimateDraftKey(5, NEW_ESTIMATE_DRAFT_ID), calculatorDraft);
    storeCalculatorDraft(estimateDraftKey(9, 30), calculatorDraft);
    expect([...listEstimateDraftIds(5)]).toEqual([12]);
  });

  it('removes every user\'s drafts on logout and leaves other storage alone', () => {
    storeCalculatorDraft(estimateDraftKey(5, 12), calculatorDraft);
    storeCalculatorDraft(estimateDraftKey(9, 30), calculatorDraft);
    window.localStorage.setItem('unrelated', 'kept');
    clearAllEstimateDrafts();
    expect(listEstimateDraftIds(5).size).toBe(0);
    expect(listEstimateDraftIds(9).size).toBe(0);
    expect(window.localStorage.getItem('unrelated')).toBe('kept');
  });
});
