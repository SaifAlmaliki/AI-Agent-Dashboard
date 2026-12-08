import Link from "next/link"

import { buttonVariants } from "@/components/ui/button"

export type FilterLink = { label: string; href: string; active: boolean }

/** A row of links that each set one filter in the URL. The current one is `aria-current` and filled; every link is a plain navigation. */
export function FilterLinks({ label, options }: { label: string; options: FilterLink[] }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-2">
      <span aria-hidden="true" className="text-sm text-muted-foreground">
        {label}
      </span>
      {options.map((option) => (
        <Link
          key={option.href}
          href={option.href}
          aria-current={option.active ? "true" : undefined}
          className={buttonVariants({ variant: option.active ? "secondary" : "outline", size: "sm", className: "min-h-11 sm:min-h-0" })}
        >
          {option.label}
        </Link>
      ))}
    </div>
  )
}
