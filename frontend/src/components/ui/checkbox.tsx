import * as CheckboxPrimitive from "@radix-ui/react-checkbox"
import { Check } from "lucide-react"
import { cn } from "@/lib/utils"

interface CheckboxProps extends CheckboxPrimitive.CheckboxProps {
  label: string
  description?: string
}

export function Checkbox({ label, description, className, ...props }: CheckboxProps) {
  const id = props.id ?? `checkbox-${label.toLowerCase().replace(/\s+/g, "-")}`
  return (
    <label htmlFor={id} className="flex min-h-10 cursor-pointer items-start gap-3 py-1.5">
      <CheckboxPrimitive.Root
        id={id}
        className={cn(
          "mt-0.5 flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-sm border border-input bg-panel text-primary-foreground outline-none transition-[transform,background-color,border-color] duration-150 ease-[cubic-bezier(0.23,1,0.32,1)] focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 active:scale-95 data-[state=checked]:border-primary data-[state=checked]:bg-primary",
          className,
        )}
        {...props}
      >
        <CheckboxPrimitive.Indicator>
          <Check className="h-3.5 w-3.5" strokeWidth={2.5} />
        </CheckboxPrimitive.Indicator>
      </CheckboxPrimitive.Root>
      <span className="grid gap-0.5">
        <span className="text-sm font-medium text-foreground">{label}</span>
        {description ? <span className="text-xs text-muted-foreground">{description}</span> : null}
      </span>
    </label>
  )
}
