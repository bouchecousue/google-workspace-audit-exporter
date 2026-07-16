import { zodResolver } from "@hookform/resolvers/zod"
import {
  CalendarRange,
  FolderKey,
  PackageCheck,
  Play,
  ShieldCheck,
  UserRound,
  UsersRound,
} from "lucide-react"
import { Controller, useForm } from "react-hook-form"
import { z } from "zod"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Select } from "@/components/ui/select"
import type { ExportFormat, ExportRequestPayload } from "@/lib/types"

const schema = z
  .object({
    scope: z.enum(["user", "domain", "shared_drive"]),
    user_email: z.string(),
    shared_drive_id: z.string(),
    start_local: z.string().min(1, "Choose a start date and time"),
    end_local: z.string().min(1, "Choose an end date and time"),
    preset: z.enum(["opened_downloaded", "downloads", "views", "sharing_changes", "all"]),
    csv: z.boolean(),
    json: z.boolean(),
    bundle: z.boolean(),
  })
  .superRefine((value, context) => {
    if (value.scope === "user" && !z.string().email().safeParse(value.user_email).success) {
      context.addIssue({ code: "custom", message: "Enter a valid Workspace email", path: ["user_email"] })
    }
    if (value.scope === "shared_drive" && !/^[A-Za-z0-9_-]{5,200}$/.test(value.shared_drive_id)) {
      context.addIssue({ code: "custom", message: "Enter a valid shared drive ID", path: ["shared_drive_id"] })
    }
    if (!value.csv && !value.json && !value.bundle) {
      context.addIssue({ code: "custom", message: "Choose at least one format", path: ["csv"] })
    }
    if (value.start_local && value.end_local && new Date(value.end_local) <= new Date(value.start_local)) {
      context.addIssue({ code: "custom", message: "End must be after start", path: ["end_local"] })
    }
  })

type FormValues = z.infer<typeof schema>

function toLocalInputValue(value: Date): string {
  const localTime = new Date(value.getTime() - value.getTimezoneOffset() * 60_000)
  return localTime.toISOString().slice(0, 16)
}

interface ExportFormProps {
  onSubmit: (payload: ExportRequestPayload) => Promise<void>
  disabled: boolean
  authReady: boolean
}

