import { useQuery } from "@tanstack/react-query";

import type { Approval, AssistantStatus, DataProfile, Me, RunDetail, Workforce } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(
  path: string,
  init?: { method: "POST" | "DELETE"; body?: unknown },
): Promise<T> {
  // The browser has to set a form's content type itself, because it adds the boundary.
  const isForm = init?.body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: init?.method,
      headers: init?.body && !isForm ? { "Content-Type": "application/json" } : undefined,
      body: isForm ? (init.body as FormData) : init?.body ? JSON.stringify(init.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach NEXUS. Check your connection and try again.");
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    // FastAPI sends a string for our own errors and a list for validation errors.
    const detail = (body as { detail?: unknown } | null)?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg: string }) => d.msg).join(". ")
          : "The API is not responding. Is the backend running?";
    throw new ApiError(response.status, message);
  }
  return body as T;
}

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me") });

export const useDataProfile = () =>
  useQuery({
    queryKey: ["data-profile"],
    queryFn: () => api<DataProfile>("/organization/data"),
  });

export const useAssistantStatus = () =>
  useQuery({
    queryKey: ["assistant-status"],
    queryFn: () => api<AssistantStatus>("/assistant/status"),
  });

export const useWorkforce = () =>
  useQuery({ queryKey: ["agents"], queryFn: () => api<Workforce>("/agents") });

export const useApprovals = () =>
  useQuery({
    queryKey: ["approvals"],
    queryFn: () => api<Approval[]>("/approvals"),
    // Other people's runs and decisions change this list.
    refetchInterval: 15_000,
  });

/** Follows a run while it works, then stops asking. */
export const useRun = (id: number | null) =>
  useQuery({
    queryKey: ["run", id],
    queryFn: () => api<RunDetail>(`/runs/${id}`),
    enabled: id !== null,
    refetchInterval: (query) => (query.state.data?.run.finished_at ? false : 700),
  });
