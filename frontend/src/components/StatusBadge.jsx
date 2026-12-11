const STATUS_CONFIG = {
  delivered: {
    label: "Delivered",
    classes: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
  not_delivered: {
    label: "Not Delivered",
    classes: "bg-rose-100 text-rose-800 border-rose-200",
  },
  paused: {
    label: "Paused",
    classes: "bg-amber-100 text-amber-800 border-amber-200",
  },
  pending: {
    label: "Pending",
    classes: "bg-sky-100 text-sky-800 border-sky-200",
  },
  unmarked: {
    label: "Unmarked",
    classes: "bg-orange-100 text-orange-800 border-orange-200",
  },
  not_subscribed: {
    label: "Not Subscribed",
    classes: "bg-slate-100 text-slate-600 border-slate-200",
  },
};

export default function StatusBadge({ status }) {
  const cfg = STATUS_CONFIG[status];
  if (!cfg) return null;

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${cfg.classes}`}
    >
      {cfg.label}
    </span>
  );
}
