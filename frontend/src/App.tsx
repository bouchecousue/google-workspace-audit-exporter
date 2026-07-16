import * as TooltipPrimitive from "@radix-ui/react-tooltip"
import { Archive, Moon, Sun } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Tooltip } from "@/components/ui/tooltip"
import { ExportForm } from "@/features/export-form"
import { ExportHistory } from "@/features/export-history"
import { ExportProgress } from "@/features/export-progress"
import { api } from "@/lib/api"
import type { ExportJob, ExportManifest, ExportRequestPayload, HealthResponse } from "@/lib/types"
import { useTheme } from "@/theme"

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [history, setHistory] = useState<ExportManifest[]>([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [activeJob, setActiveJob] = useState<ExportJob | null>(null)
  const [error, setError] = useState<string | null>(null)
  const eventSourceRef = useRef<EventSource | null>(null)
  const { theme, toggleTheme } = useTheme()

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const response = await api.exports()
      setHistory(response.items)
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to check authorization")
    }
  }, [])

  useEffect(() => {
    void Promise.all([refreshHealth(), loadHistory()]).catch((caught) => {
      setError(caught instanceof Error ? caught.message : "Unable to load the application")
    })
    return () => eventSourceRef.current?.close()
  }, [loadHistory, refreshHealth])

  const watchJob = useCallback((job: ExportJob) => {
    eventSourceRef.current?.close()
    setActiveJob(job)
    const source = new EventSource(api.eventsUrl(job.id))
    eventSourceRef.current = source
    source.addEventListener("progress", (event) => {
      const next = JSON.parse((event as MessageEvent).data) as ExportJob
      setActiveJob(next)
      if (next.status === "completed" || next.status === "failed") {
        source.close()
        void loadHistory()
      }
    })
    source.onerror = () => {
      source.close()
      setError("Live progress connection was interrupted")
    }
  }, [loadHistory])

  const createExport = async (payload: ExportRequestPayload) => {
    setError(null)
    try {
      const job = await api.createExport(payload)
      watchJob(job)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not start export")
    }
  }

  const authReady = Boolean(health?.auth.ready)
  const jobRunning = activeJob?.status === "queued" || activeJob?.status === "running"

  return (
    <TooltipPrimitive.Provider skipDelayDuration={250}>
      <div className="app-shell">
        <header className="topbar">
          <div className="brand">
            <span className="brand-mark"><Archive aria-hidden="true" /></span>
            <div>
              <strong>Google Workspace Audit Exporter</strong>
              <span>Drive evidence exports</span>
            </div>
          </div>
          <div className="topbar-actions">
            <span className={`connection-status ${health === null ? "is-pending" : authReady ? "is-ready" : "is-error"}`}>
              <i aria-hidden="true" />
              {health === null ? "Checking authorization" : authReady ? "Google Admin connected" : "Setup required"}
            </span>
            <Tooltip label={theme === "dark" ? "Use light theme" : "Use dark theme"}>
              <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label="Toggle theme">
                {theme === "dark" ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}
              </Button>
            </Tooltip>
          </div>
        </header>

        <main>
          {error ? (
            <div className="error-banner" role="alert">
              <span>{error}</span>
              <button type="button" onClick={() => setError(null)}>Dismiss</button>
            </div>
          ) : null}
          <div className="workspace-grid">
            <ExportForm onSubmit={createExport} disabled={Boolean(jobRunning)} authReady={authReady} />
            <ExportProgress job={activeJob} auth={health?.auth ?? null} onRefreshAuth={refreshHealth} />
          </div>
          <ExportHistory items={history} loading={historyLoading} />
        </main>
      </div>
    </TooltipPrimitive.Provider>
  )
}
