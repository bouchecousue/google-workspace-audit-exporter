import type {
  ExportJob,
  ExportManifest,
  ExportFormat,
  ExportRequestPayload,
  HealthResponse,
} from "@/lib/types"

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init)
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(body.detail || "Request failed")
  }
  return response.json() as Promise<T>
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  uploadCredentials: (file: File) =>
    request<{ status: string; credentials_present: boolean }>("/api/setup/credentials", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: file,
    }),
  exports: () => request<{ items: ExportManifest[] }>("/api/exports"),
  createExport: (payload: ExportRequestPayload) =>
    request<ExportJob>("/api/exports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  eventsUrl: (id: string) => `/api/exports/${id}/events`,
  downloadUrl: (id: string, format: ExportFormat) =>
    `/api/exports/${id}/download/${format}`,
}
