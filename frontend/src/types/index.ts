// User & Auth Types
export interface User {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  created_at: string;
  roles: string[];
  worker_id?: number;
  worker_name?: string;
  idle_timeout_minutes?: number;
  idle_warning_minutes?: number;
  // The company's enabled feature codes, saved on the device with the user. Absent on a
  // user saved before features existed, which reads as none until the next refresh.
  features?: string[];
}

// The estimate-style invoice copies and the estimate's charge lines in the invoice builder.
export const INVOICE_TEMPLATES_FEATURE = 'invoice_templates';

export interface Role {
  id: number;
  name: string;
  description?: string;
}

export interface LoginCredentials {
  username: string;
  password: string;
}

export interface RegisterData {
  username: string;
  email: string;
  password: string;
  name: string;
}

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface RegisterResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

// Worker Types
export interface Worker {
  id: number;
  user_id: number;
  name: string;
  hourly_rate: string;
  charges_hst: boolean;
  is_employee: boolean;
  user?: User;
}

// Client Types
export interface Client {
  id: number;
  name: string;
  phone_number?: string;
  email?: string;
  address: string;
}

export interface ClientBrief {
  id: number;
  name: string;
  phone_number?: string;
  address: string;
}

// Job Types
export interface JobPhoto {
  id: number;
  public_url: string;
  caption?: string;
  uploaded_at: string;
}

export interface Job {
  id: number;
  client_id: number;
  title: string;
  details?: string;
  start_date?: string;
  end_date?: string;
  scheduled_time?: string;
  estimated_duration?: string;
  is_completed: boolean;
  is_redseal_trade: boolean;
  // Null means inherit - from the estimate where it has the rate, else the global rate.
  billable_labour_rate?: string | null;
  billable_redseal_rate?: string | null;
  billable_km_rate?: string | null;
  estimate_amount?: string;
  calculated_distance_km?: string;
  address_override?: string;
  client?: ClientBrief;
  job_address?: string;
  workers?: Worker[];
  assigned_workers?: WorkerBrief[];
  photos?: JobPhoto[];
  worker_schedule?: WorkerScheduleEntry[];
  my_scheduled_dates?: string[];
}

export interface JobCreate {
  client_id: number;
  title: string;
  details?: string;
  start_date?: string;
  end_date?: string;
  scheduled_time?: string;
  estimated_duration?: number;
  estimate_amount?: number;
  address_override?: string;
  is_redseal_trade?: boolean;
  // Null or omitted means inherit: the estimate's rate where it has one, else the
  // global rate. Every invoice on the job bills at whatever this resolves to.
  billable_labour_rate?: number | null;
  billable_redseal_rate?: number | null;
  billable_km_rate?: number | null;
  assigned_worker_ids?: number[];
  worker_schedule?: WorkerScheduleEntry[];
}

export interface WorkerScheduleEntry {
  worker_id: number;
  date: string;
}

export interface CalendarEvent {
  id: number;
  title: string;
  start: string;
  end?: string;
  time?: string;
  duration?: string;
  client: string;
  address: string;
  description?: string | null;
  phone_number?: string;
  email?: string;
  coworkers?: string[];
}

// Brief types for nested responses
export interface JobBrief {
  id: number;
  title: string;
  client_name: string;
  start_date?: string;
  end_date?: string;
}

export interface WorkerBrief {
  id: number;
  name: string;
}

// Timesheet Types
export interface Timesheet {
  id: number;
  worker_id: number;
  job_id: number;
  date: string;
  hours_worked: string;
  break_duration: string;
  used_company_truck: boolean;
  worked_at_hq: boolean;
  is_redseal: boolean;
  company_materials: string;
  personal_materials: string;
  calculated_pay: string;
  minimum_hours_override?: string | null;
  notes?: string | null;
  is_paid: boolean;
  receipt_count: number;
  created_at: string;
  worker?: WorkerBrief;
  job?: JobBrief;
}

