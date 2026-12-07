import { useRef, useState, type ReactNode } from "react"
import { CircleCheck, CircleX, TriangleAlert, Upload } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { readFile, type FileIn } from "@/lib/api"

export type Tone = "discrepancy" | "review" | "passed"
const ICON = { discrepancy: CircleX, review: TriangleAlert, passed: CircleCheck }

export function Verdict({ tone, title, children }: { tone: Tone; title: string; children?: ReactNode }) {
  const Icon = ICON[tone]
  return (
    <Alert variant={tone}>
      <Icon className="size-5!" aria-hidden />
      <AlertTitle className="text-xl leading-[26px] font-[650] tracking-[-0.01em]">{title}</AlertTitle>
      {children && <AlertDescription className="text-[13px] text-current/85">{children}</AlertDescription>}
    </Alert>
  )
}

export const Code = ({ children, className }: { children: ReactNode; className?: string }) => (
  <span className={cn("font-mono text-[12.5px] leading-[18px] font-medium", className)}>{children}</span>
)

export function FileRow({ tag, name, children, onClick }: { tag: string; name: string; children?: ReactNode; onClick?: () => void }) {
  const Tag = onClick ? "button" : "div"
  return (
    <Tag onClick={onClick} className={cn("flex w-full items-center gap-2 rounded-sm bg-muted px-2.5 py-2 text-left text-[13px]", onClick && "hover:bg-accent cursor-pointer")}>
      <Code className="w-9 shrink-0 text-muted-foreground">{tag}</Code>
      <span className="min-w-0 flex-1 truncate font-medium">{name}</span>
      {children}
    </Tag>
  )
}

export function FileDrop({ label, title, hint, multiple, files, onFiles }: {
  label: string; title: string; hint: string; multiple?: boolean; files: FileIn[]; onFiles: (f: FileIn[]) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const take = async (list: FileList | null) => list && onFiles(await Promise.all([...list].map(readFile)))
  return (
    <div className="flex flex-col gap-2">
      <span className="text-[13px] font-semibold">{label}</span>
      <button type="button" onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files) }}
        className={cn("flex flex-col items-center gap-1 rounded-md border border-dashed border-input bg-muted px-4 py-6 text-center", over && "border-ring bg-accent")}>
        <Upload className="size-5 text-muted-foreground" aria-hidden />
        <span className="text-[15px] font-semibold">{title}</span>
        <span className="text-[13px] text-muted-foreground">{hint}</span>
      </button>
      <input ref={input} type="file" hidden multiple={multiple} accept=".txt,.pdf" onChange={(e) => take(e.target.files)} />
      {files.map((f) => <FileRow key={f.name} tag={f.base64 ? "PDF" : "TXT"} name={f.name} />)}
    </div>
  )
}

export const SeverityBadge = ({ s }: { s: string }) => {
  const map: Record<string, [Tone | "outline", string]> = {
    discrepancy: ["discrepancy", "Discrepancy"], review: ["review", "To review"], ok: ["passed", "Passed"],
    not_checked: ["outline", "Not checked"], amend: ["discrepancy", "Amend"], negotiate: ["review", "Negotiate"], note: ["outline", "Note"],
    accepted: ["passed", "Accepted"], pending: ["review", "Pending"], rejected: ["outline", "Rejected"],
  }
  const [variant, text] = map[s] ?? ["outline", s]
  return <Badge variant={variant}>{text}</Badge>
}

export function Article({ badge, title, refText, children }: { badge: ReactNode; title: string; refText: string; children: ReactNode }) {
  return (
    <article className="flex flex-col gap-1.5 rounded-md border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">{badge}<h3 className="text-[15px] font-semibold">{title}</h3></div>
      <Code className="text-muted-foreground">{refText}</Code>
      {children}
    </article>
  )
}
