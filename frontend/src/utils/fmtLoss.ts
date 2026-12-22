/** Format a numeric loss value as a compact dollar string (e.g. "$12.5B"). */
export function fmtLoss(v: number | undefined): string {
    if (v === undefined) return '—';
    // Each cut-off is where the smaller unit would round up to 1000 ("$1000k").
    if (v >= 999_950_000)   return `$${(v / 1_000_000_000).toFixed(1)}B`;
    if (v >= 999_500)       return `$${(v / 1_000_000).toFixed(1)}M`;
    if (v >= 1_000)         return `$${Math.round(v / 1_000)}k`;
    return `$${v}`;
}
