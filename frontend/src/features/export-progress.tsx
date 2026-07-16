import { AlertCircle, Archive, Check, ChevronDown, Circle, Clock3, Download, ExternalLink, FileKey2, FileSearch, KeyRound, Loader2, RefreshCw, ShieldCheck, UploadCloud } from "lucide-react"
import { useRef, useState, type ChangeEvent, type DragEvent } from "react"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import type { ExportJob, HealthResponse } from "@/lib/types"
import { formatCount, formatDuration } from "@/lib/utils"

type AuthStatus = HealthResponse["auth"]

export function ExportProgress({
  job,
  auth,
  onRefreshAuth,
}: {
  job: ExportJob | null
  auth: AuthStatus | null
  onRefreshAuth: () => Promise<void>
}) {
  if (!job) {
    if (!auth?.ready) {
      return <OnboardingPanel auth={auth} onRefresh={onRefreshAuth} />
    }
    return (
      <section className="workspace-panel progress-panel" aria-labelledby="progress-title">
        <div className="section-heading">
          <div>
            <h2 id="progress-title">Export progress</h2>
            <p>Live pages, events, and file-writing status.</p>
          </div>
          <FileSearch className="section-icon" aria-hidden="true" />
        </div>
        <div className="progress-empty">
          <span className="empty-icon"><FileSearch aria-hidden="true" /></span>
          <div>
            <strong>Ready for a new export</strong>
            <p>Progress will appear here as each API page arrives.</p>
          </div>
        </div>
      </section>
    )
  }

  const failed = job.status === "failed"
  const complete = job.status === "completed"
  const latestTimeline = job.timeline.slice(-5)
  const scopeLabel = job.request.scope === "domain"
    ? "All Workspace users"
    : job.request.scope === "shared_drive"
      ? "Shared drive"
      : job.request.user_email

  return (
    <section className="workspace-panel progress-panel" aria-labelledby="progress-title" aria-live="polite">
      <div className="section-heading">
        <div>
          <h2 id="progress-title">Export progress</h2>
          <p className="active-run">{scopeLabel}</p>
        </div>
        <Status status={job.status} />
      </div>

      <div className="progress-summary">
        <div className="progress-value">{Math.round(job.progress)}%</div>
        <div className="progress-track" aria-label={`${Math.round(job.progress)} percent complete`}>
          <span
            className={`progress-fill ${failed ? "is-failed" : ""}`}
            style={{ transform: `scaleX(${Math.max(0, Math.min(100, job.progress)) / 100})` }}
          />
        </div>
      </div>

      <div className="progress-metrics">
        <Metric label="Stage" value={job.message} active={!failed && !complete} />
        <Metric label="Events" value={formatCount(job.events)} />
        <Metric label="Pages" value={formatCount(job.pages)} />
        <Metric label="Elapsed" value={formatDuration(job.elapsed_seconds)} mono />
      </div>

      <div className="activity-heading">
        <h3>Activity</h3>
        <span>Live updates</span>
      </div>
      <ol className="activity-log">
        {latestTimeline.map((entry, index) => {
          const current = index === latestTimeline.length - 1 && !complete && !failed
          return (
            <li key={`${entry.timestamp}-${entry.stage}`} className={current ? "is-current" : "is-done"}>
              <span className="activity-node">
                {current ? <Loader2 aria-hidden="true" /> : <Check aria-hidden="true" />}
              </span>
              <span>{entry.message}</span>
              <time>{new Date(entry.timestamp * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>
            </li>
          )
        })}
        {failed ? (
          <li className="is-failed">
            <span className="activity-node"><AlertCircle aria-hidden="true" /></span>
            <span>{job.error || job.message}</span>
          </li>
        ) : null}
      </ol>

      {complete && job.manifest ? (
        <div className="completed-actions">
          <span><Check className="h-4 w-4" /> Files preserved in a unique export folder</span>
          <div>
            {job.manifest.files.csv ? (
              <Button variant="outline" size="sm" onClick={() => window.location.assign(api.downloadUrl(job.id, "csv"))}>
                <Download className="h-3.5 w-3.5" /> CSV
              </Button>
            ) : null}
            {job.manifest.files.json ? (
              <Button variant="outline" size="sm" onClick={() => window.location.assign(api.downloadUrl(job.id, "json"))}>
                <Download className="h-3.5 w-3.5" /> JSON
              </Button>
            ) : null}
            {job.manifest.files.bundle ? (
              <Button variant="outline" size="sm" onClick={() => window.location.assign(api.downloadUrl(job.id, "bundle"))}>
                <Archive className="h-3.5 w-3.5" /> Evidence ZIP
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  )
}

function OnboardingPanel({ auth, onRefresh }: { auth: AuthStatus | null; onRefresh: () => Promise<void> }) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const authorizationReady = Boolean(auth?.token_valid || auth?.token_refreshable)

  const uploadFile = async (file: File | undefined) => {
    if (!file) return
    if (!file.name.toLowerCase().endsWith(".json")) {
      setUploadError("Choose the JSON file downloaded from Google Cloud")
      return
    }
    if (file.size > 128 * 1024) {
      setUploadError("OAuth file must be smaller than 128 KB")
      return
    }
    setUploading(true)
    setUploadError(null)
    try {
      await api.uploadCredentials(file)
      await onRefresh()
    } catch (caught) {
      setUploadError(caught instanceof Error ? caught.message : "Could not store the OAuth file")
    } finally {
      setUploading(false)
    }
  }

  const handleDrop = (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault()
    setDragging(false)
    void uploadFile(event.dataTransfer.files[0])
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    void uploadFile(event.target.files?.[0])
    event.target.value = ""
  }

  const steps = [
    {
      complete: Boolean(auth?.credentials_present),
      icon: FileKey2,
      title: "Add the OAuth app file",
      detail: auth?.credentials_present ? "credentials.json found" : "Place your Desktop app JSON at credentials.json",
    },
    {
      complete: authorizationReady,
      icon: KeyRound,
      title: "Authorize Workspace access",
      detail: authorizationReady ? "Local authorization is ready" : "Run make auth and approve read-only access",
    },
    {
      complete: Boolean(auth?.ready),
      icon: ShieldCheck,
      title: "Start an evidence export",
      detail: "Choose an account, time range, and output formats",
    },
  ]

  return (
    <section className="workspace-panel progress-panel onboarding-panel" aria-labelledby="setup-title">
      <div className="section-heading">
        <div>
          <h2 id="setup-title">Connect Google Workspace</h2>
          <p>Your OAuth files stay on this computer.</p>
        </div>
        <KeyRound className="section-icon" aria-hidden="true" />
      </div>
      <ol className="onboarding-steps">
        {steps.map(({ complete, icon: Icon, title, detail }, index) => (
          <li key={title} className={complete ? "is-complete" : index === 0 || steps[index - 1].complete ? "is-current" : ""}>
            <span className="onboarding-icon">{complete ? <Check aria-hidden="true" /> : <Icon aria-hidden="true" />}</span>
            <div>
              <strong>{title}</strong>
              <span>{detail}</span>
            </div>
          </li>
        ))}
      </ol>
      {!auth?.credentials_present ? (
        <div className="credential-intake">
          <input
            ref={fileInputRef}
            className="sr-only"
            type="file"
            accept=".json,application/json"
            onChange={handleFileChange}
          />
          <button
            type="button"
            className={`credential-dropzone ${dragging ? "is-dragging" : ""}`}
            onClick={() => fileInputRef.current?.click()}
            onDragEnter={() => setDragging(true)}
            onDragLeave={() => setDragging(false)}
            onDragOver={(event) => event.preventDefault()}
            onDrop={handleDrop}
            disabled={uploading}
          >
            {uploading ? <Loader2 className="is-spinning" aria-hidden="true" /> : <UploadCloud aria-hidden="true" />}
            <span>
              <strong>{uploading ? "Validating OAuth file" : "Drop credentials JSON here"}</strong>
              <small>or choose the file from your computer</small>
            </span>
          </button>
          {uploadError ? <p className="credential-error" role="alert">{uploadError}</p> : null}
        </div>
      ) : null}
      <details className="credential-guide">
        <summary>
          <span>How to create the OAuth file</span>
          <ChevronDown aria-hidden="true" />
        </summary>
        <ol>
          <li>Create or select a project, then enable the Admin SDK API.</li>
          <li>Open Google Auth platform &gt; Branding and configure the app.</li>
          <li>Choose an Internal audience for Workspace-only use.</li>
          <li>Open Clients, create a client, and choose Desktop app.</li>
          <li>Download the JSON file, then drop it above.</li>
        </ol>
        <a href="https://developers.google.com/workspace/admin/reports/v1/quickstart/python" target="_blank" rel="noreferrer">
          Open Google&apos;s setup guide <ExternalLink aria-hidden="true" />
        </a>
      </details>
      <div className="onboarding-footer">
        <code>{auth?.credentials_present ? "make auth" : "credentials.json"}</code>
        <Button variant="outline" size="sm" onClick={() => void onRefresh()}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Check again
        </Button>
      </div>
    </section>
  )
}

function Status({ status }: { status: ExportJob["status"] }) {
  const icon = status === "failed" ? <AlertCircle /> : status === "completed" ? <Check /> : status === "queued" ? <Clock3 /> : <Circle />
  return <span className={`status status-${status}`}>{icon}{status}</span>
}

function Metric({ label, value, active, mono }: { label: string; value: string; active?: boolean; mono?: boolean }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong className={mono ? "font-mono" : ""}>{value}{active ? <i aria-hidden="true" /> : null}</strong>
    </div>
  )
}
