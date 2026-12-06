import { useQuery } from '@tanstack/react-query';
import api from './client';

export interface Company {
  id: number;
  name: string;
  slug: string;
  hst_rate: string;
  labour_rate: string;
  redseal_rate: string;
  billable_km_rate: string;
  km_rate_own_vehicle: string;
  minimum_hours: string;
}

export interface CompanyRates {
  hstRate: number;
  labourRate: number;
  redsealRate: number;
  billableKmRate: number;
}

// What a new company starts with; only shown until the signed-in company's rates load.
const STARTING_RATES: CompanyRates = {
  hstRate: 0.13,
  labourRate: 80,
  redsealRate: 100,
  billableKmRate: 1.5,
};

export const companyApi = {
  getMine: async (): Promise<Company> => {
    const response = await api.get('/company');
    return response.data;
  },
};

export function useCompanyRates(): CompanyRates {
  const { data: company } = useQuery({
    queryKey: ['company'],
    queryFn: companyApi.getMine,
    staleTime: 5 * 60 * 1000,
  });
  if (!company) return STARTING_RATES;
  return {
    hstRate: parseFloat(company.hst_rate),
    labourRate: parseFloat(company.labour_rate),
    redsealRate: parseFloat(company.redseal_rate),
    billableKmRate: parseFloat(company.billable_km_rate),
  };
}
