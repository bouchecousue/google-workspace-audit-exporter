import * as TooltipPrimitive from "@radix-ui/react-tooltip"
import type { ReactNode } from "react"

export function Tooltip({ label, children }: { label: string; children: ReactNode }) {
  return (
    <TooltipPrimitive.Root delayDuration={450}>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content
          sideOffset={6}
          className="z-50 rounded-sm bg-foreground px-2 py-1 text-xs text-background transition-[transform,opacity] duration-125 ease-[cubic-bezier(0.23,1,0.32,1)] origin-[var(--radix-tooltip-content-transform-origin)] data-[state=closed]:scale-[0.97] data-[state=closed]:opacity-0"
        >
          {label}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  )
}