export interface TimesheetCreate {
  job_id: number;
  date: string;
  hours_worked: number;
  break_duration?: number;
  used_company_truck?: boolean;
  worked_at_hq?: boolean;
  is_redseal?: boolean;
  company_materials?: number;
  personal_materials?: number;
  notes?: string;
}

// Invoice Types
// The estimate's charge lines an invoice can carry, keyed as the API names them.
export const ESTIMATE_CHARGE_FIELDS = [
  'scaffolding_amount',
  'tooling_amount',
  'heavy_equipment_amount',
  'rental_amount',
  'fuel_amount',
  'permits_fee',
  'engineering_fee',
] as const;

export type EstimateChargeField = (typeof ESTIMATE_CHARGE_FIELDS)[number];

export type EstimateCharges = Record<EstimateChargeField, string>;

export interface Invoice extends EstimateCharges {
  id: number;
  job_id: number;
  invoice_number: string;
  created_date: string;
  due_date?: string;
  // Billing period, both ends inclusive. Absent on a whole-job invoice.
  period_start?: string | null;
  period_end?: string | null;
  subtotal: string;
  hst_amount: string;
  total: string;
  status: 'draft' | 'sent' | 'paid' | 'overdue';
  notes?: string;
  scope_of_work?: string;
  labour_amount: string;
  travel_amount: string;
  materials_amount: string;
  inventory_materials: string;
  dump_fee: string;
  admin_fee: string;
  // The Red Seal share of labour_amount, already counted inside it.
  redseal_amount: string;
  total_labour_hours: string;
  total_distance_km: string;
  km_rate: string;
  labour_rate: string;
  redseal_rate: string;
  job?: Job;
  client?: ClientBrief;
}

export interface InvoiceCreate extends Partial<Record<EstimateChargeField, number>> {
  invoice_number?: string;
  scope_of_work?: string;
  period_start?: string;
  period_end?: string;
  allow_overlap?: boolean;
  labour_amount?: number;
  travel_amount?: number;
  materials_amount?: number;
  inventory_materials?: number;
  dump_fee?: number;
  admin_fee?: number;
  redseal_amount?: number;
  total_labour_hours?: number;
  total_distance_km?: number;
  km_rate?: number;
  labour_rate?: number;
  redseal_rate?: number;
  include_hst?: boolean;
  notes?: string;
}

export interface InvoiceUpdate extends Partial<Record<EstimateChargeField, number>> {
  labour_amount?: number;
  travel_amount?: number;
  materials_amount?: number;
  inventory_materials?: number;
  dump_fee?: number;
  admin_fee?: number;
  redseal_amount?: number;
  total_labour_hours?: number;
  total_distance_km?: number;
  km_rate?: number;
  scope_of_work?: string;
  notes?: string;
  include_hst?: boolean;
}

export interface InvoicePreview {
  invoice_number: string;
  period_start: string | null;
  period_end: string | null;
  timesheet_count: number;
  labour_hours: string;
  labour_amount: string;
  travel_km: string;
  travel_amount: string;
  materials_amount: string;
  inventory_materials: string;
  admin_fee: string;
  redseal_amount: string;
  subtotal: string;
  hst_amount: string;
  total: string;
  // The job's estimate figures for the estimate's charge lines, or null with no estimate.
  estimate_charges: EstimateCharges | null;
  // What the builder starts those lines at: the estimate's figures on a job's first
  // invoice, 0 on later ones so progress billing can't bill them twice.
  suggested_charges: EstimateCharges;
  labour_rate: string;
  redseal_rate: string;
  km_rate: string;
  rate_source: RateSource;
  overlapping_invoice_numbers: string[];
}

// Receipt Types
export interface Receipt {
  id: number;
  timesheet_id: number;
  image_url: string;  // Public S3 URL
  description?: string;
  amount?: string;            // before tax
  amount_after_tax?: string;
  uploaded_at: string;
}

// Timesheet Inventory Item Types
export interface InventoryItem {
  id: number;
  timesheet_id: number;
  description: string;
  quantity: string;
  created_at: string;
}

export interface InventoryItemCreate {
  description: string;
  quantity: string;
}

