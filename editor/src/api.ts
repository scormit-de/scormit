// Zugriff auf /api/v1 mit Sitzungs-Cookie und CSRF-Header (Double Submit wie in HTML-Share).
// Antworthülle: Erfolg {data, meta}, Fehler {error: {code, message, field, current}}.

export class ApiError extends Error {
  status: number;
  code: string;
  field: string | null;
  current: unknown;

  constructor(status: number, code: string, message: string, field: string | null = null, current: unknown = undefined) {
    super(message);
    this.status = status;
    this.code = code;
    this.field = field;
    this.current = current;
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : '';
}

export interface ApiOptions {
  method?: string;
  body?: unknown;
  ifMatch?: number;
  form?: FormData;
}

export async function api<T>(path: string, opts: ApiOptions = {}): Promise<T> {
  const method = opts.method ?? (opts.body !== undefined || opts.form ? 'POST' : 'GET');
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken();
  if (opts.ifMatch !== undefined) headers['If-Match'] = `"${opts.ifMatch}"`;
  let body: BodyInit | undefined;
  if (opts.form) {
    body = opts.form;
  } else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, { method, headers, body, credentials: 'same-origin' });
  } catch {
    throw new ApiError(0, 'OFFLINE', 'Keine Verbindung zum Server. Deine Änderung ist noch nicht gespeichert.');
  }
  if (res.status === 204) return undefined as T;
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    const e = json?.error ?? {};
    if (res.status === 401) {
      window.location.href = '/';
    }
    throw new ApiError(res.status, e.code ?? 'HTTP_ERROR', e.message ?? `Fehler ${res.status}`, e.field ?? null, e.current);
  }
  return json?.data as T;
}
