import { PROFILE_LABEL } from "@/signalforge/data";
import type { ExecutionProfile } from "@/signalforge/types";
import { Segmented } from "./Segmented";

export function ExecutionProfileSelector({
  value,
  onChange,
}: {
  value: ExecutionProfile;
  onChange: (v: ExecutionProfile) => void;
}) {
  return (
    <div>
      <div className="mb-1 text-xs font-medium text-muted-foreground">Execution assumptions</div>
      <Segmented
        label="Execution assumptions"
        value={value}
        onChange={onChange}
        options={(["REFERENCE", "ADVERSE"] as const).map((p) => ({ value: p, label: PROFILE_LABEL[p] }))}
      />
    </div>
  );
}
