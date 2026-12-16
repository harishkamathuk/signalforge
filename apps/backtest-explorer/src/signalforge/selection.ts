import type { CaseId, ExecutionProfile, PricePath } from "./types";

export interface Selection {
  caseId: CaseId;
  profile: ExecutionProfile;
  path: PricePath;
}

export function parseSelection(s: { case?: string | undefined; profile?: string | undefined; path?: string | undefined }): Selection {
  const caseId: CaseId = s.case === "S01" || s.case === "F1" ? s.case : "S02";
  const profile: ExecutionProfile = s.profile === "ADVERSE" ? "ADVERSE" : "REFERENCE";
  const path: PricePath = s.path === "OLHC" ? "OLHC" : "OHLC";
  return { caseId, profile, path };
}
