import { formatCurrency } from '../lib/utils';
import { ESTIMATE_CHARGE_FIELDS, type EstimateChargeField, type EstimateCharges } from '../types';

export type EstimateChargeAmounts = Record<EstimateChargeField, number>;

const LABELS: Record<EstimateChargeField, string> = {
  scaffolding_amount: 'Scaffolding ($)',
  tooling_amount: 'Tooling / Supplies ($)',
  heavy_equipment_amount: 'Heavy Equipment ($)',
  rental_amount: 'Rental ($)',
  fuel_amount: 'Fuel ($)',
  permits_fee: 'Permit Fee ($)',
  engineering_fee: 'Engineering Fee ($)',
};

export const NO_ESTIMATE_CHARGES: EstimateChargeAmounts = Object.fromEntries(
  ESTIMATE_CHARGE_FIELDS.map((field) => [field, 0])
) as EstimateChargeAmounts;

export function estimateChargeAmounts(charges: EstimateCharges): EstimateChargeAmounts {
  return Object.fromEntries(
    ESTIMATE_CHARGE_FIELDS.map((field) => [field, parseFloat(charges[field]) || 0])
  ) as EstimateChargeAmounts;
}

export function sumEstimateCharges(amounts: EstimateChargeAmounts): number {
  return ESTIMATE_CHARGE_FIELDS.reduce((sum, field) => sum + amounts[field], 0);
}

interface InvoiceEstimateChargesProps {
  amounts: EstimateChargeAmounts;
  onChange: (amounts: EstimateChargeAmounts) => void;
  // The job's estimate figures, shown under each input as a guide.
  estimate?: EstimateCharges | null;
}

/** The estimate's charge lines on an invoice: scaffolding, tooling, equipment, rental, fuel, permit and engineering. */
export function InvoiceEstimateCharges({ amounts, onChange, estimate }: InvoiceEstimateChargesProps) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {ESTIMATE_CHARGE_FIELDS.map((field) => (
        <div key={field}>
          <label htmlFor={`invoice-${field}`} className="block text-xs font-medium text-gray-600 mb-1">
            {LABELS[field]}
          </label>
          <input
            id={`invoice-${field}`}
            type="number"
            step="0.01"
            min="0"
            value={amounts[field]}
            onChange={(e) => onChange({ ...amounts, [field]: Math.max(parseFloat(e.target.value) || 0, 0) })}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none"
          />
          {estimate && parseFloat(estimate[field]) > 0 && (
            <p className="mt-0.5 text-xs text-gray-400">Estimate: {formatCurrency(estimate[field])}</p>
          )}
        </div>
      ))}
    </div>
  );
}
