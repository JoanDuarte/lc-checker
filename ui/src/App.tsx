import { useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { DraftReview } from "@/components/DraftReview"
import { Presentation } from "@/components/Presentation"

export default function App() {
  const [tab, setTab] = useState("presentation")
  return (
    <Tabs value={tab} onValueChange={setTab} className="min-h-screen gap-0">
      <header className="border-b bg-background">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-3 px-4 py-3.5 md:px-6">
          <span className="text-[17px] font-bold tracking-[-0.02em]">LC Checker</span>
          <Badge variant="outline">UCP 600 · ISBP 821</Badge>
          <span className="flex-1" />
          <TabsList>
            <TabsTrigger value="presentation">Presentation check</TabsTrigger>
            <TabsTrigger value="draft">Draft review</TabsTrigger>
          </TabsList>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1240px] px-4 py-7 md:px-6">
        <TabsContent value="presentation"><Presentation /></TabsContent>
        <TabsContent value="draft"><DraftReview /></TabsContent>
      </main>
    </Tabs>
  )
}
