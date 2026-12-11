const ACCENT_STYLES = {
  default: "border-slate-200 bg-white",
  emerald: "border-emerald-200 bg-emerald-50",
  amber: "border-amber-200 bg-amber-50",
};

export default function SummaryStatCard({ label, value, subtext, accent = "default" }) {
  return (
    <div className={`rounded-xl border p-4 shadow-sm ${ACCENT_STYLES[accent] || ACCENT_STYLES.default}`}>
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold text-slate-900">{value}</p>
      {subtext ? <p className="mt-1 text-xs text-slate-600">{subtext}</p> : null}
    </div>
  );
}