export function ExportForm({ onSubmit, disabled, authReady }: ExportFormProps) {
  const defaultEnd = new Date()
  defaultEnd.setSeconds(0, 0)
  const defaultStart = new Date(defaultEnd.getTime() - 24 * 60 * 60 * 1000)
  const {
    register,
    control,
    handleSubmit,
    watch,
    formState: { errors },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      scope: "user",
      user_email: "",
      shared_drive_id: "",
      start_local: toLocalInputValue(defaultStart),
      end_local: toLocalInputValue(defaultEnd),
      preset: "opened_downloaded",
      csv: true,
      json: true,
      bundle: true,
    },
  })
  const scope = watch("scope")
  const preset = watch("preset")

  const submit = handleSubmit(async (values) => {
    const formats: ExportFormat[] = []
    if (values.csv) formats.push("csv")
    if (values.json) formats.push("json")
    if (values.bundle) formats.push("bundle")
    await onSubmit({
      scope: values.scope,
      user_email: values.scope === "user" ? values.user_email : null,
      shared_drive_id: values.scope === "shared_drive" ? values.shared_drive_id : null,
      start_time: new Date(values.start_local).toISOString(),
      end_time: new Date(values.end_local).toISOString(),
      preset: values.preset,
      formats,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Paris",
    })
  })

  return (
    <section className="workspace-panel export-form-panel" aria-labelledby="create-export-title">
      <div className="section-heading">
        <div>
          <h2 id="create-export-title">Create export</h2>
          <p>Query Drive audit activity without console row limits.</p>
        </div>
        <CalendarRange className="section-icon" aria-hidden="true" />
      </div>

      <form onSubmit={submit} className="export-form" noValidate>
        <fieldset className="scope-fieldset">
          <legend>Audit scope</legend>
          <Controller
            name="scope"
            control={control}
            render={({ field }) => (
              <div className="scope-segments" role="radiogroup" aria-label="Audit scope">
                {[
                  { value: "user" as const, label: "User", icon: UserRound },
                  { value: "domain" as const, label: "All users", icon: UsersRound },
                  { value: "shared_drive" as const, label: "Shared drive", icon: FolderKey },
                ].map(({ value, label, icon: Icon }) => (
                  <button
                    key={value}
                    type="button"
                    role="radio"
                    aria-checked={field.value === value}
                    className={field.value === value ? "is-active" : ""}
                    onClick={() => field.onChange(value)}
                  >
                    <Icon aria-hidden="true" />
                    <span>{label}</span>
                  </button>
                ))}
              </div>
            )}
          />
        </fieldset>

        {scope === "user" ? (
          <Field label="User email" error={errors.user_email?.message} htmlFor="user-email">
            <Input
              id="user-email"
              type="email"
              autoComplete="email"
              aria-invalid={Boolean(errors.user_email)}
              {...register("user_email")}
            />
          </Field>
        ) : scope === "shared_drive" ? (
          <Field
            label="Shared drive ID"
            hint="From the Drive URL"
            error={errors.shared_drive_id?.message}
            htmlFor="shared-drive-id"
          >
            <Input
              id="shared-drive-id"
              autoComplete="off"
              aria-invalid={Boolean(errors.shared_drive_id)}
              {...register("shared_drive_id")}
            />
          </Field>
        ) : (
          <div className="scope-summary">
            <UsersRound aria-hidden="true" />
            <span><strong>All Workspace users</strong>{" "}Domain-wide Drive audit activity</span>
          </div>
        )}

        <div className="date-grid">
          <Field label="Start date/time" error={errors.start_local?.message} htmlFor="start-local">
            <Input id="start-local" type="datetime-local" {...register("start_local")} />
          </Field>
          <Field
            label="End date/time"
            hint="Exclusive"
            error={errors.end_local?.message}
            htmlFor="end-local"
          >
            <Input id="end-local" type="datetime-local" {...register("end_local")} />
          </Field>
        </div>

        <Field label="Activity preset" htmlFor="activity-preset">
          <Controller
            name="preset"
            control={control}
            render={({ field }) => (
              <Select
                value={field.value}
                onValueChange={field.onChange}
                ariaLabel="Activity preset"
                options={[
                  { value: "opened_downloaded", label: "Opened or downloaded" },
                  { value: "downloads", label: "Downloads only" },
                  { value: "views", label: "Views and opens" },
                  { value: "sharing_changes", label: "Sharing and permission changes" },
                  { value: "all", label: "All Drive activity" },
                ]}
              />
            )}
          />
          <p className="field-description">
            {preset === "sharing_changes"
              ? "Includes access, ownership, link-sharing, membership, and shared-drive setting changes."
              : preset === "opened_downloaded"
                ? "Includes view, access, sync, prefetch, and download events."
                : preset === "all"
                  ? "Includes every Drive audit event available in the selected period."
                  : preset === "downloads"
                    ? "Includes explicit Drive download events."
                    : "Includes view, access, and prefetch events."}
          </p>
        </Field>

        <fieldset className="format-fieldset">
          <legend>Output format</legend>
          <Controller
            name="csv"
            control={control}
            render={({ field }) => (
              <Checkbox
                checked={field.value}
                onCheckedChange={(checked) => field.onChange(checked === true)}
                label="CSV"
                description="Flattened event rows for analysis"
              />
            )}
          />
          <Controller
            name="json"
            control={control}
            render={({ field }) => (
              <Checkbox
                checked={field.value}
                onCheckedChange={(checked) => field.onChange(checked === true)}
                label="Raw JSON"
                description="Original API activity structure"
              />
            )}
          />
          <Controller
            name="bundle"
            control={control}
            render={({ field }) => (
              <Checkbox
                checked={field.value}
                onCheckedChange={(checked) => field.onChange(checked === true)}
                label="Evidence ZIP"
                description="CSV, JSON, manifest, and SHA-256 checksums"
              />
            )}
          />
          <div className="bundle-recommendation">
            <PackageCheck aria-hidden="true" /> Recommended for evidence preservation
          </div>
          {errors.csv ? <p className="field-error" role="alert">{errors.csv.message}</p> : null}
        </fieldset>

        <div className="form-footer">
          <div className={`auth-inline ${authReady ? "is-ready" : "is-error"}`}>
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            <span>{authReady ? "Authorization ready" : "Google authorization required"}</span>
          </div>
          <Button type="submit" disabled={disabled || !authReady}>
            <Play className="h-4 w-4 fill-current" aria-hidden="true" />
            {disabled ? "Export running" : "Start export"}
          </Button>
        </div>
      </form>
    </section>
  )
}

function Field({
  label,
  hint,
  error,
  htmlFor,
  children,
}: {
  label: string
  hint?: string
  error?: string
  htmlFor: string
  children: React.ReactNode
}) {
  return (
    <div className="form-field">
      <label htmlFor={htmlFor}>
        {label}
        {hint ? <span aria-hidden="true">{hint}</span> : null}
      </label>
      {children}
      {error ? <p className="field-error" role="alert">{error}</p> : null}
    </div>
  )
}
