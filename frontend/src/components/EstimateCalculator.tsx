import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { estimatesApi, type EstimatePdfVersion } from '../api/estimates';
import { clientsApi, type ClientCreate } from '../api/clients';
import { blankIfZero, formatCurrency, nextAutoFilledAddress, shouldLookupDistance } from '../lib/utils';
import type { Estimate, EstimatePayload, EstimatePhaseKey, MaterialSearchResult, ScaffoldingComponentKey } from '../types';

interface EstimateCalculatorProps {
  initialAddress?: string;
  initialEstimate?: Estimate;
  jobId?: number | null;
  clientId?: number | null;
  pendingProspect?: ClientCreate | null;
  onApply?: (total: number) => void;
  onSaved?: (estimate: Estimate) => void;
  onClose: () => void;
  initialDraft?: CalculatorDraft;
  onDraftChange?: (draft: CalculatorDraft | null) => void;
}

interface TaskRow {
  id: number;
  phase: EstimatePhaseKey;
  description: string;
  hours: number;
  usesHeavyEquipment: boolean;
  usesRedseal: boolean;
}

interface EquipmentRow {
  id: number;
  category: 'heavy' | 'ownedRental' | 'scaffolding' | 'rentalVillage' | 'fuel';
  desc: string;
  rate: number;
  unit: string;
  qty: number;
  markup: number;
}

interface MaterialRow {
  id: number;
  desc: string;
  qty: number;
  unitCost: number;
}

interface ScaffoldingRow {
  id: number;
  component: ScaffoldingComponentKey;
  rate: number;
  qty: number;
}

interface ToolingRow {
  id: number;
  desc: string;
  qty: number;
  unitCost: number;
}

let rowIdCounter = 1;
function nextId() {
  return rowIdCounter++;
}

function useDebouncedValue(value: string, delayMs: number) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const handle = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(handle);
  }, [value, delayMs]);
  return debounced;
}

const EQUIPMENT_DEFAULTS: Record<EquipmentRow['category'], { desc: string; rate: number; unit: string }> = {
  heavy: { desc: 'Mini excavator', rate: 120, unit: 'per hour' },
  ownedRental: { desc: 'Wood chipper', rate: 150, unit: 'per day' },
  scaffolding: { desc: 'Scaffolding', rate: 0, unit: 'per job (custom)' },
  rentalVillage: { desc: 'Outside rental item', rate: 0, unit: 'rental village rate' },
  fuel: { desc: 'Fuel for tools/equipment', rate: 0, unit: 'flat charge' },
};

const CATEGORY_LABELS: Record<EquipmentRow['category'], string> = {
  heavy: 'Heavy equipment',
  ownedRental: 'Owned rental (day rate)',
  scaffolding: 'Scaffolding',
  rentalVillage: 'Outside rental',
  fuel: 'Fuel',
};

const PHASES: { key: EstimatePhaseKey; label: string }[] = [
  { key: 'preplanning', label: 'Preplanning' },
  { key: 'build', label: 'The Build' },
  { key: 'finishing', label: 'Finishing' },
];

const SCAFFOLDING_LABELS: Record<ScaffoldingComponentKey, string> = {
  frame: 'Frames (incl. crossers)',
  crosser: 'Crossers',
  jack: 'Jacks',
  plank: 'Planks',
};

// The rate is the business's standing per-unit day price, so it is filled in for real -
// as a placeholder it read as priced while the line billed $0. The quantity changes
// every job, so it stays a placeholder with nothing to clear before typing. Crossers are
// billed as part of the Frame line's cost, not a separate line (business rule) - "crosser"
// stays a valid component so older saved estimates with a standalone crosser row still
// load and display correctly.
const SCAFFOLDING_DEFAULTS: Record<ScaffoldingComponentKey, { rate: number; qty: number }> = {
  frame: { rate: 1, qty: 40 },
  crosser: { rate: 0, qty: 56 },
  jack: { rate: 2, qty: 20 },
  plank: { rate: 3, qty: 35 },
};

const NEW_ESTIMATE_SCAFFOLDING_COMPONENTS: ScaffoldingComponentKey[] = ['frame', 'jack', 'plank'];

const PROSPECT_ADDRESS_REQUIRED =
  'Add an address for the new client - it is the site the crew drives to.';

const PROSPECT_CONTACT_REQUIRED =
  'Add a phone number or an email for the new client - one or the other, so they can be reached.';

function defaultScaffoldingRows(): ScaffoldingRow[] {
  return NEW_ESTIMATE_SCAFFOLDING_COMPONENTS.map((component) => ({
    id: nextId(), component, rate: SCAFFOLDING_DEFAULTS[component].rate, qty: 0,
  }));
}

// The business always does the same prep/wrap-up tasks - seeded here so a
// new estimate doesn't start with an empty Preplanning/Finishing phase.
function defaultTasks(): TaskRow[] {
  const seeds: { phase: EstimatePhaseKey; description: string }[] = [
    { phase: 'preplanning', description: 'Pick up materials' },
    { phase: 'preplanning', description: 'Unload tools/supplies' },
    { phase: 'finishing', description: 'Clean up site' },
    { phase: 'finishing', description: 'Pack up tools/supplies' },
    { phase: 'finishing', description: 'Dump run garbage' },
  ];
  return seeds.map((s) => ({
    id: nextId(), phase: s.phase, description: s.description, hours: 0, usesHeavyEquipment: false, usesRedseal: false,
  }));
}

const inputClass =
  'w-full px-2 py-1.5 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-obatek focus:border-transparent outline-none';

function tasksFromEstimate(estimate?: Estimate): TaskRow[] {
  if (!estimate) return [];
  return [...estimate.tasks]
    .sort((a, b) => (a.phase === b.phase ? a.sort_order - b.sort_order : 0))
    .map((t) => ({
      id: nextId(), phase: t.phase, description: t.description,
      hours: parseFloat(t.hours), usesHeavyEquipment: t.uses_heavy_equipment, usesRedseal: t.uses_redseal,
    }));
}

function equipmentFromEstimate(estimate?: Estimate): EquipmentRow[] {
  if (!estimate) return [];
  return estimate.equipment_rows.map((r) => ({
    id: nextId(), category: r.category, desc: r.description,
    rate: parseFloat(r.rate), unit: r.unit, qty: parseFloat(r.quantity), markup: parseFloat(r.markup_pct),
  }));
}

function materialsFromEstimate(estimate?: Estimate): MaterialRow[] {
  if (!estimate) return [];
  return estimate.material_rows.map((r) => ({
    id: nextId(), desc: r.description, qty: parseFloat(r.quantity), unitCost: parseFloat(r.unit_cost),
  }));
}

function scaffoldingFromEstimate(estimate?: Estimate): ScaffoldingRow[] {
  if (!estimate) return [];
  return estimate.scaffolding_rows.map((r) => ({
    id: nextId(), component: r.component, rate: parseFloat(r.rate_per_day), qty: parseFloat(r.quantity),
  }));
}

