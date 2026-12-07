import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type Problem = {
  status: number;
  code: string;
  detail?: string;
  errors?: Record<string, string[]>;
};

const NO_REFRESH = ["/auth/login", "/auth/refresh", "/auth/password/"];

function cookie(name: string): string | undefined {
  return document.cookie
    .split("; ")
    .find((part) => part.startsWith(`${name}=`))
    ?.slice(name.length + 1);
}

async function send(request: Request): Promise<Response> {
  if (!["GET", "HEAD"].includes(request.method)) {
    if (!cookie("csrftoken")) await fetch("/api/v1/auth/csrf");
    request.headers.set("X-CSRFToken", cookie("csrftoken") ?? "");
  }
  return fetch(request);
}

let refreshing: Promise<boolean> | null = null;

async function refreshOnce(): Promise<boolean> {
  const attempt = () => send(new Request(new URL("/api/v1/auth/refresh", location.origin), { method: "POST" }));
  const run = async () => {
    let response = await attempt();
    if (response.status === 409) {
      // Another tab rotated the token a moment ago; its cookies are now ours too.
      await new Promise((resolve) => setTimeout(resolve, 500));
      response = await attempt();
    }
    return response.ok;
  };
  // The lock stops two tabs presenting the same single-use token.
  return navigator.locks ? navigator.locks.request("hotelos-refresh", run) : run();
}

async function authFetch(request: Request): Promise<Response> {
  const retry = request.clone();
  const response = await send(request);
  if (response.status !== 401 || NO_REFRESH.some((path) => request.url.includes(path))) {
    return response;
  }
  refreshing ??= refreshOnce().finally(() => (refreshing = null));
  return (await refreshing) ? send(retry) : response;
}

export const api = createClient<paths>({
  baseUrl: typeof window === "undefined" ? "" : window.location.origin,
  fetch: authFetch,
});

export class ApiError extends Error {
  constructor(public problem: Problem) {
    super(problem.code);
  }
}

/** Returns the response body, or throws an ApiError carrying the problem details. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await call;
  } catch {
    throw new ApiError({ status: 0, code: "network" });
  }
  const { data, error, response } = result;
  if (!response.ok) {
    const problem = error as Partial<Problem> | undefined;
    throw new ApiError({ ...problem, status: response.status, code: problem?.code ?? "generic" });
  }
  return data as T;
}

/** For screens whose path is chosen at run time; everything else uses the typed `api`. */
export async function request<T>(
  method: "GET" | "POST" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const form = body instanceof FormData;
  const send = authFetch(
    new Request(new URL(`/api/v1${path}`, location.origin), {
      method,
      headers: form || body === undefined ? headers : { "Content-Type": "application/json", ...headers },
      body: form ? body : body === undefined ? undefined : JSON.stringify(body),
    }),
  );
  return unwrap<T>(
    send.then(async (response) => {
      const text = await response.text();
      let parsed: unknown;
      try {
        parsed = text ? JSON.parse(text) : undefined;
      } catch {
        parsed = undefined;
      }
      return response.ok ? { data: parsed as T, response } : { error: parsed, response };
    }),
  );
}

/** Saves a file the server generates. A plain link would not renew an expired sign-in. */
export async function download(method: "GET" | "POST", path: string, filename: string) {
  const response = await authFetch(
    new Request(new URL(`/api/v1${path}`, location.origin), { method }),
  );
  if (!response.ok) {
    const problem = (await response.json().catch(() => undefined)) as Partial<Problem> | undefined;
    throw new ApiError({ ...problem, status: response.status, code: problem?.code ?? "generic" });
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
