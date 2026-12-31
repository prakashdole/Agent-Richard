import { getWorkspace, type Workspace } from "./prefs";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId: string | null,
    public retryable: boolean,
    public fields: Record<string, string> | null,
  ) {
    super(message);
  }
}

export type Params = Record<string, string | number | boolean | null | undefined>;

export function withQuery(path: string, params?: Params): string {
  if (!params) return path;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "" || value === false) continue;
    query.set(key, value === true ? "1" : String(value));
  }
  const text = query.toString();
  return text ? `${path}${path.includes("?") ? "&" : "?"}${text}` : path;
}

async function send(method: string, path: string, body: unknown, workspace: Workspace): Promise<Response> {
  const headers: Record<string, string> = { "X-Richard": "1", "X-Richard-Workspace": workspace, Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  // One fresh key per user action (CONTRACT §5).
  if (method === "POST") headers["Idempotency-Key"] = crypto.randomUUID();
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "offline", "Richard's local server did not answer. Check that it is running, then retry.", null, true, null);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      data?.code ?? "error",
      data?.message ?? `The request failed (${response.status}).`,
      data?.request_id ?? response.headers.get("x-request-id"),
      data?.retryable ?? response.status >= 500,
      data?.fields ?? null,
    );
  }
  return response;
}

export async function request<T>(method: string, path: string, body?: unknown, workspace: Workspace = getWorkspace()): Promise<T> {
  const response = await send(method, path, body, workspace);
  const text = await response.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError(response.status, "bad_response", "The server sent something Richard could not read.", null, true, null);
  }
}

export const get = <T>(path: string, params?: Params) => request<T>("GET", withQuery(path, params));
export const post = <T>(path: string, body: unknown = {}) => request<T>("POST", path, body);
export const patch = <T>(path: string, body: unknown) => request<T>("PATCH", path, body);
export const del = <T>(path: string) => request<T>("DELETE", path);

/** Send a file as the raw request body. XMLHttpRequest, because fetch cannot report upload progress. */
export function upload<T>(path: string, file: File, onProgress: (share: number) => void, signal: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const fail = (message: string, code = "offline") => reject(new ApiError(xhr.status, code, message, null, true, null));
    xhr.open("POST", `/api/v1${path}`);
    xhr.setRequestHeader("X-Richard", "1");
    xhr.setRequestHeader("X-Richard-Workspace", getWorkspace());
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.setRequestHeader("Idempotency-Key", crypto.randomUUID());
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.upload.onload = () => onProgress(1);
    xhr.onerror = () => fail("Richard's local server did not answer. Check that it is running, then retry.");
    xhr.onabort = () => fail("Upload stopped. Nothing was kept.", "cancelled");
    xhr.onload = () => {
      let data: { code?: string; message?: string; request_id?: string; fields?: Record<string, string> } | null = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* handled below */
      }
      if (xhr.status >= 200 && xhr.status < 300 && data) return resolve(data as T);
      reject(new ApiError(xhr.status, data?.code ?? "error", data?.message ?? `The upload failed (${xhr.status}).`, data?.request_id ?? null, false, data?.fields ?? null));
    };
    signal.addEventListener("abort", () => xhr.abort());
    xhr.send(file);
  });
}

/** Download a server response (export) as a file without putting secrets in the URL. */
export async function download(method: "GET" | "POST", path: string, filename: string, body?: unknown) {
  const response = await send(method, path, body, getWorkspace());
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const errorText = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong.");
