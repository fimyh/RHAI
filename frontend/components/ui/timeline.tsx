import * as React from "react"
import { cn } from "cn"

type TimelineProps = React.ComponentProps<"div"> & {
  className?: string
}

function Timeline({ children, className }: TimelineProps) {
  return (
    <div
      data-slot="timeline"
      className={cn(
        "relative mx-auto max-w-2xl",
        "before:absolute before:left-1/2 before:top-0 before:bottom-0 before:w-px before:bg-border before:-translate-x-1/2 before:content-['']",
        className
      )}
    >
      {children}
    </div>
  )
}

type TimelineItemProps = React.ComponentProps<"div"> & {
  step?: number | string
  className?: string
}

function TimelineItem({ children, className, step }: TimelineItemProps) {
  const stepNum = Number(step ?? 0)
  const isRight = stepNum % 2 === 1
  return (
    <div
      data-slot="timeline-item"
      className={cn("relative mb-12 flex items-start gap-4", className)}
    >
      {/* Node on center line */}
      <span
        data-slot="timeline-node"
        className={cn(
          "absolute left-1/2 -translate-x-1/2 z-10",
          "flex size-6 items-center justify-center rounded-full border border-border bg-background"
        )}
      >
        <span className="size-1.5 bg-border rounded-full" />
      </span>

      {/* Content */}
      <div
        data-slot="timeline-content"
        className={cn(
          "w-1/2 flex flex-col gap-1",
          isRight ? "ml-auto text-right" : "mr-auto text-left"
        )}
      >
        {children}
      </div>
    </div>
  )
}

function TimelineHeader({ children, className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="timeline-header" className={cn("flex flex-col gap-1", className)} {...props}>
      {children}
    </div>
  )
}

function TimelineDate({ children, className, ...props }: React.ComponentProps<"span">) {
  return (
    <span
      data-slot="timeline-date"
      className={cn("text-muted-foreground text-xs tabular-nums", className)}
      {...props}
    >
      {children}
    </span>
  )
}

function TimelineTitle({ children, className, ...props }: React.ComponentProps<"h3">) {
  return (
    <h3 data-slot="timeline-title" className={cn("text-sm font-semibold", className)} {...props}>
      {children}
    </h3>
  )
}

function TimelineContent({
  children,
  className,
  ...props
}: React.ComponentProps<"div"> & { className?: string }) {
  return (
    <div
      data-slot="timeline-content"
      className={cn("text-sm text-muted-foreground leading-relaxed", className)}
      {...props}
    >
      {children}
    </div>
  )
}

export {
  Timeline,
  TimelineHeader,
  TimelineDate,
  TimelineTitle,
  TimelineContent,
  TimelineItem,
}