// Purchase List Types
export interface PurchaseItem {
  id: number;
  name: string;
  quantity?: string;
  priority: string;
  status: string;
  notes?: string;
  added_by_id?: number;
  added_by_name?: string;
  added_at: string;
  purchased_by_id?: number;
  purchased_by_name?: string;
  purchased_at?: string;
}

export interface PurchaseItemCreate {
  name: string;
  quantity?: string;
  priority?: string;
  notes?: string;
}

// Inspection Types
export interface JobInspection {
  id: number;
  job_id: number;
  type: 'pre' | 'post';
  date: string;

  // Common Fields
  customer_name: string;
  is_company_truck_required: boolean;

  // Pre-Job Specific Fields
  materials_needed?: string;
  special_tools_needed?: string;
  existing_damage_notes?: string;
  flooring_protection_needed?: string;

  // Post-Job Specific Fields
  dump_run_required?: boolean;
  customer_keeping_materials?: string;
  materials_to_return?: string;
  inventory_used?: string;
  pickup_required?: string;
  damages_or_quality_concerns?: string;
  scope_change_notes?: string;

  photos?: InspectionPhoto[];
  job?: Job;
}

export interface InspectionPhoto {
  id: number;
  inspection_id: number;
  public_url: string;
  image_url: string;  // Presigned S3 URL
  caption?: string;
  uploaded_at: string;
}

export interface InspectionCreate {
  date: string;
  customer_name: string;
  is_company_truck_required: boolean;
  materials_needed?: string;
  special_tools_needed?: string;
  existing_damage_notes?: string;
  flooring_protection_needed?: string;
  dump_run_required?: boolean;
  customer_keeping_materials?: string;
  materials_to_return?: string;
  inventory_used?: string;
  pickup_required?: string;
  damages_or_quality_concerns?: string;
  scope_change_notes?: string;
}

// Payroll Types
export interface PayrollProcessRequest {
  start_date: string;
  end_date: string;
}

export interface PayrollEntryDetail {
  timesheet_id: number;
  date: string;
  customer_name: string;
  job_description: string;
  hours_worked: string;
  break_duration: string;
  billable_hours: string;
  labour_rate: string;
  labour_cost: string;
  km_distance: string;
  km_rate: string;
  km_cost: string;
  personal_materials: string;
  minimum_hours_override: string | null;
}

export interface PayrollWorkerSummary {
  worker_id: number;
  worker_name: string;
  entries: PayrollEntryDetail[];
  total_hours: string;
  total_labour: string;
  total_km: string;
  total_km_cost: string;
  total_personal_materials: string;
  labour_hst: string;
  km_hst: string;
  materials_hst: string;
  grand_total: string;
  charges_hst: boolean;
}

// API Response Types
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
  pages: number;
}

export interface SmsLog {
  id: number;
  job_id: number;
  client_id: number;
  phone_number: string;
  message_body: string;
  status: string;
  twilio_sid?: string;
  error_message?: string;
  sent_at?: string;
  created_at: string;
}

// Time-Off Request Types
export interface TimeOffRequest {
  id: number;
  worker_id: number;
  dates: string[];
  reason: string;
  status: 'pending' | 'approved' | 'denied';
  manager_note?: string | null;
  reviewed_by_id?: number | null;
  reviewed_at?: string | null;
  created_at: string;
  updated_at: string;
  worker?: WorkerBrief;
}

export interface TimeOffRequestCreate {
  dates: string[];
  reason: string;
}

export interface TimeOffRequestReview {
  status: 'approved' | 'denied';
  manager_note?: string;
}

export interface ApiError {
  detail: string;
}

// Estimate Types
export interface JobTypeOption {
  value: string;
  label: string;
}

export interface QuickQuoteRequest {
  job_type: string;
  address: string;
  area_sqft: number;
}

export interface QuickQuoteResponse {
  job_type: string;
  job_type_label: string;
  address: string;
  area_sqft: string;
  distance_km?: string | null;
  estimated_hours: string;
  labour_amount: string;
  travel_amount: string;
  materials_amount: string;
  admin_fee: string;
  subtotal: string;
  hst_amount: string;
  total: string;
  disclaimer: string;
}

