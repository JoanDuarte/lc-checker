import { Fragment } from "react"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Badge } from "@/components/ui/badge"
import { KIND, type Cited, type Doc, type Finding } from "@/lib/api"
import { cn } from "@/lib/utils"
import { Code } from "./common"

const squash = (s: string) => s.toUpperCase().replace(/[^A-Z0-9]/g, "")
// a field is "flagged" when its value appears in the text of a discrepancy / review finding on this document
const flagged = (c: Cited, findings: Finding[]) =>
  findings.find((f) => f.severity !== "ok" && squash(c.value).length > 2 && squash(f.found).includes(squash(c.value)))

const STATUS: Record<string, [string, "passed" | "review" | "outline"]> = {
  parsed: ["read from the text", "outline"],
  verified: ["verified in the PDF text", "passed"],
  "no text layer": ["scan: not verifiable, check by eye", "review"],
  "quote not found": ["quote not in the PDF: doubtful", "review"],
  "value not in quote": ["value not in its quote: doubtful", "review"],
}

export function DocumentView({ doc, findings, onClose }: { doc: Doc | null; findings: Finding[]; onClose: () => void }) {
  if (!doc) return null
  const cells = Object.entries(doc.provenance)
  // mark each quoted line: red if a finding cites its value, amber if AI-extracted and not verified, plain otherwise
  const marks = new Map<string, { field: string; tone: string }>()
  for (const [field, c] of cells) {
    if (!c.quote) continue
    const tone = flagged(c, findings) ? "discrepancy" : c.status === "parsed" || c.status === "verified" ? "plain" : "review"
    marks.set(c.quote.trim(), { field, tone })
  }
  const lines = doc.text ? doc.text.split("\n") : []
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>{KIND[doc.kind]?.[1] ?? doc.kind}</DialogTitle>
          <DialogDescription>{doc.name} · every value the checks used, and where it came from</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 md:grid-cols-[1fr_300px]">
          {lines.length ? (
            <pre className="overflow-x-auto rounded-md border bg-muted p-3 font-mono text-[12.5px] leading-[20px] whitespace-pre-wrap">
              {lines.map((l, i) => {
                const m = marks.get(l.trim())
                return (
                  <Fragment key={i}>
                    <span title={m?.field} className={cn(m && "rounded-sm px-0.5",
                      m?.tone === "discrepancy" && "bg-discrepancy-surface text-discrepancy outline outline-discrepancy-border",
                      m?.tone === "review" && "bg-review-surface text-review outline outline-review-border",
                      m?.tone === "plain" && "bg-accent")}>{l}</span>{"\n"}
                  </Fragment>
                )
              })}
            </pre>
          ) : (
            <p className="rounded-md border border-dashed p-4 text-[13px] text-muted-foreground">
              No text layer (a scan). The values on the right were read by the model from the image and cannot be checked
              against the document's own text: compare them with the original by eye.
            </p>
          )}
          <dl className="flex flex-col gap-2 text-[13px]">
            {cells.map(([field, c]) => {
              const [label, variant] = STATUS[c.status] ?? [c.status, "outline"]
              const f = flagged(c, findings)
              return (
                <div key={field} className={cn("rounded-sm border p-2", f && "border-discrepancy-border bg-discrepancy-surface")}>
                  <dt className="flex items-center justify-between gap-2"><Code className="text-muted-foreground">{field}</Code>
                    <Badge variant={variant}>{label}</Badge></dt>
                  <dd className="mt-1 font-medium break-words">{c.value}{c.page ? <span className="text-muted-foreground"> · p. {c.page}</span> : null}</dd>
                  {f && <dd className="mt-1 text-discrepancy">{f.reference}</dd>}
                </div>
              )
            })}
          </dl>
        </div>
      </DialogContent>
    </Dialog>
  )
}
