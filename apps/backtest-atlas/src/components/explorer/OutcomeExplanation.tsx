export function OutcomeExplanation({ text }: { text: string }) {
  return (
    <section aria-labelledby="why-heading" className="rounded-md border bg-card px-4 py-3">
      <h2 id="why-heading" className="text-sm font-semibold">Why the outcomes differ</h2>
      <p className="mt-1 max-w-[110ch] text-[13.5px] leading-relaxed text-foreground/85">{text}</p>
    </section>
  );
}