export interface JobTypeRate {
  job_type: string;
  label: string;
  hours_per_sqft: string;
  materials_per_sqft: string;
}

export interface QuickQuoteRates {
  labour_rate: string;
  redseal_rate: string;
  minimum_hours: string;
  km_rate: string;
  hst_rate: string;
  admin_fee: string;
  job_types: JobTypeRate[];
}

export interface JobTypeRateUpdate {
  hours_per_sqft: number;
  materials_per_sqft: number;
}

export interface DistancePreviewResponse {
  distance_km?: string | null;
  address: string;
}

export interface MaterialSearchResult {
  product_name: string;
  price?: string | null;
  price_value?: number | null;
  thumbnail?: string | null;
  product_url?: string | null;
  source: string;
}

// Persisted Estimate builder types
export type EstimatePhaseKey = 'preplanning' | 'build' | 'finishing';
export type EquipmentCategoryKey = 'heavy' | 'ownedRental' | 'scaffolding' | 'rentalVillage' | 'fuel';

export interface EstimateTaskPayload {
  phase: EstimatePhaseKey;
  description: string;
  hours: number;
  uses_heavy_equipment: boolean;
  uses_redseal: boolean;
  sort_order: number;
}

export interface EstimateTaskItem {
  id: number;
  phase: EstimatePhaseKey;
  description: string;
  hours: string;
  uses_heavy_equipment: boolean;
  uses_redseal: boolean;
  sort_order: number;
}

export interface EstimateEquipmentRowPayload {
  category: EquipmentCategoryKey;
  description: string;
  rate: number;
  unit: string;
  quantity: number;
  markup_pct: number;
  sort_order: number;
}

export interface EstimateEquipmentRowItem {
  id: number;
  category: EquipmentCategoryKey;
  description: string;
  rate: string;
  unit: string;
  quantity: string;
  markup_pct: string;
  sort_order: number;
}

export interface EstimateMaterialRowPayload {
  description: string;
  quantity: number;
  unit_cost: number;
  sort_order: number;
}

export interface EstimateMaterialRowItem {
  id: number;
  description: string;
  quantity: string;
  unit_cost: string;
  sort_order: number;
}

export type ScaffoldingComponentKey = 'frame' | 'crosser' | 'jack' | 'plank';

export interface EstimateScaffoldingRowPayload {
  component: ScaffoldingComponentKey;
  rate_per_day: number;
  quantity: number;
  sort_order: number;
}

export interface EstimateScaffoldingRowItem {
  id: number;
  component: ScaffoldingComponentKey;
  rate_per_day: string;
  quantity: string;
  sort_order: number;
}

export interface EstimateToolingRowPayload {
  description: string;
  quantity: number;
  unit_cost: number;
  sort_order: number;
}

export interface EstimateToolingRowItem {
  id: number;
  description: string;
  quantity: string;
  unit_cost: string;
  sort_order: number;
}

export interface EstimatePayload {
  job_id?: number | null;
  client_id?: number | null;
  client_name_override?: string | null;
  address_override?: string | null;
  scope_of_work?: string | null;
  notes?: string | null;
  crew_size: number;
  techs_traveling: number;
  distance_km?: number | null;
  km_rate: number;
  redseal_techs: number;
  redseal_rate: number;
  dump_fee: number;
  permits_fee: number;
  engineering_fee: number;
  admin_fee: number;
  heavy_equipment_rate: number;
  include_admin_fee: boolean;
  include_hst: boolean;
  status?: string;
  tasks: EstimateTaskPayload[];
  equipment_rows: EstimateEquipmentRowPayload[];
  material_rows: EstimateMaterialRowPayload[];
  scaffolding_rows: EstimateScaffoldingRowPayload[];
  tooling_rows: EstimateToolingRowPayload[];
}

