import type { Tone } from "@/signalforge/types";

export const toneText: Record<Tone, string> = {
  positive: "text-positive",
  negative: "text-negative",
  pending: "text-pending",
  neutral: "text-neutral-state",
};
export const toneSoft: Record<Tone, string> = {
  positive: "bg-positive-soft",
  negative: "bg-negative-soft",
  pending: "bg-pending-soft",
  neutral: "bg-neutral-soft",
};
export const toneBar: Record<Tone, string> = {
  positive: "bg-positive",
  negative: "bg-negative",
  pending: "bg-pending",
  neutral: "bg-neutral-state",
};
