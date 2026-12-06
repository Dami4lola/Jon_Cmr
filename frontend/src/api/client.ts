import axios, { AxiosError, AxiosRequestConfig, InternalAxiosRequestConfig } from 'axios';

declare module 'axios' {
  interface AxiosRequestConfig {
    // Set on requests that send work saved on the device. If the session can't be
    // renewed they leave the page alone: the work stays queued for after sign-in, and a
    // background sync must never yank someone off a half-filled form.
    background?: boolean;
  }
}

export const BACKGROUND: AxiosRequestConfig = { background: true };
import { ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, lastActivityAt, storeTokens } from '../lib/session';

// Helper to display error messages (can be integrated with toast notifications)
export function displayApiError(error: any) {
  const message = error.userMessage || getUserFriendlyMessage(error);

  // For now, just log to console in dev (TODO: integrate with toast notification system)
  if (import.meta.env.DEV) {
    console.error('API Error:', message);
  }

  // Example with toast:
  // toast.error(message);

  return message;
}

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

// API error interface for type safety
export interface ApiError {
  detail?: string;
  errors?: Array<{
    field: string;
    message: string;
    type: string;
  }>;
  type?: string;
}

// Log error to console (and optionally to external service)
function logError(error: AxiosError, context: string) {
  const errorData = {
    context,
    url: error.config?.url,
    method: error.config?.method,
    status: error.response?.status,
    message: error.message,
    data: error.response?.data,
    timestamp: new Date().toISOString(),
  };

  if (import.meta.env.DEV) {
    console.error('API Error:', errorData);
  }

  // In production, you could send this to an error tracking service
  // Example with Sentry:
  // if (import.meta.env.PROD) {
  //   Sentry.captureException(error, { contexts: { api: errorData } });
  // }
}

// Get user-friendly error message
export function getUserFriendlyMessage(error: AxiosError<ApiError>): string {
  // Network errors
  if (!error.response) {
    if (error.code === 'ECONNABORTED') {
      return 'Request timeout. Please check your connection and try again.';
    }
    if (error.message === 'Network Error') {
      return 'Unable to connect to server. Please check your internet connection.';
    }
    return 'A network error occurred. Please try again.';
  }

  const status = error.response.status;
  const data = error.response.data;

  // Use backend error detail if available
  if (data?.detail) {
    return data.detail;
  }

  // Validation errors
  if (status === 422 && data?.errors) {
    const firstError = data.errors[0];
    return `${firstError.field}: ${firstError.message}`;
  }

  // Status-based messages
  switch (status) {
    case 400:
      return 'Invalid request. Please check your input.';
    case 401:
      return 'Your session has expired. Please log in again.';
    case 403:
      return 'You do not have permission to perform this action.';
    case 404:
      return 'The requested resource was not found.';
    case 409:
      return 'This action conflicts with existing data.';
    case 422:
      return 'Validation error. Please check your input.';
    case 500:
      return 'A server error occurred. Please try again later.';
    case 503:
      return 'Service temporarily unavailable. Please try again later.';
    default:
      return 'An unexpected error occurred. Please try again.';
  }
}

const api = axios.create({
  baseURL: API_URL,
  timeout: 30000, // 30 second timeout
});

// Request interceptor - add auth token
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = localStorage.getItem(ACCESS_TOKEN_KEY);
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

type RetriableRequest = InternalAxiosRequestConfig & { _retriedAfterRefresh?: boolean };

// Wrong-password and refresh failures are answers in themselves, not an expired session.
const SESSION_ENDPOINTS = ['/auth/login', '/auth/refresh', '/auth/register'];

let sessionEndedHandler: (() => void) | null = null;

// The auth store registers this; importing it here would make an import cycle.
export function onSessionEnded(handler: () => void) {
  sessionEndedHandler = handler;
}

async function requestNewAccessToken(): Promise<string | null> {
  const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
  if (!refreshToken) return null;
  try {
    const response = await axios.post(
      `${API_URL}/auth/refresh`,
      { refresh_token: refreshToken, last_activity_at: new Date(lastActivityAt()).toISOString() },
      { timeout: 30000 }
    );
    storeTokens(response.data.access_token, response.data.refresh_token);
    return response.data.access_token;
  } catch (error) {
    // A refusal means the session is over. No signal or a server error says nothing
    // about the session, so it is kept and the caller retries later.
    if (axios.isAxiosError(error) && error.response && error.response.status < 500) return null;
    throw error;
  }
}

let refreshInFlight: Promise<string | null> | null = null;

// Several requests can expire together; they share one refresh, since a refresh token
// may only be exchanged once.
export function refreshAccessToken(): Promise<string | null> {
  refreshInFlight ??= requestNewAccessToken().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

async function retryAfterRefresh(error: AxiosError<ApiError>) {
  const request = error.config as RetriableRequest | undefined;
  const isSessionEndpoint = SESSION_ENDPOINTS.some((path) => request?.url?.endsWith(path));
  if (!request || isSessionEndpoint) return Promise.reject(error);

  if (!request._retriedAfterRefresh) {
    request._retriedAfterRefresh = true;
    let token: string | null;
    try {
      token = await refreshAccessToken();
    } catch {
      return Promise.reject(error);
    }
    if (token) {
      request.headers.Authorization = `Bearer ${token}`;
      return api(request);
    }
  }
  if (!request.background) sessionEndedHandler?.();
  return Promise.reject(error);
}

// Response interceptor - renew an expired session once, attach user-friendly messages
api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<ApiError>) => {
    logError(error, 'API Request Failed');
    (error as any).userMessage = getUserFriendlyMessage(error);

    if (error.response?.status === 401) return retryAfterRefresh(error);
    return Promise.reject(error);
  }
);

export default api;

// Helper for multipart form data (file uploads)
export const uploadFile = async (
  endpoint: string,
  file: File,
  fieldName: string = 'file'
): Promise<unknown> => {
  const formData = new FormData();
  formData.append(fieldName, file);

  // Let axios auto-set Content-Type with correct multipart boundary
  const response = await api.post(endpoint, formData);

  return response.data;
};

export const uploadFiles = async (
  endpoint: string,
  files: File[],
  fieldName: string = 'files',
  config?: AxiosRequestConfig
): Promise<unknown> => {
  const formData = new FormData();
  files.forEach((file) => {
    formData.append(fieldName, file);
  });

  // Let axios auto-set Content-Type with correct multipart boundary
  const response = await api.post(endpoint, formData, config);

  return response.data;
};