export interface EstimateAmounts {
  total_hours: string;
  travel_days: number;
  labour_amount: string;
  redseal_amount: string;
  travel_amount: string;
  materials_amount: string;
  heavy_equipment_amount: string;
  rental_amount: string;
  fuel_amount: string;
  scaffolding_amount: string;
  tooling_amount: string;
  admin_amount: string;
  subtotal: string;
  hst_amount: string;
  total: string;
}

export interface Estimate extends EstimateAmounts {
  id: number;
  estimate_number: string;
  created_date: string;
  status: string;
  job: JobBrief | null;
  client: ClientBrief | null;
  client_name_override: string | null;
  address_override: string | null;
  scope_of_work: string | null;
  notes: string | null;
  // Read-only: scope_of_work plus the phased tasks plus the gear list, composed by the
  // backend. What the job's details are prefilled with on conversion.
  job_details: string | null;
  crew_size: number;
  techs_traveling: number;
  distance_km: string | null;
  km_rate: string;
  redseal_techs: number;
  redseal_rate: string;
  dump_fee: string;
  permits_fee: string;
  engineering_fee: string;
  admin_fee: string;
  heavy_equipment_rate: string;
  include_admin_fee: boolean;
  include_hst: boolean;
  tasks: EstimateTaskItem[];
  equipment_rows: EstimateEquipmentRowItem[];
  material_rows: EstimateMaterialRowItem[];
  scaffolding_rows: EstimateScaffoldingRowItem[];
  tooling_rows: EstimateToolingRowItem[];
}

export interface EstimateListItem {
  id: number;
  estimate_number: string;
  created_date: string;
  status: string;
  job_id: number | null;
  client_name: string | null;
  total: string;
}

// Job Financials
// All money and hours arrive from the API as decimal strings, not numbers.
export interface JobCostLineDetail {
  timesheet_id: number;
  date: string;
  worker_id: number | null;
  worker_name: string;
  hours_worked: string;
  break_duration: string;
  billable_hours: string;
  labour_rate: string;
  labour_cost: string;
  km_distance: string;
  km_rate: string;
  km_cost: string;
  personal_materials: string;
  company_materials: string;
  subtotal_cost: string;
  worked_at_hq: boolean;
  used_company_truck: boolean;
  is_redseal: boolean;
  is_paid: boolean;
  minimum_hours_override: string | null;
  labour_billable_rate: string;
  labour_billable: string;
  is_billable_trip: boolean;
  billable_km: string;
  billable_km_rate: string;
  travel_billable: string;
  subtotal_billable: string;
}

export interface JobWorkerCostSummary {
  worker_id: number | null;
  worker_name: string;
  charges_hst: boolean;
  hourly_rate: string;
  timesheet_count: number;
  entries: JobCostLineDetail[];
  total_hours: string;
  total_labour: string;
  total_km: string;
  total_km_cost: string;
  total_personal_materials: string;
  total_company_materials: string;
  labour_hst: string;
  km_hst: string;
  materials_hst: string;
  total_hst: string;
  subtotal_cost: string;
  total_cost: string;
  total_labour_billable: string;
  billable_trip_count: number;
  total_billable_km: string;
  total_travel_billable: string;
  subtotal_billable: string;
  gross_profit: string;
}

export type BudgetSource = 'invoice' | 'estimate' | 'job_estimate_amount' | 'none';

// The highest tier that supplied any of a job's billable rates. 'invoice' only ever
// describes one issued invoice's own frozen rates, never what the next one will bill at.
export type RateSource = 'job' | 'estimate' | 'default' | 'invoice';

