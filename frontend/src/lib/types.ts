export type ExportPreset =
  | "opened_downloaded"
  | "downloads"
  | "views"
  | "sharing_changes"
  | "all"
export type ExportScope = "user" | "domain" | "shared_drive"
export type ExportFormat = "csv" | "json" | "bundle"

export interface ExportRequestPayload {
  scope: ExportScope
  user_email: string | null
  shared_drive_id: string | null
  start_time: string
  end_time: string
  preset: ExportPreset
  formats: ExportFormat[]
  timezone: string
}

export interface ExportFile {
  name: string
  bytes: number
  sha256: string
}

export interface ExportManifest {
  id: string
  status: "completed" | "failed"
  created_at: string
  completed_at: string
  elapsed_seconds: number
  request: ExportRequestPayload & { preset_label: string; scope_label: string }
  events: number
  activities: number
  pages: number
  files: Partial<Record<ExportFormat, ExportFile>>
  error?: string
}

export interface TimelineEntry {
  stage: string
  message: string
  timestamp: number
}

export interface ExportJob {
  id: string
  status: "queued" | "running" | "completed" | "failed"
  stage: string
  message: string
  progress: number
  pages: number
  events: number
  created_at: string
  elapsed_seconds: number
  request: ExportRequestPayload
  version: number
  timeline: TimelineEntry[]
  error?: string
  manifest?: ExportManifest
}

export interface HealthResponse {
  status: string
  auth: {
    credentials_present: boolean
    token_present: boolean
    token_valid: boolean
    token_refreshable: boolean
    ready: boolean
  }
}
