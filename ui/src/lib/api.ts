export type Severity = "discrepancy" | "review" | "not_checked" | "ok"
export type FileIn = { name: string; content?: string; base64?: string }
export type Remedy = { action: string; who: string; days: number; cost: number; fits: boolean | null; note: string }
export type Finding = { rule: string; severity: Severity; document: string; reference: string; found: string; fix: string; remedy?: Remedy }
export type Cited = { value: string; quote: string | null; page: number | null; status: string }
export type Doc = { name: string; kind: string; text: string; provenance: Record<string, Cited> }
export type Scenario = { fees: number; days_late: number; funding: number; total: number; discrepancies?: number; fixed?: number; still_discrepant?: number }
export type Risk = { id: string; severity: "amend" | "negotiate" | "note"; field: string; title: string; found: string; why: string; amendment: string; source?: string }
export type Report = {
  lc: Record<string, string>
  documents: Doc[]
  findings: Finding[]
  counts: Record<Severity, number>
  verdict: "DISCREPANT" | "REVIEW" | "COMPLIANT"
  mode: string
  notes: string[]
  disclaimer: string
  cost: { assumptions: Record<string, number>; last_day: string; planned_presentation?: string; payable: number; as_is: Scenario | null; fix_first: Scenario | null; refusal_risk?: string }
  amendments?: {
    log: { number: number | null; date: string; status: string; changes: string[] }[]
    warnings: string[]
    if_pending_accepted?: { verdict: string; counts: Record<Severity, number>; resolved: Finding[]; introduced: Finding[] }
    new_risks: Risk[]
  }
}
export type Review = { lc: Record<string, string>; risks: Risk[]; counts: Record<string, number>; verdict: string; contract: boolean; disclaimer: string }
export type Sample = { lc: FileIn; docs: FileIn[]; amendments: FileIn[]; draft: FileIn; contract: FileIn }

export async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
  const data = await r.json()
  if (!r.ok) throw new Error(data.error || r.statusText)
  return data
}

export const getSample = (): Promise<Sample> => fetch("/api/sample").then((r) => r.json())

export async function readFile(f: File): Promise<FileIn> {
  if (!f.name.toLowerCase().endsWith(".pdf")) return { name: f.name, content: await f.text() }
  const bytes = new Uint8Array(await f.arrayBuffer())
  let bin = ""
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return { name: f.name, base64: btoa(bin) }
}

export const money = (ccy: string, x: number | string) =>
  `${ccy} ${Number(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

export const KIND: Record<string, [string, string]> = {
  commercial_invoice: ["INV", "Commercial invoice"],
  bill_of_lading: ["B/L", "Bill of lading"],
  certificate_of_quality: ["COQ", "Certificate of quality"],
  certificate_of_weight: ["COW", "Certificate of weight"],
  packing_list: ["PL", "Packing list"],
  insurance: ["INS", "Insurance certificate"],
  cover_letter: ["CL", "Cover letter"],
}

// A clause that does not say which document it is about counts for every one: an "ok" would say it was settled.
export const findingsFor = (r: Report, d: Doc) =>
  r.findings.filter((f) => f.document === "Document not clear" || f.document.split(",").map((s) => s.trim()).includes(KIND[d.kind]?.[1] ?? d.kind))
