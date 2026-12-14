/** Thin fetch wrapper for the WattTwin backend. JWT lives in sessionStorage (dev-grade). */
const BASE: string =
  (import.meta as unknown as { env: Record<string, string | undefined> }).env.VITE_API_URL ??
  'http://localhost:8000/api/v1';

export interface AuthUser {
  name: string;
  role: 'admin' | 'engineer' | 'approver' | 'auditor';
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

const TOKEN_KEY = 'wt_token';
const USER_KEY = 'wt_user';

function safeGet(k: string): string | null {
  try {
    return sessionStorage.getItem(k);
  } catch {
    return null;
  }
}
function safeSet(k: string, v: string | null): void {
  try {
    if (v === null) sessionStorage.removeItem(k);
    else sessionStorage.setItem(k, v);
  } catch {
    /* storage unavailable: session lasts until reload */
  }
}

let token: string | null = safeGet(TOKEN_KEY);
let unauthorizedHandler: (() => void) | null = null;

export const getStoredUser = (): AuthUser | null => {
  const raw = safeGet(USER_KEY);
  return token && raw ? (JSON.parse(raw) as AuthUser) : null;
};
export const onUnauthorized = (fn: () => void): (() => void) => {
  unauthorizedHandler = fn;
  return () => {
    unauthorizedHandler = null;
  };
};

async function request<T>(method: string, path: string, body?: unknown, raw = false): Promise<T> {
  const res = await fetch(BASE + path, {
    method,
    headers: {
      ...(body !== undefined ? { 'content-type': 'application/json' } : {}),
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && path !== '/auth/login') {
    token = null;
    safeSet(TOKEN_KEY, null);
    unauthorizedHandler?.();
  }
  if (!res.ok) {
    let code = 'ERROR';
    let msg = res.statusText;
    try {
      const j = await res.json();
      const d = j.detail ?? j;
      code = j.code ?? d?.code ?? code;
      msg = typeof d === 'string' ? d : JSON.stringify(d);
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, code, msg);
  }
  return (raw ? await res.text() : await res.json()) as T;
}

export const api = {
  get: <T>(p: string) => request<T>('GET', p),
  text: (p: string) => request<string>('GET', p, undefined, true),
  post: <T>(p: string, body?: unknown) => request<T>('POST', p, body ?? {}),
};

export async function login(username: string, password: string): Promise<AuthUser> {
  const r = await request<{ accessToken: string; user: AuthUser }>('POST', '/auth/login', {
    username,
    password,
  });
  token = r.accessToken;
  safeSet(TOKEN_KEY, token);
  safeSet(USER_KEY, JSON.stringify(r.user));
  return r.user;
}

export function logout(): void {
  token = null;
  safeSet(TOKEN_KEY, null);
  safeSet(USER_KEY, null);
}
