import { AlertCircle, Archive, Check, FileJson, FileSpreadsheet, History } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Tooltip } from "@/components/ui/tooltip"
import { api } from "@/lib/api"
import type { ExportManifest } from "@/lib/types"
import { formatBytes, formatCount, formatRange } from "@/lib/utils"

export function ExportHistory({ items, loading }: { items: ExportManifest[]; loading: boolean }) {
  return (
    <section className="history-section" aria-labelledby="history-title">
      <div className="history-header">
        <div>
          <h2 id="history-title">Recent exports</h2>
          <p>Completed and failed runs preserved on this machine.</p>
        </div>
        <span>{items.length} total</span>
      </div>

      <div className="history-table-wrap">
        <table className="history-table">
          <thead>
            <tr>
              <th>Scope</th>
              <th>Range</th>
              <th>Activity</th>
              <th>Events</th>
              <th>Created</th>
              <th>Status</th>
              <th className="files-column">Files</th>
            </tr>
          </thead>
          <tbody>
            {loading ? <SkeletonRows /> : null}
            {!loading && items.length === 0 ? (
              <tr className="empty-row">
                <td colSpan={7}>
                  <History aria-hidden="true" /> No web exports yet. Your first completed run will appear here.
                </td>
              </tr>
            ) : null}
            {!loading && items.map((item) => (
              <tr key={item.id} className="history-row">
                <td data-label="Scope"><strong>{item.request.scope_label || item.request.user_email || "All users"}</strong></td>
                <td data-label="Range">{formatRange(item.request.start_time, item.request.end_time)}</td>
                <td data-label="Activity">{item.request.preset_label}</td>
                <td data-label="Events" className="font-mono">{formatCount(item.events)}</td>
                <td data-label="Created">
                  <time dateTime={item.created_at}>
                    {new Date(item.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
                  </time>
                </td>
                <td data-label="Status">
                  <span className={`status status-${item.status}`}>
                    {item.status === "completed" ? <Check /> : <AlertCircle />}
                    {item.status}
                  </span>
                </td>
                <td data-label="Files" className="files-column">
                  <div className="file-actions">
                    {item.files.csv ? (
                      <Tooltip label={`Download CSV · ${formatBytes(item.files.csv.bytes)}`}>
                        <Button
                          aria-label="Download CSV"
                          variant="outline"
                          size="sm"
                          onClick={() => window.location.assign(api.downloadUrl(item.id, "csv"))}
                        >
                          <FileSpreadsheet className="h-3.5 w-3.5" /> CSV
                        </Button>
                      </Tooltip>
                    ) : null}
                    {item.files.json ? (
                      <Tooltip label={`Download raw JSON · ${formatBytes(item.files.json.bytes)}`}>
                        <Button
                          aria-label="Download raw JSON"
                          variant="outline"
                          size="sm"
                          onClick={() => window.location.assign(api.downloadUrl(item.id, "json"))}
                        >
                          <FileJson className="h-3.5 w-3.5" /> JSON
                        </Button>
                      </Tooltip>
                    ) : null}
                    {item.files.bundle ? (
                      <Tooltip label={`Download evidence ZIP · ${formatBytes(item.files.bundle.bytes)}`}>
                        <Button
                          aria-label="Download evidence ZIP"
                          variant="outline"
                          size="sm"
                          onClick={() => window.location.assign(api.downloadUrl(item.id, "bundle"))}
                        >
                          <Archive className="h-3.5 w-3.5" /> ZIP
                        </Button>
                      </Tooltip>
                    ) : null}
                    {!item.files.csv && !item.files.json && !item.files.bundle ? <span className="no-files">No files</span> : null}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function SkeletonRows() {
  return Array.from({ length: 3 }, (_, index) => (
    <tr key={index} className="skeleton-row" aria-hidden="true">
      {Array.from({ length: 7 }, (__, cell) => <td key={cell}><span /></td>)}
    </tr>
  ))
}
