import { ApiScheduleEntry, ScheduleEntry, User, AuthLoginResponse, SystemStatus } from "./types";
import { toPeriodNumber } from "./utils";
import { validatePassword, MIN_PASSWORD_LENGTH } from "./password-policy";

export { validatePassword, MIN_PASSWORD_LENGTH };

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_OPTISCHED_API_URL ?? "http://127.0.0.1:8000";

let tokenProvider: (() => Promise<string | null>) | null = null;

/** Set once by AuthProvider, so every request carries the session of the signed-in user. */
export function setTokenProvider(provider: () => Promise<string | null>) {
  tokenProvider = provider;
}

/** Turns an API error into one sentence a person can act on. */
export async function errorMessage(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((d: { loc?: (string | number)[]; msg?: string }) => {
        const field = d.loc?.filter((l) => typeof l === "string" && l !== "body").join(" ");
        return `${field ? `${field.replaceAll("_", " ")}: ` : ""}${d.msg ?? "invalid value"}`;
      })
      .join(". ");
  }
  if (response.status === 401) return "Your session has ended. Sign in again.";
  if (response.status === 403) return "You do not have permission to do this.";
  return fallback;
}

/** JSON request to the OptiSched API. Throws an Error with a readable message. */
export async function api<T>(
  path: string,
  { method = "GET", body, signal }: { method?: string; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetchWithAuth(`${API_BASE_URL}${path}`, {
      method,
      signal,
      headers: body instanceof FormData || body === undefined ? {} : { "Content-Type": "application/json" },
      body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("The OptiSched server is not reachable. Check your connection and try again.");
  }
  if (!response.ok) {
    throw new Error(await errorMessage(response, `The request failed (${response.status}).`));
  }
  return response.json();
}

/** Downloads a file that needs the session token. */
export async function downloadFile(path: string, fallbackName: string, body?: unknown) {
  const response = await fetchWithAuth(`${API_BASE_URL}${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new Error(await errorMessage(response, "The download failed."));
  const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name ?? fallbackName;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function toUiEntry(entry: ApiScheduleEntry): ScheduleEntry {
  return {
    day: entry.day,
    period: toPeriodNumber(entry.period),
    periodName: entry.period,
    startTime: entry.start_time,
    endTime: entry.end_time,
    subject: entry.subject_name,
    faculty: entry.faculty_name,
    room: entry.room_name,
    type: entry.room_type === "lab" ? "Lab" : "Lecture",
    className: entry.class_name,
    subjectCode: entry.subject_code,
    department: entry.department,
    semester: entry.semester,
  };
}

export async function fetchWithAuth(
  url: string,
  options: RequestInit = {},
  getToken?: () => Promise<string | null>,
): Promise<Response> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  const provider = getToken ?? tokenProvider;
  if (provider) {
    try {
      const token = await provider();
      if (token) {
        headers.set("Authorization", `Bearer ${token}`);
      }
    } catch {
      // Continue without token if getToken fails
    }
  }

  return fetch(url, {
    ...options,
    headers,
  });
}

export async function loginUser(email: string, password: string): Promise<AuthLoginResponse> {
  const check = validatePassword(password);
  if (!check.isValid) {
    throw new Error(check.error || `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`);
  }

  const res = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({}));
    throw new Error(errorData.detail || "Authentication failed");
  }
  return res.json();
}

export async function fetchUsers(): Promise<User[]> {
  const res = await fetchWithAuth(`${API_BASE_URL}/api/users`);
  if (!res.ok) {
    throw new Error("Failed to fetch users");
  }
  return res.json();
}

export async function fetchUserById(userId: string): Promise<User> {
  const res = await fetchWithAuth(`${API_BASE_URL}/api/users/${userId}`);
  if (!res.ok) {
    throw new Error(`Failed to fetch user with ID ${userId}`);
  }
  return res.json();
}

export async function createUser(data: {
  email: string;
  password: string;
  role?: "admin" | "faculty" | "student";
  name?: string;
  is_active?: boolean;
}): Promise<User> {
  const check = validatePassword(data.password);
  if (!check.isValid) {
    throw new Error(check.error || `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`);
  }

  const res = await fetchWithAuth(`${API_BASE_URL}/api/users`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to create user");
  }
  return res.json();
}

export async function updateUser(
  userId: string,
  data: {
    email?: string;
    password?: string;
    role?: "admin" | "faculty" | "student";
    name?: string;
    is_active?: boolean;
  }
): Promise<User> {
  if (data.password !== undefined) {
    const check = validatePassword(data.password);
    if (!check.isValid) {
      throw new Error(check.error || `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`);
    }
  }

  const res = await fetchWithAuth(`${API_BASE_URL}/api/users/${userId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to update user");
  }
  return res.json();
}

export async function deleteUser(userId: string): Promise<{ status: string; message: string }> {
  const res = await fetchWithAuth(`${API_BASE_URL}/api/users/${userId}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to delete user");
  }
  return res.json();
}

export async function fetchSystemStatus(): Promise<SystemStatus> {
  const res = await fetchWithAuth(`${API_BASE_URL}/api/admin/system/status`);
  if (!res.ok) {
    throw new Error("Failed to fetch system monitoring status");
  }
  return res.json();
}

