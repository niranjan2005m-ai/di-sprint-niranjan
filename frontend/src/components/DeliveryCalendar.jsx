const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const CELL_STYLES = {
  delivered: "border-emerald-200 bg-emerald-50 text-emerald-900 hover:bg-emerald-100",
  not_delivered: "border-rose-200 bg-rose-50 text-rose-900 hover:bg-rose-100",
  paused: "border-amber-200 bg-amber-50 text-amber-900 hover:bg-amber-100",
  unmarked: "border-orange-200 bg-orange-50 text-orange-900 hover:bg-orange-100",
  pending: "border-sky-200 bg-sky-50 text-sky-900 hover:bg-sky-100",
  not_subscribed: "border-slate-200 bg-slate-50 text-slate-400 hover:bg-slate-100",
  scheduled: "border-slate-200 bg-white text-slate-700 hover:bg-slate-50",
  empty: "border-slate-100 bg-slate-50 text-slate-400",
};

const DOT_STYLES = {
  delivered: "bg-emerald-500",
  not_delivered: "bg-rose-500",
  paused: "bg-amber-500",
  unmarked: "bg-orange-500",
  pending: "bg-sky-500",
  not_subscribed: "bg-slate-300",
};

export default function DeliveryCalendar({
  calendarDays = [],
  selectedDate,
  onSelectDate,
}) {
  if (calendarDays.length === 0) {
    return (
      <p className="text-sm text-slate-500">No calendar data available for this month.</p>
    );
  }

  const firstDate = new Date(`${calendarDays[0].delivery_date}T00:00:00`);
  const leadingEmptyCount = firstDate.getDay();

  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-3 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Delivered
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Paused
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-rose-500" /> Not Delivered
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-orange-500" /> Unmarked
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-sky-500" /> Pending
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-slate-300" /> Not Subscribed
        </span>
      </div>

      <div className="grid grid-cols-7 gap-1.5 text-center text-xs font-semibold text-slate-500">
        {WEEKDAYS.map((day) => (
          <div key={day} className="py-1">
            {day}
          </div>
        ))}
      </div>

      <div className="grid grid-cols-7 gap-1.5">
        {Array.from({ length: leadingEmptyCount }).map((_, idx) => (
          <div key={`blank-${idx}`} className="h-14 rounded-lg bg-slate-50/50" />
        ))}

        {calendarDays.map((dayItem) => {
          const dayNum = Number(dayItem.delivery_date.slice(8, 10));
          const isSelected = selectedDate === dayItem.delivery_date;
          const styleKey =
            dayItem.status || (dayItem.is_scheduled ? "scheduled" : "empty");
          const cellClass = CELL_STYLES[styleKey] || CELL_STYLES.empty;
          const dotClass = dayItem.status ? DOT_STYLES[dayItem.status] : null;

          return (
            <button
              key={dayItem.delivery_date}
              type="button"
              onClick={() => onSelectDate(dayItem)}
              aria-label={`Select ${dayItem.delivery_date}`}
              className={`flex h-14 flex-col items-center justify-between rounded-lg border p-1.5 text-xs transition ${cellClass} ${
                isSelected ? "ring-2 ring-slate-900 ring-offset-1" : ""
              }`}
            >
              <span className="font-semibold">{dayNum}</span>
              {dotClass ? (
                <span className={`h-2 w-2 rounded-full ${dotClass}`} />
              ) : dayItem.is_scheduled ? (
                <span className="text-[10px] text-slate-400">Sched</span>
              ) : (
                <span className="h-2 w-2" />
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
