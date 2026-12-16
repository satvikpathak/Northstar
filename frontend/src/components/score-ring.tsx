/** Score ring and semicircle gauge (0-100), plus the score-to-colour helper. */

import { cn, clamp } from "@/lib/utils";

export function scoreColor(score: number): string {
  if (score >= 75) return "text-emerald-500";
  if (score >= 50) return "text-amber-500";
  return "text-red-500";
}

/** Circular score indicator, 0-100. */
export function ScoreRing({
  value,
  size = 96,
  stroke = 8,
  label,
  className,
  suffix = "",
}: {
  value: number | null | undefined;
  size?: number;
  stroke?: number;
  label?: string;
  className?: string;
  suffix?: string;
}) {
  const has = typeof value === "number" && !Number.isNaN(value);
  const v = has ? clamp(value, 0, 100) : 0;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return (
    <div
      className={cn("relative inline-grid shrink-0 place-items-center", className)}
      style={{ width: size, height: size }}
      role="img"
      aria-label={has ? `${label ?? "Score"} ${Math.round(v)} out of 100` : `${label ?? "Score"} not available`}
    >
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-muted" />
        {has && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={c - (v / 100) * c}
            className={cn("stroke-current transition-[stroke-dashoffset] duration-700", scoreColor(v))}
          />
        )}
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="font-semibold tabular-nums tracking-tight" style={{ fontSize: size * 0.26 }}>
            {has ? Math.round(v) : "-"}
            {has && suffix}
          </div>
          {label && size >= 80 && <div className="text-[10px] text-muted-foreground uppercase">{label}</div>}
        </div>
      </div>
    </div>
  );
}

/** Semicircle gauge, 0-100 (used for feasibility). */
export function Gauge({ value, label, size = 160 }: { value: number; label?: string; size?: number }) {
  const v = clamp(value, 0, 100);
  const stroke = 12;
  const r = (size - stroke) / 2;
  const half = Math.PI * r;
  const h = size / 2 + stroke;
  return (
    <div className="inline-flex flex-col items-center" role="img" aria-label={`${label ?? "Gauge"} ${Math.round(v)}`}>
      <svg width={size} height={h} viewBox={`0 0 ${size} ${h}`}>
        <path
          d={`M ${stroke / 2} ${size / 2} A ${r} ${r} 0 0 1 ${size - stroke / 2} ${size / 2}`}
          fill="none"
          strokeWidth={stroke}
          strokeLinecap="round"
          className="stroke-muted"
        />
        <path
          d={`M ${stroke / 2} ${size / 2} A ${r} ${r} 0 0 1 ${size - stroke / 2} ${size / 2}`}
          fill="none"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={half}
          strokeDashoffset={half - (v / 100) * half}
          className={cn("stroke-current transition-[stroke-dashoffset] duration-700", scoreColor(v))}
        />
        <text
          x={size / 2}
          y={size / 2 - 4}
          textAnchor="middle"
          className="fill-foreground text-3xl font-semibold tabular-nums"
        >
          {Math.round(v)}
        </text>
      </svg>
      {label && <span className="-mt-1 text-xs text-muted-foreground">{label}</span>}
    </div>
  );
}
