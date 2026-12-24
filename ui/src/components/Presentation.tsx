import { useState } from "react"
import { Download, TriangleAlert } from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { findingsFor, getSample, KIND, money, post, type Doc, type FileIn, type Finding, type Report, type Severity } from "@/lib/api"
import { Article, Code, FileDrop, FileRow, SeverityBadge, Verdict, type Tone } from "./common"
import { DocumentView } from "./DocumentView"

const AI_COMPARED_GOODS = "was made by AI"
const VERDICT: Record<string, [Tone, string]> = {
  DISCREPANT: ["discrepancy", "This presentation has discrepancies a bank could refuse"],
  REVIEW: ["review", "To review: wording the rules could not settle"],
  COMPLIANT: ["passed", "No discrepancies found"],
}
const place = (p: string) => p.replace(/^PORT OF /i, "").split(",")[0].toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase())
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : w.endsWith("y") ? "" : "s"}`.replace(/y$/, n === 1 ? "y" : "ies")

export function Presentation() {
  const [lc, setLc] = useState<FileIn[]>([])
  const [docs, setDocs] = useState<FileIn[]>([])
  const [amend, setAmend] = useState<FileIn[]>([])
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  async function run(l = lc, d = docs, a = amend) {
    setBusy(true); setError("")
    try {
      setReport(await post<Report>("/api/check", { lc: l[0].content, docs: d, amendments: a.map((x) => x.content) }))
    } catch (e) { setError(String((e as Error).message)) } finally { setBusy(false) }
  }
  async function loadSample(withAmendments: boolean) {
    const s = await getSample()
    setLc([s.lc]); setDocs(s.docs); setAmend(withAmendments ? s.amendments : [])
    run([s.lc], s.docs, withAmendments ? s.amendments : [])
  }
  const clear = () => { setLc([]); setDocs([]); setAmend([]); setReport(null) }

  if (report) return <ReportView r={report} onClear={clear} onRerun={() => run()} busy={busy} />
  return (
    <div className="flex flex-wrap items-start gap-8">
      <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-4 pt-2">
        <h1 className="text-[40px] leading-[44px] font-[650] tracking-[-0.025em] text-balance">Check shipping documents against the letter of credit before the bank does.</h1>
        <p className="max-w-[520px] text-base leading-[25px] text-muted-foreground">
          Load the MT700, any MT707 amendments and the presentation. LC Checker runs {__RULE_COUNT__} UCP 600 and ISBP 821 checks and tells you
          what a bank could refuse, with the field, the article, the fix, and what presenting as-is would cost.
        </p>
        <div className="max-w-[520px] overflow-hidden rounded-md border bg-card">
          <Table>
            <TableHeader><TableRow><TableHead>What it catches</TableHead><TableHead>Rule</TableHead></TableRow></TableHeader>
            <TableBody>
              {[["Documents presented after the window", "48 · Art. 14(c)"], ["Ports that don't match the credit", "44F · Art. 20"],
                ["Invoice wording off from 45A", "45A · Art. 18(c)"], ["Insurance under 110% of CIF", "Art. 28(f)(ii)"],
                ["Amendments not yet accepted", "MT707 · Art. 10"]].map(([a, b]) => (
                <TableRow key={a}><TableCell className="whitespace-normal">{a}</TableCell><TableCell><Code>{b}</Code></TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </div>
      <Card className="max-w-[520px] min-w-0 flex-[1_1_420px]">
        <CardHeader><CardTitle>New check</CardTitle><CardDescription>Text files are checked by rules; PDFs need AI extraction (a gateway key on the server; off on the public demo)</CardDescription></CardHeader>
        <CardContent className="flex flex-col gap-4">
          <FileDrop label="1. Letter of credit" title="Drop the MT700" hint=".txt from SWIFT, or choose a file" files={lc} onFiles={(f) => setLc(f.slice(0, 1))} />
          <FileDrop label="2. Amendments (optional)" title="Drop MT707s" hint="With a BENEFICIARY RESPONSE line: accepted, rejected or pending" multiple files={amend} onFiles={setAmend} />
          <FileDrop label="3. Documents" title="Drop the presentation" hint="Invoice, B/L, certificates, packing list, insurance, cover letter (.txt, .pdf)" multiple files={docs} onFiles={setDocs} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={!lc.length || !docs.length || busy} onClick={() => run()}>Check documents</Button>
            <Button variant="secondary" onClick={() => loadSample(false)}>Load sample case</Button>
            <Button variant="secondary" onClick={() => loadSample(true)}>Sample with amendments</Button>
          </div>
          {error && <p className="text-[13px] text-destructive">{error}</p>}
          <p className="text-[13px] text-muted-foreground">Sample: lead/silver ore, Durban → Shanghai, USD 300,000 CIF, 4 planted discrepancies; the amendments move the port and leave one pending.</p>
        </CardContent>
      </Card>
    </div>
  )
}

function ReportView({ r, onClear, onRerun, busy }: { r: Report; onClear: () => void; onRerun: () => void; busy: boolean }) {
  const [filter, setFilter] = useState<Severity>(r.counts.discrepancy ? "discrepancy" : r.counts.review ? "review" : "ok")
  const [open, setOpen] = useState<Doc | null>(null)
  const [tone, verdictTitle] = VERDICT[r.verdict]
  const title = r.verdict === "REVIEW" && r.findings.some((f) => f.rule === "ai_read")
    ? "To review: an AI read the documents, a person must confirm" : verdictTitle
  const besideVerdict = r.notes.filter((n) => r.verdict === "COMPLIANT" && n.includes(AI_COMPARED_GOODS))
  const c = r.counts
  const exportJson = () => {
    const a = document.createElement("a")
    a.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }))
    a.download = `${r.lc.lc_number}-report.json`; a.click()
  }
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <div className="min-w-0 flex-[1_1_420px]">
          <h1 className="text-[28px] leading-8 font-[650] tracking-[-0.02em]">{place(r.lc.port_of_loading)} → {place(r.lc.port_of_discharge)}</h1>
          <p className="mt-1.5 text-[13px] text-muted-foreground">
            <Code>{r.lc.lc_number}</Code> · {money(r.lc.currency, r.lc.amount)} · expires {r.lc.expiry_date} · latest shipment {r.lc.latest_shipment} · {r.lc.beneficiary} → {r.lc.applicant}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onClear}>Clear</Button>
          <Button variant="secondary" onClick={exportJson}><Download aria-hidden />Export report</Button>
          <Button onClick={onRerun} disabled={busy}>Check again</Button>
        </div>
      </div>
      <div className="flex flex-wrap items-start gap-5">
        <aside className="flex max-w-[380px] min-w-0 flex-[1_1_340px] flex-col gap-5">
          <Card>
            <CardHeader><CardTitle>Letter of credit</CardTitle><CardDescription>{r.amendments ? "MT700 with the accepted MT707s applied" : "MT700 received from the issuing bank"}</CardDescription></CardHeader>
            <CardContent className="flex flex-col gap-3">
              <div className="overflow-hidden rounded-md border"><Table><TableBody>
                {[["32B", "Amount", money(r.lc.currency, r.lc.amount)], ["44E", "Loading", r.lc.port_of_loading], ["44F", "Discharge", r.lc.port_of_discharge],
                  ["44C", "Latest shipment", r.lc.latest_shipment], ["31D", "Expiry", r.lc.expiry_date]].map(([t, l, v]) => (
                  <TableRow key={t}><TableCell><Code>{t}</Code></TableCell><TableCell className="text-muted-foreground">{l}</TableCell><TableCell className="whitespace-normal">{v}</TableCell></TableRow>
                ))}
              </TableBody></Table></div>
              {r.amendments && <Amendments a={r.amendments} />}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Documents</CardTitle><CardDescription>{plural(r.documents.length, "file")} · open one to see where each value came from</CardDescription></CardHeader>
            <CardContent className="flex flex-col gap-2">
              {r.documents.map((d) => {
                const bad = findingsFor(r, d).filter((f) => f.severity === "discrepancy").length
                const rev = findingsFor(r, d).filter((f) => f.severity === "review").length
                const unchecked = findingsFor(r, d).some((f) => f.severity === "not_checked")
                return (
                  <FileRow key={d.name} tag={KIND[d.kind]?.[0] ?? "DOC"} name={d.name} onClick={() => setOpen(d)}>
                    {bad ? <Badge variant="discrepancy">{bad}</Badge> : rev ? <Badge variant="review">{rev}</Badge>
                      : unchecked ? <Badge variant="outline">Not checked</Badge> : <span className="text-muted-foreground">ok</span>}
                  </FileRow>
                )
              })}
            </CardContent>
          </Card>
        </aside>
        <Card className="min-w-0 flex-[999_1_560px] max-md:order-first">
          <CardContent className="flex flex-col gap-4">
            <Verdict tone={tone} title={title}>
              {plural(c.discrepancy, "discrepancy")} · {c.review} to review · {c.not_checked > 0 && `${c.not_checked} not checked · `}{plural(c.ok, "check")} passed
            </Verdict>
            {besideVerdict.map((n) => (
              <Alert key={n} variant="review"><TriangleAlert aria-hidden /><AlertDescription className="text-[13px] text-current">{n}</AlertDescription></Alert>
            ))}
            {r.cost.as_is && <Cost r={r} />}
            <div className="flex flex-wrap items-center gap-2 border-b pb-3">
              {([["discrepancy", "Discrepancies"], ["review", "To review"], ["not_checked", "Not checked"], ["ok", "Passed"]] as const)
                .filter(([k]) => k !== "not_checked" || c.not_checked > 0).map(([k, l]) => (
                <Button key={k} size="sm" variant={filter === k ? "secondary" : "ghost"} aria-pressed={filter === k} onClick={() => setFilter(k)}>{l} {c[k]}</Button>
              ))}
              <span className="flex-1" />
              <Badge variant="outline">{r.mode}</Badge>
            </div>
            {r.findings.filter((f) => f.severity === filter).map((f, i) => <FindingCard key={i} f={f} ccy={r.lc.currency} />)}
            {!r.findings.some((f) => f.severity === filter) && <p className="text-[13px] text-muted-foreground">Nothing here.</p>}
            {r.notes.filter((n) => !besideVerdict.includes(n)).map((n) => <p key={n} className="text-[13px] text-muted-foreground">{n}</p>)}
            <p className="border-t pt-3 text-[13px] text-muted-foreground">{r.disclaimer}</p>
          </CardContent>
        </Card>
      </div>
      <DocumentView doc={open} findings={open ? findingsFor(r, open) : []} onClose={() => setOpen(null)} />
    </div>
  )
}

function FindingCard({ f, ccy }: { f: Finding; ccy: string }) {
  return (
    <Article badge={<SeverityBadge s={f.severity} />} title={f.document} refText={f.reference}>
      <p>{f.found}</p>
      {f.severity !== "ok" && f.fix && <p className="text-muted-foreground"><b className="text-foreground">Fix:</b> {f.fix}</p>}
      {f.remedy && <p className="text-[13px] text-muted-foreground"><b className="text-foreground">Action:</b> {f.remedy.note}{f.remedy.cost > 0 && ` About ${money(ccy, f.remedy.cost)}.`}</p>}
    </Article>
  )
}

function Cost({ r }: { r: Report }) {
  const k = r.cost, ccy = r.lc.currency, a = k.as_is!, f = k.fix_first!
  const rows: [string, string, string][] = [
    ["Bank fees and courier", money(ccy, a.fees), money(ccy, f.fees)],
    ["Days of payment delay", String(a.days_late), String(f.days_late)],
    [`Cost of funds at ${(k.assumptions.cost_of_funds * 100).toFixed(1)}%`, money(ccy, a.funding), money(ccy, f.funding)],
  ]
  return (
    <div className="rounded-md border text-[13px]">
      <Table className="max-md:text-[12px]">
        <TableHeader><TableRow><TableHead className="whitespace-normal">Last day for presentation {k.last_day}</TableHead><TableHead className="text-right">Present as-is</TableHead><TableHead className="text-right">Fix first</TableHead></TableRow></TableHeader>
        <TableBody>
          {rows.map(([l, x, y]) => <TableRow key={l}><TableCell className="whitespace-normal text-muted-foreground">{l}</TableCell><TableCell className="text-right font-mono">{x}</TableCell><TableCell className="text-right font-mono">{y}</TableCell></TableRow>)}
          <TableRow className="font-semibold"><TableCell>Total</TableCell><TableCell className="text-right font-mono">{money(ccy, a.total)}</TableCell><TableCell className="text-right font-mono">{money(ccy, f.total)}</TableCell></TableRow>
        </TableBody>
      </Table>
      <p className="border-t px-3 py-2 text-[13px] text-muted-foreground">
        Fix first: {f.fixed} re-issued, {f.still_discrepant} may still need a waiver. Assumed fee {money(ccy, k.assumptions.discrepancy_fee)} per discrepant presentation,
        {" "}{k.assumptions.waiver_days} days for a waiver. {k.refusal_risk}
      </p>
    </div>
  )
}

function Amendments({ a }: { a: NonNullable<Report["amendments"]> }) {
  const p = a.if_pending_accepted
  return (
    <div className="flex flex-col gap-2 text-[13px]">
      <span className="font-semibold">Amendments (MT707)</span>
      {a.log.map((x) => (
        <div key={x.number ?? x.date} className="rounded-sm border p-2">
          <div className="flex items-center gap-2"><Code>#{x.number}</Code><span className="text-muted-foreground">{x.date}</span><span className="flex-1" /><SeverityBadge s={x.status} /></div>
          {x.changes.map((ch) => <Code key={ch} className="mt-1 block break-words text-muted-foreground">{ch}</Code>)}
        </div>
      ))}
      {a.warnings.map((w) => <p key={w} className="text-review">{w}</p>)}
      {p && (
        <p className="rounded-sm border border-review-border bg-review-surface p-2 text-review">
          If you accept the pending amendment (presenting under it counts as acceptance, Art. 10(c)): {p.verdict === "COMPLIANT" ? "no discrepancies found" : p.verdict.toLowerCase()},{" "}
          {p.resolved.length} discrepancy resolved{p.resolved.map((f) => ` (${f.document})`).join("")}, {p.introduced.length} introduced
          {p.introduced.map((f) => ` (${f.document})`).join("")}.
        </p>
      )}
      {a.new_risks.map((k) => <p key={k.id + k.found} className="text-discrepancy"><b>{k.title}</b> ({k.source}, {k.field}): {k.why}</p>)}
    </div>
  )
}
