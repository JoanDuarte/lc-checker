import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { getSample, post, type FileIn, type Review } from "@/lib/api"
import { Article, Code, FileDrop, SeverityBadge, Verdict, type Tone } from "./common"

const VERDICT: Record<string, [Tone, string]> = {
  "DO NOT ACCEPT AS DRAFTED": ["discrepancy", "Do not accept as drafted: ask for these amendments"],
  NEGOTIATE: ["review", "Negotiate: acceptable with changes"],
  ACCEPTABLE: ["passed", "Acceptable as drafted"],
}

export function DraftReview() {
  const [draft, setDraft] = useState<FileIn[]>([])
  const [contract, setContract] = useState<FileIn[]>([])
  const [r, setR] = useState<Review | null>(null)
  const [error, setError] = useState("")

  async function run(d = draft, c = contract) {
    setError("")
    try { setR(await post<Review>("/api/review", { draft: d[0].content, contract: c[0]?.content })) } catch (e) { setError((e as Error).message) }
  }
  async function sample() {
    const s = await getSample()
    setDraft([s.draft]); setContract([s.contract]); run([s.draft], [s.contract])
  }
  return (
    <div className="flex flex-wrap items-start gap-5">
      <Card className="max-w-[380px] min-w-0 flex-[1_1_340px]">
        <CardHeader><CardTitle>Draft credit</CardTitle><CardDescription>Before the beneficiary accepts it: soft clauses, dates, consistency, the sales contract</CardDescription></CardHeader>
        <CardContent className="flex flex-col gap-4">
          <FileDrop label="1. Draft MT700" title="Drop the draft" hint=".txt" files={draft} onFiles={(f) => setDraft(f.slice(0, 1))} />
          <FileDrop label="2. Sales contract (optional)" title="Drop the contract terms" hint="Label: value lines (incoterm, ports, laycan, price)" files={contract} onFiles={(f) => setContract(f.slice(0, 1))} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={!draft.length} onClick={() => run()}>Review draft</Button>
            <Button variant="secondary" onClick={sample}>Load sample draft</Button>
          </div>
          {error && <p className="text-[13px] text-destructive">{error}</p>}
        </CardContent>
      </Card>
      <Card className="min-w-0 flex-[999_1_560px]">
        <CardContent className="flex flex-col gap-4">
          {!r ? <p className="text-muted-foreground">Load a draft MT700 to see what to ask the buyer's bank to amend before the credit is issued.</p> : (
            <>
              <Verdict tone={VERDICT[r.verdict][0]} title={VERDICT[r.verdict][1]}>
                {r.counts.amend} to amend · {r.counts.negotiate} to negotiate · {r.counts.note} notes{r.contract ? " · checked against the sales contract" : ""}
              </Verdict>
              {r.risks.map((k) => (
                <Article key={k.id + k.found} badge={<SeverityBadge s={k.severity} />} title={k.title} refText={`${k.field} · ${k.id}`}>
                  <p className="text-muted-foreground">{k.found}</p>
                  <p>{k.why}</p>
                  {k.amendment && <p className="text-[13px]"><b>Ask for:</b> <Code className="break-words">{k.amendment}</Code></p>}
                </Article>
              ))}
              <p className="border-t pt-3 text-[13px] text-muted-foreground">{r.disclaimer}</p>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
