export function OutcomeExplanation({
  text,
  sameOutcome,
  blockingState,
}: {
  text: string;
  sameOutcome: boolean;
  blockingState: "ARMED" | "OPEN" | undefined;
}) {
  return (
    <section aria-labelledby="why-heading" className="rounded-md border bg-card px-4 py-3">
      <h2 id="why-heading" className="text-sm font-semibold">
        {blockingState ? "Why the second opportunity was blocked" : sameOutcome ? "Why the saved outcomes agree" : "Why the outcomes differ"}
      </h2>
      {sameOutcome && (
        <p className="mt-1 text-[13.5px] font-medium">
          Price order does not change this outcome.
          {blockingState && " Blocking membership comes from the saved ledger, not chart geometry."}
        </p>
      )}
      {blockingState && (
        <>
          <p className="mt-2 inline-block rounded border bg-muted px-2 py-1 text-xs font-medium">
            Earlier setup {blockingState} → Second opportunity BLOCKED
          </p>
          <p className="mt-1 max-w-[110ch] text-[13.5px] leading-relaxed text-foreground/85">
            In this fictional scenario, the earlier setup is still {blockingState} at the decision time, so the second opportunity is never created. The chart uses separate illustrative candles.
          </p>
        </>
      )}
      <p className="mt-1 max-w-[110ch] text-[13.5px] leading-relaxed text-foreground/85">{text}</p>
    </section>
  );
}