export interface JobFinancialsSummary {
  job_id: number;
  job_title: string;
  client_id: number | null;
  client_name: string;
  start_date: string | null;
  end_date: string | null;
  is_completed: boolean;
  timesheet_count: number;
  worker_count: number;
  total_hours: string;
  labour_cost: string;
  travel_cost: string;
  personal_materials_cost: string;
  company_materials_cost: string;
  subtotal_cost: string;
  hst_cost: string;
  total_cost: string;
  unpaid_cost: string;
  budget_amount: string | null;
  budget_total_with_hst: string | null;
  budget_source: BudgetSource;
  estimate_amount: string | null;
  // Billed to date, summed across every progress invoice, always reported whichever
  // source won the budget.
  invoice_count: number;
  invoice_subtotal_billed: string | null;
  invoice_total: string | null;
  invoice_status: string | null;
  // Worked value not yet on any invoice, priced from the uncovered timesheets.
  uninvoiced_billable: string;
  uninvoiced_timesheet_count: number;
  margin_amount: string | null;
  margin_percent: string | null;
  is_over_budget: boolean;
  labour_billable: string;
  travel_billable: string;
  materials_billable: string;
  inventory_materials_billable: string;
  subtotal_billable: string;
  hst_billable: string;
  total_billable: string;
  billable_km: string;
  billable_trip_count: number;
  labour_billable_rate: string;
  redseal_billable_rate: string;
  redseal_hours: string;
  redseal_labour_billable: string;
  billable_km_rate: string;
  rate_source: RateSource;
  is_redseal_trade: boolean;
  estimate_subtotal: string | null;
  variance_amount: string | null;
  variance_percent: string | null;
  is_over_quote: boolean;
  gross_profit_amount: string;
  gross_profit_percent: string | null;
}

export interface JobInvoiceBrief {
  id: number;
  invoice_number: string;
  created_date: string;
  period_start: string | null;
  period_end: string | null;
  subtotal: string;
  total: string;
  status: string;
}

export interface JobFinancialsDetail extends JobFinancialsSummary {
  job_address: string;
  calculated_distance_km: string | null;
  estimate_id: number | null;
  estimate_number: string | null;
  estimate_status: string | null;
  // The most recent invoice; the amounts below are sums across every invoice.
  invoice_id: number | null;
  invoice_number: string | null;
  invoice_subtotal: string | null;
  invoice_extra_fees: string | null;
  // Negative on a part-billed job, where it is the worked value not yet invoiced.
  invoice_variance_amount: string | null;
  invoices: JobInvoiceBrief[];
  workers: JobWorkerCostSummary[];
}

export interface FinancialsTotals {
  job_count: number;
  total_hours: string;
  labour_cost: string;
  travel_cost: string;
  personal_materials_cost: string;
  company_materials_cost: string;
  subtotal_cost: string;
  hst_cost: string;
  total_cost: string;
  unpaid_cost: string;
  total_budget: string;
  total_budget_with_hst: string;
  total_margin: string;
  total_margin_percent: string | null;
  jobs_over_budget: number;
  jobs_without_budget: number;
  labour_billable: string;
  travel_billable: string;
  materials_billable: string;
  inventory_materials_billable: string;
  subtotal_billable: string;
  hst_billable: string;
  total_billable: string;
  total_gross_profit: string;
  total_gross_profit_percent: string | null;
  total_variance: string;
  total_variance_percent: string | null;
  jobs_over_quote: number;
}

export interface JobFinancialsListResponse {
  jobs: JobFinancialsSummary[];
  totals: FinancialsTotals;
}

export interface ConvertClientPayload {
  name: string;
  address: string;
  phone_number?: string;
  email?: string;
}

export interface ConvertEstimatePayload {
  title: string;
  details?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  scheduled_time?: string | null;
  estimated_duration?: number | null;
  address_override?: string | null;
  is_redseal_trade?: boolean | null;
  client_id?: number | null;
  new_client?: ConvertClientPayload | null;
  assigned_worker_ids?: number[];
  worker_schedule?: { worker_id: number; date: string }[];
}

export interface PayoutPreview {
  hours_worked: string;
  break_duration: string;
  rounded_hours: string;
  billable_hours: string;
  minimum_applied: boolean;
  hourly_rate: string;
  labour_cost: string;
  km_distance: string;
  km_rate: string;
  km_cost: string;
  used_company_truck: boolean;
  worked_at_hq: boolean;
  personal_materials: string;
  company_materials: string;
  hst_applied: boolean;
  labour_hst: string;
  km_hst: string;
  materials_hst: string;
  calculated_pay: string;
}
