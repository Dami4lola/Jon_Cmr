import axios from 'axios';

// Signal loss, an expired login and server outages say nothing about the saved work
// itself, so it stays queued for the next attempt instead of being marked as refused.
export function shouldRetryLater(error: unknown): boolean {
  if (!axios.isAxiosError(error) || !error.response) return true;
  const status = error.response.status;
  return status === 401 || status === 408 || status === 429 || status >= 500;
}

export function rejectionMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
  }
  return fallback;
}
