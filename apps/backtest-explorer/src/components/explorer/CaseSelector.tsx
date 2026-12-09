import { CASES } from "@/signalforge/data";
import type { CaseId } from "@/signalforge/types";
import { Segmented } from "./Segmented";

export function CaseSelector({ value, onChange }: { value: CaseId; onChange: (v: CaseId) => void }) {
  return (
    <div className="min-w-0">
      <div className="mb-1 text-xs font-medium text-muted-foreground">Case</div>
      <Segmented
        label="Case"
        value={value}
        onChange={onChange}
        options={CASES.map((c) => ({ value: c.id, label: `${c.id} — ${c.title}` }))}
      />
    </div>
  );
}