// Only rows with a quantity are saved, and there is no "add a line" button for scaffolding
// the way there is for materials - so every missing component is seeded back or it could
// never be added to a reopened estimate. Zero-quantity rows on older estimates count as
// missing, otherwise they would reopen without the standing rate.
function scaffoldingRowsForCalculator(estimate?: Estimate): ScaffoldingRow[] {
  const savedRows = scaffoldingFromEstimate(estimate).filter((row) => row.qty > 0);
  const missingRows = defaultScaffoldingRows().filter(
    (row) => !savedRows.some((savedRow) => savedRow.component === row.component)
  );
  const componentOrder = Object.keys(SCAFFOLDING_LABELS);
  return [...savedRows, ...missingRows].sort(
    (a, b) => componentOrder.indexOf(a.component) - componentOrder.indexOf(b.component)
  );
}

function toolingFromEstimate(estimate?: Estimate): ToolingRow[] {
  if (!estimate) return [];
  return estimate.tooling_rows.map((r) => ({
    id: nextId(), desc: r.description, qty: parseFloat(r.quantity), unitCost: parseFloat(r.unit_cost),
  }));
}

export interface CalculatorDraft {
  scopeOfWork: string;
  tasks: TaskRow[];
  crewSize: number;
  techsTraveling: number;
  linkTravelToCrew: boolean;
  address: string;
  distanceKm: number | null;
  kmPinned: boolean;
  equipmentRows: EquipmentRow[];
  materialRows: MaterialRow[];
  nonHomeDepotMaterialRows: MaterialRow[];
  scaffoldingRows: ScaffoldingRow[];
  toolingRows: ToolingRow[];
  dumpFee: number;
  permitsFee: number;
  engineeringFee: number;
  heavyEquipmentRate: number;
  redsealTechs: number;
  redsealRate: number;
  linkRedsealToCrew: boolean;
  includeAdmin: boolean;
  adminFee: number;
  includeHst: boolean;
}

interface FreshCalculatorInputs {
  initialEstimate?: Estimate;
  initialAddress?: string;
  defaultAdminFee: number;
  defaultRedsealRate: number;
}

function freshCalculatorState({
  initialEstimate,
  initialAddress,
  defaultAdminFee,
  defaultRedsealRate,
}: FreshCalculatorInputs): CalculatorDraft {
  return {
    scopeOfWork: initialEstimate?.scope_of_work || '',
    tasks: initialEstimate ? tasksFromEstimate(initialEstimate) : defaultTasks(),
    crewSize: initialEstimate?.crew_size ?? 1,
    techsTraveling: initialEstimate?.techs_traveling ?? 1,
    linkTravelToCrew: !initialEstimate,
    address: initialEstimate?.address_override || initialAddress || '',
    distanceKm: initialEstimate?.distance_km != null ? parseFloat(initialEstimate.distance_km) : null,
    kmPinned: false,
    equipmentRows: equipmentFromEstimate(initialEstimate),
    materialRows: materialsFromEstimate(initialEstimate),
    // Separate section for items not on Home Depot's site / inventory items -
    // no autocomplete search, just plain description/qty/unit-cost. Both lists
    // are combined into one flat material_rows array on save (see buildPayload)
    // since the backend doesn't distinguish where a material line came from -
    // reopening an existing estimate loads everything into the Home Depot list.
    nonHomeDepotMaterialRows: [],
    scaffoldingRows: scaffoldingRowsForCalculator(initialEstimate),
    toolingRows: toolingFromEstimate(initialEstimate),
    dumpFee: initialEstimate ? parseFloat(initialEstimate.dump_fee) : 0,
    permitsFee: initialEstimate ? parseFloat(initialEstimate.permits_fee) : 0,
    engineeringFee: initialEstimate ? parseFloat(initialEstimate.engineering_fee) : 0,
    heavyEquipmentRate: initialEstimate ? parseFloat(initialEstimate.heavy_equipment_rate) : 120,
    redsealTechs: initialEstimate?.redseal_techs ?? 0,
    redsealRate: initialEstimate ? parseFloat(initialEstimate.redseal_rate) : defaultRedsealRate,
    // Deliberately off for a new estimate, unlike the travel link above. Most jobs mix
    // Red Seal and ordinary work, and linking to crew size billed the whole crew at the
    // Red Seal rate the moment a single task was tagged.
    linkRedsealToCrew: false,
    includeAdmin: initialEstimate?.include_admin_fee ?? true,
    adminFee: initialEstimate ? parseFloat(initialEstimate.admin_fee) : defaultAdminFee,
    includeHst: initialEstimate?.include_hst ?? true,
  };
}

// Rows restored from a draft keep the ids they were saved with, so rows added after
// restoring must be numbered past them or two rows would edit as one.
function reserveRestoredRowIds(draft: CalculatorDraft) {
  const restoredRows = [
    ...draft.tasks, ...draft.equipmentRows, ...draft.materialRows,
    ...draft.nonHomeDepotMaterialRows, ...draft.scaffoldingRows, ...draft.toolingRows,
  ];
  rowIdCounter = Math.max(rowIdCounter, ...restoredRows.map((row) => row.id + 1));
}

// Row ids are handed out afresh on every mount, so they say nothing about whether the
// estimate itself changed.
function comparableDraft(draft: CalculatorDraft): string {
  return JSON.stringify(draft, (key, value) => (key === 'id' ? undefined : value));
}

