/** A row of headline figures. The 1px gap over the border colour draws the dividers. */
export function Figures({
  items,
}: {
  items: { label: string; value: string; note?: string; testId?: string }[];
}) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border lg:grid-cols-4">
      {items.map(({ label, value, note, testId }) => (
        <div key={label} className="bg-card px-4 py-3.5">
          <dt className="text-[13px] text-muted-foreground">{label}</dt>
          <dd className="mt-1 text-2xl font-semibold" data-testid={testId}>
            {value}
          </dd>
          {note && <dd className="mt-1 text-xs text-muted-foreground">{note}</dd>}
        </div>
      ))}
    </dl>
  );
}
