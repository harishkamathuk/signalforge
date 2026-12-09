export function OutcomeExplanation({
  text,
  sameOutcome,
  blocked,
}: {
  text: string;
  sameOutcome: boolean;
  blocked: boolean;
}) {
  return (
    <section aria-labelledby="why-heading" className="rounded-md border bg-card px-4 py-3">
      <h2 id="why-heading" className="text-sm font-semibold">
        {blocked ? "Why the second opportunity was blocked" : sameOutcome ? "Why both paths expire unfilled" : "Why the outcomes differ"}
      </h2>
      {sameOutcome && (
        <p className="mt-1 text-[13.5px] font-medium">
          Price order does not change this outcome.
          {blocked && " Switch to Reference to see why this opportunity was created rather than blocked."}
        </p>
      )}
      {blocked ? (
        <>
          <p className="mt-2 inline-block rounded border bg-muted px-2 py-1 text-xs font-medium">
            Earlier setup OPEN → Second opportunity BLOCKED
          </p>
          <p className="mt-1 max-w-[110ch] text-[13.5px] leading-relaxed text-foreground/85">
            In this fictional scenario, the earlier setup is still open at the decision time, so the second opportunity is never created. The chart shows the decision in context.
          </p>
        </>
      ) : (
        <p className="mt-1 max-w-[110ch] text-[13.5px] leading-relaxed text-foreground/85">{text}</p>
      )}
    </section>
  );
}