export function EstimateCalculator({
  initialAddress,
  initialEstimate,
  jobId,
  clientId,
  pendingProspect,
  onApply,
  onSaved,
  onClose,
  initialDraft,
  onDraftChange,
}: EstimateCalculatorProps) {
  const { data: rates } = useQuery({
    queryKey: ['estimate-rates'],
    queryFn: estimatesApi.getRates,
    staleTime: 5 * 60 * 1000,
    retry: false,
  });

  const labourRate = rates ? parseFloat(rates.labour_rate) : 80;
  const kmRate = rates ? parseFloat(rates.km_rate) : 1.5;
  const hstRate = rates ? parseFloat(rates.hst_rate) : 0.13;
  const defaultAdminFee = rates ? parseFloat(rates.admin_fee) : 50;
  const defaultRedsealRate = rates ? parseFloat(rates.redseal_rate) : 100;

  const [estimateId, setEstimateId] = useState<number | null>(initialEstimate?.id ?? null);
  const [estimateNumber, setEstimateNumber] = useState<string | null>(initialEstimate?.estimate_number ?? null);

  const freshState = () =>
    freshCalculatorState({ initialEstimate, initialAddress, defaultAdminFee, defaultRedsealRate });
  const [openingState] = useState<CalculatorDraft>(() => {
    if (!initialDraft) return freshState();
    reserveRestoredRowIds(initialDraft);
    return initialDraft;
  });
  // What the calculator shows when opened afresh, or as last saved. Anything that
  // differs from it is unsaved work and is reported through onDraftChange.
  const [baseline, setBaseline] = useState<CalculatorDraft>(() => (initialDraft ? freshState() : openingState));

  const [scopeOfWork, setScopeOfWork] = useState(openingState.scopeOfWork);
  const [tasks, setTasks] = useState<TaskRow[]>(openingState.tasks);
  const [crewSize, setCrewSize] = useState(openingState.crewSize);
  const [techsTraveling, setTechsTraveling] = useState(openingState.techsTraveling);
  const [linkTravelToCrew, setLinkTravelToCrew] = useState(openingState.linkTravelToCrew);

  const seedAddress = initialEstimate?.address_override || initialAddress || '';
  const [address, setAddress] = useState(openingState.address);
  // initialAddress arrives after mount on the Estimates page, where the calculator
  // renders beside the client picker - so the field has to follow the prop, not just
  // seed from it. The ref remembers what was auto-filled so a typed address survives.
  const autoFilledAddress = useRef(seedAddress);

  useEffect(() => {
    const incoming = initialAddress || '';
    if (!incoming) return;
    setAddress((current) => nextAutoFilledAddress(current, incoming, autoFilledAddress.current));
    autoFilledAddress.current = incoming;
  }, [initialAddress]);
  const [distanceKm, setDistanceKm] = useState<number | null>(openingState.distanceKm);
  const [distanceLoading, setDistanceLoading] = useState(false);
  const [distanceError, setDistanceError] = useState<string | null>(null);
  // A saved estimate's km is manager-tuned for staging yards and ferries, and the
  // backend carries it through to the job rather than re-measuring, so reopening one
  // must not quietly re-query and overwrite it. Editing the address still does.
  const lastLookedUpAddress = useRef(openingState.distanceKm != null ? openingState.address : '');
  const kmPinned = useRef(openingState.kmPinned);
  const pendingLookupAddress = useRef('');
  const debouncedAddress = useDebouncedValue(address, 800);

  const [equipmentRows, setEquipmentRows] = useState<EquipmentRow[]>(openingState.equipmentRows);
  const [materialRows, setMaterialRows] = useState<MaterialRow[]>(openingState.materialRows);
  const [nonHomeDepotMaterialRows, setNonHomeDepotMaterialRows] = useState<MaterialRow[]>(
    openingState.nonHomeDepotMaterialRows
  );
  const [scaffoldingRows, setScaffoldingRows] = useState<ScaffoldingRow[]>(openingState.scaffoldingRows);
  const [toolingRows, setToolingRows] = useState<ToolingRow[]>(openingState.toolingRows);
  const [activeSearchRowId, setActiveSearchRowId] = useState<number | null>(null);

  const [dumpFee, setDumpFee] = useState(openingState.dumpFee);
  const [permitsFee, setPermitsFee] = useState(openingState.permitsFee);
  const [engineeringFee, setEngineeringFee] = useState(openingState.engineeringFee);
  const [heavyEquipmentRate, setHeavyEquipmentRate] = useState(openingState.heavyEquipmentRate);
  const [redsealTechs, setRedsealTechs] = useState(openingState.redsealTechs);
  const [redsealRate, setRedsealRate] = useState(openingState.redsealRate);
  const [linkRedsealToCrew, setLinkRedsealToCrew] = useState(openingState.linkRedsealToCrew);
  const [includeAdmin, setIncludeAdmin] = useState(openingState.includeAdmin);
  const [adminFee, setAdminFee] = useState(openingState.adminFee);
  const [includeHst, setIncludeHst] = useState(openingState.includeHst);

  // The rates load after mount. A new estimate takes them as its defaults, but a restored
  // draft keeps the fees that were typed into it.
  useEffect(() => {
    if (initialEstimate) return;
    setBaseline((current) => ({ ...current, adminFee: defaultAdminFee }));
    if (!initialDraft) setAdminFee(defaultAdminFee);
  }, [defaultAdminFee, initialEstimate, initialDraft]);

  useEffect(() => {
    if (initialEstimate) return;
    setBaseline((current) => ({ ...current, redsealRate: defaultRedsealRate }));
    if (!initialDraft) setRedsealRate(defaultRedsealRate);
  }, [defaultRedsealRate, initialEstimate, initialDraft]);

  useEffect(() => {
    if (linkTravelToCrew) setTechsTraveling(crewSize);
  }, [crewSize, linkTravelToCrew]);

  useEffect(() => {
    if (linkRedsealToCrew) setRedsealTechs(crewSize);
  }, [crewSize, linkRedsealToCrew]);

  // Multi-day jobs mean multiple round trips: total task hours / 7-hour day,
  // rounded up, gives the number of days the crew drives out.
  const totalHours = tasks.reduce((s, t) => s + t.hours, 0);
  const travelDays = totalHours > 0 ? Math.ceil(totalHours / 7) : 0;

  const travelTotal = techsTraveling * (distanceKm || 0) * kmRate * travelDays;

  // Mirrors _calculate_estimate_amounts in backend/app/api/estimates.py - keep the
  // two in lockstep or this preview will disagree with the saved estimate.
  // Red Seal tech-hours bill at the Red Seal rate INSTEAD OF the standard one, so
  // they are netted out of labour rather than added on top.
  const effectiveRedsealTechs = Math.min(redsealTechs, crewSize);
  const redsealHours = tasks.filter((t) => t.usesRedseal).reduce((s, t) => s + t.hours, 0);
  const totalTechHours = totalHours * crewSize;
  const redsealTechHours = Math.min(redsealHours * effectiveRedsealTechs, totalTechHours);
  const standardTechHours = totalTechHours - redsealTechHours;

  const labourTotal = standardTechHours * labourRate;
  const redsealTotal = redsealTechHours * redsealRate;

  const equipLineTotal = (row: EquipmentRow) => row.rate * row.qty * (1 + row.markup / 100);
  // Tasks tagged "Heavy equip." add their hours x heavyEquipmentRate on top
  // of any manually-added "heavy" Equipment & Fuel rows below.
  const heavyTaskHours = tasks.filter((t) => t.usesHeavyEquipment).reduce((s, t) => s + t.hours, 0);
  const heavyTaskAmount = heavyTaskHours * heavyEquipmentRate;
  const heavyEquipmentTotal =
    equipmentRows.filter((r) => r.category === 'heavy').reduce((s, r) => s + equipLineTotal(r), 0) + heavyTaskAmount;
  const fuelTotal = equipmentRows.filter((r) => r.category === 'fuel').reduce((s, r) => s + equipLineTotal(r), 0);
  const rentalTotal = equipmentRows
    .filter((r) => r.category === 'ownedRental' || r.category === 'scaffolding' || r.category === 'rentalVillage')
    .reduce((s, r) => s + equipLineTotal(r), 0);

  const materialLineTotal = (row: MaterialRow) => row.qty * row.unitCost;
  const materialsTotal =
    materialRows.reduce((s, r) => s + materialLineTotal(r), 0) +
    nonHomeDepotMaterialRows.reduce((s, r) => s + materialLineTotal(r), 0);

  // Scaffolding is billed for every day the crew is out on the job - reuses
  // the same travelDays computed from task hours above.
  const scaffoldingLineTotal = (row: ScaffoldingRow) => row.rate * row.qty * travelDays;
  const scaffoldingTotal = scaffoldingRows.reduce((s, r) => s + scaffoldingLineTotal(r), 0);

  const toolingLineTotal = (row: ToolingRow) => row.qty * row.unitCost;
  const toolingTotal = toolingRows.reduce((s, r) => s + toolingLineTotal(r), 0);

  // Admin fee is charged once per 5-day work week, rounding any partial
  // week up (1-5 days = 1 fee, 6-10 = 2 fees, 11-15 = 3 fees, ...).
  const adminPeriods = travelDays > 0 ? Math.ceil(travelDays / 5) : 0;
  const adminAmt = includeAdmin ? adminFee * adminPeriods : 0;
  const subtotal =
    labourTotal + travelTotal + materialsTotal + heavyEquipmentTotal + rentalTotal + fuelTotal
    + scaffoldingTotal + toolingTotal
    + dumpFee + permitsFee + engineeringFee + redsealTotal + adminAmt;
  const hst = includeHst ? subtotal * hstRate : 0;
  const grandTotal = subtotal + hst;

  const lookupDistance = useCallback(async (target: string) => {
    const trimmed = target.trim();
    if (!trimmed) return;
    lastLookedUpAddress.current = trimmed;
    pendingLookupAddress.current = trimmed;
    setDistanceLoading(true);
    setDistanceError(null);
    try {
      const result = await estimatesApi.distancePreview(trimmed);
      // A slow reply for a half-typed address must not land on top of a newer one.
      if (pendingLookupAddress.current !== trimmed) return;
      setDistanceKm(result.distance_km != null ? parseFloat(result.distance_km) : null);
      if (result.distance_km == null) {
        setDistanceError('No distance returned - check the address or enter km manually below.');
      }
    } catch {
      if (pendingLookupAddress.current !== trimmed) return;
      setDistanceError('Distance lookup failed. Enter km manually below.');
    } finally {
      if (pendingLookupAddress.current === trimmed) setDistanceLoading(false);
    }
  }, []);

  // Picking a client fills the address, and the km has to follow on its own - a
  // forgotten click left distanceKm null, which bills travel at $0 with no warning.
  useEffect(() => {
    if (!shouldLookupDistance({
      address: debouncedAddress,
      lastLookedUp: lastLookedUpAddress.current,
      kmPinned: kmPinned.current,
    })) {
      return;
    }
    lookupDistance(debouncedAddress);
  }, [debouncedAddress, lookupDistance]);

  const addTask = (phase: EstimatePhaseKey) =>
    setTasks((rows) => [...rows, { id: nextId(), phase, description: '', hours: 0, usesHeavyEquipment: false, usesRedseal: false }]);
  const updateTask = (id: number, patch: Partial<TaskRow>) =>
    setTasks((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  const removeTask = (id: number) => setTasks((rows) => rows.filter((r) => r.id !== id));

  // Tagged hours bill at the Red Seal rate only for as many techs as are marked Red
  // Seal, so tagging with the count still at zero would quote the work at the standard
  // rate. One certified tech is the floor a tag implies; the count stays editable.
  const tagTaskRedseal = (id: number, tagged: boolean) => {
    updateTask(id, { usesRedseal: tagged });
    if (tagged && redsealTechs === 0) setRedsealTechs(1);
  };

  const addEquipmentRow = (category: EquipmentRow['category']) => {
    const d = EQUIPMENT_DEFAULTS[category];
    setEquipmentRows((rows) => [
      ...rows,
      { id: nextId(), category, desc: d.desc, rate: d.rate, unit: d.unit, qty: 1, markup: 0 },
    ]);
  };
  const updateEquipmentRow = (id: number, patch: Partial<EquipmentRow>) => {
    setEquipmentRows((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };
  const removeEquipmentRow = (id: number) => setEquipmentRows((rows) => rows.filter((r) => r.id !== id));

  const addMaterialRow = () =>
    setMaterialRows((rows) => [...rows, { id: nextId(), desc: '', qty: 1, unitCost: 0 }]);
  const updateMaterialRow = (id: number, patch: Partial<MaterialRow>) => {
    setMaterialRows((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };
  const removeMaterialRow = (id: number) => setMaterialRows((rows) => rows.filter((r) => r.id !== id));

  const addNonHomeDepotMaterialRow = () =>
    setNonHomeDepotMaterialRows((rows) => [...rows, { id: nextId(), desc: '', qty: 1, unitCost: 0 }]);
  const updateNonHomeDepotMaterialRow = (id: number, patch: Partial<MaterialRow>) => {
    setNonHomeDepotMaterialRows((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };
  const removeNonHomeDepotMaterialRow = (id: number) =>
    setNonHomeDepotMaterialRows((rows) => rows.filter((r) => r.id !== id));

  const updateScaffoldingRow = (id: number, patch: Partial<ScaffoldingRow>) => {
    setScaffoldingRows((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };

  const addToolingRow = () =>
    setToolingRows((rows) => [...rows, { id: nextId(), desc: '', qty: 1, unitCost: 0 }]);
  const updateToolingRow = (id: number, patch: Partial<ToolingRow>) => {
    setToolingRows((rows) => rows.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  };
  const removeToolingRow = (id: number) => setToolingRows((rows) => rows.filter((r) => r.id !== id));

  const draft = useMemo<CalculatorDraft>(() => ({
    scopeOfWork, tasks, crewSize, techsTraveling, linkTravelToCrew,
    address, distanceKm, kmPinned: kmPinned.current,
    equipmentRows, materialRows, nonHomeDepotMaterialRows, scaffoldingRows, toolingRows,
    dumpFee, permitsFee, engineeringFee, heavyEquipmentRate,
    redsealTechs, redsealRate, linkRedsealToCrew, includeAdmin, adminFee, includeHst,
  }), [
    scopeOfWork, tasks, crewSize, techsTraveling, linkTravelToCrew,
    address, distanceKm,
    equipmentRows, materialRows, nonHomeDepotMaterialRows, scaffoldingRows, toolingRows,
    dumpFee, permitsFee, engineeringFee, heavyEquipmentRate,
    redsealTechs, redsealRate, linkRedsealToCrew, includeAdmin, adminFee, includeHst,
  ]);

  useEffect(() => {
    if (!onDraftChange) return;
    onDraftChange(comparableDraft(draft) === comparableDraft(baseline) ? null : draft);
  }, [draft, baseline, onDraftChange]);

  const buildPayload = (resolvedClientId: number | null): EstimatePayload => ({
    job_id: jobId ?? null,
    client_id: resolvedClientId,
    // Old prospect estimates saved before real Client records were created
    // for prospects still carry a name-only override - preserve it on edit
    // as long as no real client has since been linked.
    client_name_override: resolvedClientId ? null : (initialEstimate?.client_name_override ?? null),
    address_override: address || null,
    scope_of_work: scopeOfWork || null,
    crew_size: crewSize,
    techs_traveling: techsTraveling,
    distance_km: distanceKm,
    km_rate: kmRate,
    redseal_techs: redsealTechs,
    redseal_rate: redsealRate,
    dump_fee: dumpFee,
    permits_fee: permitsFee,
    engineering_fee: engineeringFee,
    admin_fee: adminFee,
    heavy_equipment_rate: heavyEquipmentRate,
    include_admin_fee: includeAdmin,
    include_hst: includeHst,
    tasks: tasks
      .filter((t) => t.description.trim().length > 0)
      .map((t, i) => ({
        phase: t.phase, description: t.description, hours: t.hours,
        uses_heavy_equipment: t.usesHeavyEquipment, uses_redseal: t.usesRedseal, sort_order: i,
      })),
    equipment_rows: equipmentRows.map((r, i) => ({
      category: r.category, description: r.desc, rate: r.rate, unit: r.unit, quantity: r.qty, markup_pct: r.markup, sort_order: i,
    })),
    material_rows: [...materialRows, ...nonHomeDepotMaterialRows]
      .filter((r) => r.desc.trim().length > 0)
      .map((r, i) => ({ description: r.desc, quantity: r.qty, unit_cost: r.unitCost, sort_order: i })),
    scaffolding_rows: scaffoldingRows
      .filter((r) => r.qty > 0)
      .map((r, i) => ({
        component: r.component, rate_per_day: r.rate, quantity: r.qty, sort_order: i,
      })),
    tooling_rows: toolingRows
      .filter((r) => r.desc.trim().length > 0)
      .map((r, i) => ({ description: r.desc, quantity: r.qty, unit_cost: r.unitCost, sort_order: i })),
  });

  const saveMutation = useMutation<Estimate, Error, CalculatorDraft>({
    mutationFn: async () => {
      // A "new prospect" estimate has no client_id yet - create the real
      // Client record now, at save time, so it shows up in the client
      // database with full contact info instead of a name-only override.
      let resolvedClientId = clientId ?? null;
      if (!resolvedClientId && pendingProspect) {
        // The prospect form and the job address hold the same thing, and the auto-fill
        // only flows prospect -> job address. An address typed here instead would
        // otherwise create the client with a blank one, which the API rejects and which
        // leaves the crew with no site and the invoice with no travel.
        const prospectAddress = pendingProspect.address.trim() || address.trim();
        if (!prospectAddress) throw new Error(PROSPECT_ADDRESS_REQUIRED);
        const hasContact = pendingProspect.phone_number?.trim() || pendingProspect.email?.trim();
        if (!hasContact) throw new Error(PROSPECT_CONTACT_REQUIRED);
        const created = await clientsApi.create({ ...pendingProspect, address: prospectAddress });
        resolvedClientId = created.id;
      }
      const payload = buildPayload(resolvedClientId);
      return estimateId ? estimatesApi.update(estimateId, payload) : estimatesApi.create(payload);
    },
    onSuccess: (saved, savedDraft) => {
      setEstimateId(saved.id);
      setEstimateNumber(saved.estimate_number);
      setBaseline(savedDraft);
      onSaved?.(saved);
    },
  });

  const handleDownloadPdf = async (version: EstimatePdfVersion) => {
    if (!estimateId || !estimateNumber) return;
    try {
      await estimatesApi.downloadPdfToFile(estimateId, estimateNumber, version);
    } catch {
      alert('Failed to download PDF');
    }
  };

  return (
    <div className="border border-obatek/30 rounded-lg p-4 bg-obatek/5 space-y-4 mt-2">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-gray-800">
          Estimate Calculator{estimateNumber ? ` — ${estimateNumber}` : ''}
        </h3>
        <button type="button" onClick={onClose} className="text-xs text-gray-500 hover:text-gray-700">
          Close
        </button>
      </div>

      {/* Scope of Work */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Scope of Work</p>
        <textarea
          rows={5}
          className={`${inputClass} resize-y`}
          placeholder={'- pick up materials\n- setup ground protection mats\n- ...'}
          value={scopeOfWork}
          onChange={(e) => setScopeOfWork(e.target.value)}
        />
      </div>

      {/* Crew & Travel */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Crew &amp; Travel</p>
        <div className="grid grid-cols-12 gap-2 items-center">
          <label className="col-span-2 text-xs text-gray-500">Crew size</label>
          <input
            type="number"
            min={1}
            className={`${inputClass} col-span-1`}
            value={crewSize}
            onChange={(e) => {
              const size = parseInt(e.target.value) || 1;
              setCrewSize(size);
              if (redsealTechs > size) setRedsealTechs(size);
            }}
            title="Number of techs on the job"
          />
          <span className="col-span-2 text-xs text-gray-500 text-right">${labourRate}/hr each</span>
          <span className="col-span-3" />
          <span className="col-span-4 text-xs text-right font-medium">Labour {formatCurrency(labourTotal)}</span>
        </div>
        <div className="grid grid-cols-12 gap-2 items-center mt-2">
          <input
            type="text"
            placeholder="Job address"
            className={`${inputClass} col-span-5`}
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
          <button
            type="button"
            onClick={() => {
              kmPinned.current = false;
              lookupDistance(address);
            }}
            disabled={distanceLoading || !address.trim()}
            className="col-span-3 text-xs bg-white border border-obatek text-obatek rounded-md py-1.5 hover:bg-obatek/10 disabled:opacity-50"
          >
            {distanceLoading ? 'Looking up...' : 'Look up km'}
          </button>
          <input
            type="number"
            min={1}
            className={`${inputClass} col-span-1`}
            value={techsTraveling}
            onChange={(e) => {
              setLinkTravelToCrew(false);
              setTechsTraveling(parseInt(e.target.value) || 1);
            }}
            title="Techs traveling"
          />
          <span className="col-span-3 text-xs text-right font-medium">Km fee {formatCurrency(travelTotal)}</span>
        </div>
        <div className="grid grid-cols-12 gap-2 items-center mt-2">
          <label className="col-span-2 text-xs text-gray-500">Red Seal techs</label>
          <input
            type="number"
            min={0}
            className={`${inputClass} col-span-1`}
            value={redsealTechs}
            onChange={(e) => {
              setLinkRedsealToCrew(false);
              const techs = parseInt(e.target.value) || 0;
              setRedsealTechs(techs);
              // A Red Seal tech is one of the crew, so the crew is at least this big.
              // Capping here instead just refused the number with no way to see why.
              if (techs > crewSize) setCrewSize(techs);
            }}
            title="Number of Red Seal certified techs (raises the crew size to match)"
          />
          <label className="col-span-2 text-xs text-gray-500 text-right">Rate $/hr</label>
          <input
            type="number"
            min={0}
            step="0.01"
            className={`${inputClass} col-span-2`}
            value={blankIfZero(redsealRate)}
            onChange={(e) => setRedsealRate(parseFloat(e.target.value) || 0)}
          />
          <span className="col-span-5 text-xs text-right font-medium">Red Seal labour {formatCurrency(redsealTotal)}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2 mt-1">
          <label className="flex items-center gap-1 text-xs text-gray-500">
            <input
              type="checkbox"
              checked={linkRedsealToCrew}
              onChange={(e) => {
                setLinkRedsealToCrew(e.target.checked);
                if (e.target.checked) setRedsealTechs(crewSize);
              }}
            />
            Red Seal techs = crew size
          </label>
          {redsealHours > 0 && redsealTechs === 0 && (
            <span className="text-xs text-amber-700">
              {redsealHours}h tagged Red Seal but 0 Red Seal techs - those hours bill at
              the standard rate
            </span>
          )}
          {redsealHours > 0 && redsealTechs > 0 && (
            <span className="text-xs text-gray-500">
              {redsealHours}h tagged Red Seal
            </span>
          )}
        </div>
        <div className="grid grid-cols-12 gap-2 items-center mt-2">
          <label className="col-span-3 text-xs text-gray-500">Heavy equip. rate ($/hr)</label>
          <input
            type="number"
            min={0}
            step="0.01"
            className={`${inputClass} col-span-2`}
            value={blankIfZero(heavyEquipmentRate)}
            onChange={(e) => setHeavyEquipmentRate(parseFloat(e.target.value) || 0)}
          />
          <span className="col-span-2" />
          <span className="col-span-5 text-xs text-right font-medium">
            Heavy equip. (tasks) {formatCurrency(heavyTaskAmount)}
            {heavyTaskHours > 0 && <span className="text-gray-400"> ({heavyTaskHours}h)</span>}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2 mt-1">
          <label className="text-xs text-gray-500">Round-trip km:</label>
          <input
            type="number"
            min={0}
            step={1}
            className={`${inputClass} w-24`}
            value={distanceKm ?? ''}
            onChange={(e) => {
              kmPinned.current = e.target.value !== '';
              setDistanceKm(e.target.value ? parseFloat(e.target.value) : null);
            }}
          />
          {distanceError && <span className="text-xs text-amber-600">{distanceError}</span>}
          {travelDays > 0 && (
            <span className="text-xs text-gray-500">
              {travelDays} travel day{travelDays === 1 ? '' : 's'} ({totalHours}h / 7)
            </span>
          )}
          <label className="flex items-center gap-1 text-xs text-gray-500 ml-auto">
            <input
              type="checkbox"
              checked={linkTravelToCrew}
              onChange={(e) => {
                setLinkTravelToCrew(e.target.checked);
                if (e.target.checked) setTechsTraveling(crewSize);
              }}
            />
            Traveling techs = crew size
          </label>
        </div>
      </div>

      {/* Hour breakdown by phase */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Hour Breakdown</p>
        <div className="space-y-3">
          {PHASES.map((phase) => (
            <div key={phase.key}>
              <p className="text-xs font-semibold text-obatek mb-1">{phase.label}</p>
              <div className="space-y-2">
                {tasks
                  .filter((t) => t.phase === phase.key)
                  .map((row) => (
                    <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
                      <input
                        placeholder="Task"
                        className={`${inputClass} col-span-5`}
                        value={row.description}
                        onChange={(e) => updateTask(row.id, { description: e.target.value })}
                      />
                      <input
                        type="number"
                        min={0}
                        step={0.25}
                        className={`${inputClass} col-span-2`}
                        value={row.hours}
                        onChange={(e) => updateTask(row.id, { hours: parseFloat(e.target.value) || 0 })}
                        title="Hours"
                      />
                      <label className="col-span-2 flex items-center gap-1 text-xs text-gray-500">
                        <input
                          type="checkbox"
                          checked={row.usesHeavyEquipment}
                          onChange={(e) => updateTask(row.id, { usesHeavyEquipment: e.target.checked })}
                        />
                        Heavy equip.
                      </label>
                      <label className="col-span-2 flex items-center gap-1 text-xs text-gray-500">
                        <input
                          type="checkbox"
                          checked={row.usesRedseal}
                          onChange={(e) => tagTaskRedseal(row.id, e.target.checked)}
                        />
                        Red Seal
                      </label>
                      <button
                        type="button"
                        onClick={() => removeTask(row.id)}
                        className="text-red-500 text-xs justify-self-end"
                      >
                        &times;
                      </button>
                    </div>
                  ))}
              </div>
              <button
                type="button"
                onClick={() => addTask(phase.key)}
                className="text-xs text-obatek mt-1 hover:underline"
              >
                + Add task
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Equipment */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Equipment &amp; Fuel</p>
        <div className="space-y-2">
          {equipmentRows.map((row) => (
            <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
              <input
                className={`${inputClass} col-span-3`}
                value={row.desc}
                onChange={(e) => updateEquipmentRow(row.id, { desc: e.target.value })}
              />
              <span className="col-span-2 text-xs text-gray-500">{CATEGORY_LABELS[row.category]}</span>
              <input
                type="number"
                step="0.01"
                className={`${inputClass} col-span-2`}
                value={blankIfZero(row.rate)}
                onChange={(e) => updateEquipmentRow(row.id, { rate: parseFloat(e.target.value) || 0 })}
                title="Rate"
              />
              <input
                type="number"
                min={0}
                step={0.5}
                className={`${inputClass} col-span-2`}
                value={blankIfZero(row.qty)}
                onChange={(e) => updateEquipmentRow(row.id, { qty: parseFloat(e.target.value) || 0 })}
                title="Qty"
              />
              <input
                type="number"
                min={0}
                className={`${inputClass} col-span-1`}
                value={blankIfZero(row.markup)}
                onChange={(e) => updateEquipmentRow(row.id, { markup: parseFloat(e.target.value) || 0 })}
                title="Markup %"
              />
              <span className="col-span-1 text-xs text-right font-medium">
                {formatCurrency(equipLineTotal(row))}
              </span>
              <button
                type="button"
                onClick={() => removeEquipmentRow(row.id)}
                className="text-red-500 text-xs justify-self-end"
              >
                &times;
              </button>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap gap-2 mt-1">
          <button type="button" onClick={() => addEquipmentRow('heavy')} className="text-xs text-obatek hover:underline">
            + Heavy equipment
          </button>
          <button type="button" onClick={() => addEquipmentRow('ownedRental')} className="text-xs text-obatek hover:underline">
            + Owned rental
          </button>
          <button type="button" onClick={() => addEquipmentRow('rentalVillage')} className="text-xs text-obatek hover:underline">
            + Outside rental
          </button>
          <button type="button" onClick={() => addEquipmentRow('fuel')} className="text-xs text-obatek hover:underline">
            + Fuel
          </button>
        </div>
      </div>

      {/* Scaffolding */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">
          Scaffolding
          {travelDays > 0 && (
            <span className="text-gray-400 font-normal"> (&times; {travelDays} travel day{travelDays === 1 ? '' : 's'})</span>
          )}
        </p>
        <div className="space-y-2">
          <div className="grid grid-cols-12 gap-2 text-xs text-gray-500">
            <span className="col-span-3" />
            <span className="col-span-3">Rate/day</span>
            <span className="col-span-3">Qty</span>
            <span className="col-span-3 text-right">Total</span>
          </div>
          {scaffoldingRows.map((row) => (
            <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
              <span className="col-span-3 text-xs text-gray-600">{SCAFFOLDING_LABELS[row.component]}</span>
              <input
                type="number"
                min={0}
                step="0.01"
                className={`${inputClass} col-span-3`}
                value={blankIfZero(row.rate)}
                onChange={(e) => updateScaffoldingRow(row.id, { rate: parseFloat(e.target.value) || 0 })}
                title="Rate per unit per day"
              />
              <input
                type="number"
                min={0}
                step={1}
                placeholder={String(SCAFFOLDING_DEFAULTS[row.component].qty)}
                className={`${inputClass} col-span-3`}
                value={blankIfZero(row.qty)}
                onChange={(e) => updateScaffoldingRow(row.id, { qty: parseFloat(e.target.value) || 0 })}
                title="Quantity"
              />
              <span className="col-span-3 text-xs text-right font-medium">
                {formatCurrency(scaffoldingLineTotal(row))}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Materials */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Materials</p>
        <div className="space-y-2">
          {materialRows.map((row) => (
            <MaterialRowInput
              key={row.id}
              row={row}
              onUpdate={(patch) => updateMaterialRow(row.id, patch)}
              onRemove={() => removeMaterialRow(row.id)}
              isActive={activeSearchRowId === row.id}
              onFocus={() => setActiveSearchRowId(row.id)}
              onBlur={() => setActiveSearchRowId((id) => (id === row.id ? null : id))}
            />
          ))}
        </div>
        <button type="button" onClick={addMaterialRow} className="text-xs text-obatek mt-1 hover:underline">
          + Add material line
        </button>
      </div>

      {/* Materials - Non Home Depot */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Materials — Non Home Depot</p>
        <div className="space-y-2">
          {nonHomeDepotMaterialRows.map((row) => (
            <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
              <input
                placeholder="Item not on Home Depot's site / inventory item"
                className={`${inputClass} col-span-6`}
                value={row.desc}
                onChange={(e) => updateNonHomeDepotMaterialRow(row.id, { desc: e.target.value })}
              />
              <input
                type="number"
                min={0}
                className={`${inputClass} col-span-2`}
                value={blankIfZero(row.qty)}
                onChange={(e) => updateNonHomeDepotMaterialRow(row.id, { qty: parseFloat(e.target.value) || 0 })}
                title="Qty"
              />
              <input
                type="number"
                min={0}
                step="0.01"
                className={`${inputClass} col-span-2`}
                value={blankIfZero(row.unitCost)}
                onChange={(e) => updateNonHomeDepotMaterialRow(row.id, { unitCost: parseFloat(e.target.value) || 0 })}
                title="Unit cost"
              />
              <span className="col-span-1 text-xs text-right font-medium">
                {formatCurrency(materialLineTotal(row))}
              </span>
              <button
                type="button"
                onClick={() => removeNonHomeDepotMaterialRow(row.id)}
                className="text-red-500 text-xs justify-self-end"
              >
                &times;
              </button>
            </div>
          ))}
        </div>
        <button type="button" onClick={addNonHomeDepotMaterialRow} className="text-xs text-obatek mt-1 hover:underline">
          + Add non-Home-Depot material line
        </button>
      </div>

      {/* Tooling / Supplies */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Tooling / Supplies</p>
        <div className="space-y-2">
          {toolingRows.map((row) => (
            <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
              <input
                placeholder="Item"
                className={`${inputClass} col-span-6`}
                value={row.desc}
                onChange={(e) => updateToolingRow(row.id, { desc: e.target.value })}
              />
              <input
                type="number"
                min={0}
                className={`${inputClass} col-span-2`}
                value={blankIfZero(row.qty)}
                onChange={(e) => updateToolingRow(row.id, { qty: parseFloat(e.target.value) || 0 })}
                title="Qty"
              />
              <input
                type="number"
                min={0}
                step="0.01"
                className={`${inputClass} col-span-2`}
                value={blankIfZero(row.unitCost)}
                onChange={(e) => updateToolingRow(row.id, { unitCost: parseFloat(e.target.value) || 0 })}
                title="Unit cost"
              />
              <span className="col-span-1 text-xs text-right font-medium">
                {formatCurrency(toolingLineTotal(row))}
              </span>
              <button type="button" onClick={() => removeToolingRow(row.id)} className="text-red-500 text-xs justify-self-end">
                &times;
              </button>
            </div>
          ))}
        </div>
        <button type="button" onClick={addToolingRow} className="text-xs text-obatek mt-1 hover:underline">
          + Add tooling/supplies line
        </button>
      </div>

      {/* Flat fees */}
      <div>
        <p className="text-xs font-medium text-gray-600 mb-1">Other Fees</p>
        <div className="grid grid-cols-3 gap-3">
          <div>
            <label className="block text-xs text-gray-500 mb-1">Dump fee ($)</label>
            <input
              type="number"
              step="0.01"
              className={inputClass}
              value={blankIfZero(dumpFee)}
              onChange={(e) => setDumpFee(parseFloat(e.target.value) || 0)}
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Permits fee ($)</label>
            <input
              type="number"
              step="0.01"
              className={inputClass}
              value={blankIfZero(permitsFee)}
              onChange={(e) => setPermitsFee(parseFloat(e.target.value) || 0)}
            />
          </div>
          <div>
            <label className="block text-xs text-gray-500 mb-1">Engineering fee ($)</label>
            <input
              type="number"
              step="0.01"
              className={inputClass}
              value={blankIfZero(engineeringFee)}
              onChange={(e) => setEngineeringFee(parseFloat(e.target.value) || 0)}
            />
          </div>
        </div>
      </div>

      {/* Admin fee + HST */}
      <div className="flex flex-wrap gap-4 items-center text-xs">
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={includeAdmin} onChange={(e) => setIncludeAdmin(e.target.checked)} />
          Admin fee
        </label>
        <input
          type="number"
          step="0.01"
          className={`${inputClass} w-24`}
          value={blankIfZero(adminFee)}
          onChange={(e) => setAdminFee(parseFloat(e.target.value) || 0)}
        />
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={includeHst} onChange={(e) => setIncludeHst(e.target.checked)} />
          Apply HST ({(hstRate * 100).toFixed(0)}%)
        </label>
      </div>

      {/* Summary */}
      <div className="border-t border-obatek/30 pt-3 space-y-1 text-sm">
        <div className="flex justify-between text-gray-600">
          <span>Days</span>
          <span>{travelDays}</span>
        </div>
        <div className="flex justify-between text-gray-600">
          <span>Hours</span>
          <span>{totalHours}</span>
        </div>
        <div className="flex justify-between text-gray-600">
          <span>Labour</span>
          <span>{formatCurrency(labourTotal)}</span>
        </div>
        <div className="flex justify-between text-gray-600">
          <span>Km fee</span>
          <span>{formatCurrency(travelTotal)}</span>
        </div>
        <div className="flex justify-between text-gray-600">
          <span>Materials</span>
          <span>{formatCurrency(materialsTotal)}</span>
        </div>
        {heavyEquipmentTotal > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Heavy equipment</span>
            <span>{formatCurrency(heavyEquipmentTotal)}</span>
          </div>
        )}
        {redsealTotal > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Red seal trades ({redsealHours}h &times; {redsealTechs} &times; {formatCurrency(redsealRate)})</span>
            <span>{formatCurrency(redsealTotal)}</span>
          </div>
        )}
        {rentalTotal > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Rental</span>
            <span>{formatCurrency(rentalTotal)}</span>
          </div>
        )}
        {fuelTotal > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Fuel</span>
            <span>{formatCurrency(fuelTotal)}</span>
          </div>
        )}
        {scaffoldingTotal > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Scaffolding</span>
            <span>{formatCurrency(scaffoldingTotal)}</span>
          </div>
        )}
        {toolingTotal > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Tooling / Supplies</span>
            <span>{formatCurrency(toolingTotal)}</span>
          </div>
        )}
        {dumpFee > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Dump fee</span>
            <span>{formatCurrency(dumpFee)}</span>
          </div>
        )}
        {adminAmt > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Admin fee ({formatCurrency(adminFee)} &times; {adminPeriods})</span>
            <span>{formatCurrency(adminAmt)}</span>
          </div>
        )}
        {permitsFee > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Permits fee</span>
            <span>{formatCurrency(permitsFee)}</span>
          </div>
        )}
        {engineeringFee > 0 && (
          <div className="flex justify-between text-gray-600">
            <span>Engineering fee</span>
            <span>{formatCurrency(engineeringFee)}</span>
          </div>
        )}
        <div className="flex justify-between text-gray-600 pt-1 border-t border-obatek/20 mt-1">
          <span>Subtotal</span>
          <span>{formatCurrency(subtotal)}</span>
        </div>
        <div className="flex justify-between text-gray-600">
          <span>HST</span>
          <span>{formatCurrency(hst)}</span>
        </div>
        <div className="flex justify-between font-bold text-obatek text-base">
          <span>Total after taxes</span>
          <span>{formatCurrency(grandTotal)}</span>
        </div>
      </div>

      {saveMutation.isError && (
        <div className="bg-red-50 text-red-600 p-2 rounded-lg text-xs">
          {saveMutation.error instanceof Error
          && [PROSPECT_ADDRESS_REQUIRED, PROSPECT_CONTACT_REQUIRED].includes(saveMutation.error.message)
            ? saveMutation.error.message
            : 'Failed to save estimate. Please try again.'}
        </div>
      )}

      <div className="flex flex-wrap justify-end gap-2">
        <button
          type="button"
          onClick={onClose}
          className="px-3 py-1.5 border border-gray-300 rounded-lg text-xs text-gray-700 hover:bg-gray-50"
        >
          Cancel
        </button>
        {estimateId && (
          <>
            <button
              type="button"
              onClick={() => handleDownloadPdf('full')}
              className="px-3 py-1.5 border border-obatek text-obatek rounded-lg text-xs font-medium hover:bg-obatek/10"
              title="Full detail, including the hour and cost breakdown - for internal use"
            >
              Download PDF (Full)
            </button>
            <button
              type="button"
              onClick={() => handleDownloadPdf('customer')}
              className="px-3 py-1.5 border border-obatek text-obatek rounded-lg text-xs font-medium hover:bg-obatek/10"
              title="Client quote PDF: scope and totals only, no cost breakdown"
            >
              Download PDF (Customer Copy)
            </button>
            <button
              type="button"
              onClick={() => handleDownloadPdf('detailed')}
              className="px-3 py-1.5 border border-obatek text-obatek rounded-lg text-xs font-medium hover:bg-obatek/10"
              title="Client quote PDF with every charge line itemized, no hour breakdown"
            >
              Download PDF (Detailed)
            </button>
          </>
        )}
        <button
          type="button"
          onClick={() => saveMutation.mutate(draft)}
          disabled={saveMutation.isPending}
          className="px-3 py-1.5 border border-obatek text-obatek rounded-lg text-xs font-medium hover:bg-obatek/10 disabled:opacity-50"
        >
          {saveMutation.isPending ? 'Saving...' : estimateId ? 'Save Changes' : 'Save Estimate'}
        </button>
        {onApply && (
          <button
            type="button"
            onClick={() => onApply(Math.round(grandTotal * 100) / 100)}
            className="px-3 py-1.5 bg-obatek text-white rounded-lg text-xs font-medium hover:bg-obatek-dark"
          >
            Use This Estimate
          </button>
        )}
      </div>
    </div>
  );
}

interface MaterialRowInputProps {
  row: MaterialRow;
  onUpdate: (patch: Partial<MaterialRow>) => void;
  onRemove: () => void;
  isActive: boolean;
  onFocus: () => void;
  onBlur: () => void;
}

function MaterialRowInput({ row, onUpdate, onRemove, isActive, onFocus, onBlur }: MaterialRowInputProps) {
  const debouncedDesc = useDebouncedValue(row.desc, 500);
  const shouldSearch = isActive && debouncedDesc.trim().length >= 3;

  const { data: suggestions } = useQuery({
    queryKey: ['material-search', row.id, debouncedDesc],
    queryFn: () => estimatesApi.searchMaterials(debouncedDesc),
    enabled: shouldSearch,
    staleTime: 60 * 1000,
    retry: false,
  });

  const showDropdown = isActive && shouldSearch && !!suggestions?.length;

  const selectSuggestion = (s: MaterialSearchResult) => {
    onUpdate({
      desc: s.product_name,
      unitCost: s.price_value ?? row.unitCost,
    });
  };

  return (
    <div className="grid grid-cols-12 gap-2 items-center">
      <div className="col-span-6 relative">
        <input
          placeholder="Item"
          className={inputClass}
          value={row.desc}
          onChange={(e) => onUpdate({ desc: e.target.value })}
          onFocus={onFocus}
          onBlur={() => setTimeout(onBlur, 150)}
        />
        {showDropdown && (
          <ul className="absolute z-10 mt-1 w-full bg-white border border-gray-200 rounded-md shadow-lg max-h-48 overflow-auto text-xs">
            {suggestions!.map((s, i) => (
              <li
                key={i}
                className="px-2 py-1.5 hover:bg-obatek/10 cursor-pointer flex justify-between gap-2"
                onMouseDown={(e) => {
                  e.preventDefault();
                  selectSuggestion(s);
                }}
              >
                <span className="truncate">{s.product_name}</span>
                <span className="font-medium text-gray-500 shrink-0">
                  {s.price_value != null ? formatCurrency(s.price_value) : s.price}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <input
        type="number"
        min={0}
        className={`${inputClass} col-span-2`}
        value={blankIfZero(row.qty)}
        onChange={(e) => onUpdate({ qty: parseFloat(e.target.value) || 0 })}
        title="Qty"
      />
      <input
        type="number"
        min={0}
        step="0.01"
        className={`${inputClass} col-span-2`}
        value={blankIfZero(row.unitCost)}
        onChange={(e) => onUpdate({ unitCost: parseFloat(e.target.value) || 0 })}
        title="Unit cost"
      />
      <span className="col-span-1 text-xs text-right font-medium">
        {formatCurrency(row.qty * row.unitCost)}
      </span>
      <button type="button" onClick={onRemove} className="text-red-500 text-xs justify-self-end">
        &times;
      </button>
    </div>
  );
}
