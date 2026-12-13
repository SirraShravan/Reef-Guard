import { ApiClientError } from '../types/api';

export const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || 'http://127.0.0.1:8000/api'
).replace(/\/+$/, '');

export const USE_MOCK_DATA =
  (import.meta.env.VITE_USE_MOCK_DATA as string | undefined) !== 'false';

export const API_TIMEOUT_MS =
  Number(import.meta.env.VITE_API_TIMEOUT_MS as string | undefined) || 15000;

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  query?: Record<string, string | number | boolean | string[] | undefined>;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
}

const buildUrl = (path: string, query?: RequestOptions['query']): string => {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = new URL(`${API_BASE_URL}${normalizedPath}`);
  if (query) {
    Object.entries(query).forEach(([key, val]) => {
      if (val === undefined) return;
      if (Array.isArray(val)) {
        if (val.length > 0) url.searchParams.set(key, val.join(','));
      } else {
        url.searchParams.set(key, String(val));
      }
    });
  }
  return url.toString();
};

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    query,
    body,
    signal: externalSignal,
    timeoutMs = API_TIMEOUT_MS,
  } = options;

  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  externalSignal?.addEventListener('abort', onExternalAbort, { once: true });

  try {
    const response = await fetch(buildUrl(path, query), {
      method,
      headers: {
        Accept: 'application/json',
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    if (!response.ok) {
      let errorPayload: { code?: string; message?: string; detail?: string; details?: Record<string, unknown> } = {};
      try {
        errorPayload = (await response.json()) as typeof errorPayload;
      } catch {
        // Non-JSON error body
      }
      throw new ApiClientError({
        status: response.status,
        code: errorPayload.code || `HTTP_${response.status}`,
        message:
          errorPayload.message ||
          errorPayload.detail ||
          `FastAPI request failed with status ${response.status}`,
        details: errorPayload.details,
      });
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiClientError({
        status: 408,
        code: 'REQUEST_TIMEOUT',
        message: externalSignal?.aborted
          ? 'Request was cancelled.'
          : `Request timed out after ${timeoutMs} ms.`,
      });
    }
    throw new ApiClientError({
      status: 0,
      code: 'NETWORK_ERROR',
      message:
        err instanceof Error
          ? `Unable to reach FastAPI backend (${err.message}).`
          : 'Network error while contacting FastAPI backend.',
    });
  } finally {
    window.clearTimeout(timeoutId);
    externalSignal?.removeEventListener('abort', onExternalAbort);
  }
}

export const simulateMockDelay = async (ms = 140, signal?: AbortSignal): Promise<void> => {
  await new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const timer = window.setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
};
