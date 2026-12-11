import { useCallback, useEffect, useState } from "react";
import StatusBadge from "../components/StatusBadge";
import { formatLitresFromMl, staffApi } from "../services/api";

export default function StaffDashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [activeNotDeliveredId, setActiveNotDeliveredId] = useState(null);
  const [reasonText, setReasonText] = useState("");

  const loadRoute = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await staffApi.deliveries();
      setData(res);
    } catch (err) {
      setError(err.message || "Failed to load today's delivery route.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRoute();
  }, [loadRoute]);

  async function handleMarkDelivered(householdId) {
    setError("");
    setNotice("");
    try {
      await staffApi.markDelivery(householdId, "delivered", null);
      setNotice("Delivery marked as delivered.");
      await loadRoute();
    } catch (err) {
      setError(err.message || "Failed to mark delivered.");
    }
  }

  async function handleMarkNotDelivered(householdId) {
    setError("");
    setNotice("");
    if (!reasonText.trim()) {
      setError("Please enter a reason when marking a delivery as not delivered.");
      return;
    }
    try {
      await staffApi.markDelivery(householdId, "not_delivered", reasonText.trim());
      setActiveNotDeliveredId(null);
      setReasonText("");
      setNotice("Delivery marked as not delivered.");
      await loadRoute();
    } catch (err) {
      setError(err.message || "Failed to mark not delivered.");
    }
  }

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-4 py-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Today&apos;s Delivery Route</h1>
          <p className="text-sm text-slate-600">
            {data ? `Route date: ${data.delivery_date} (Paused households excluded)` : "Loading route..."}
          </p>
        </div>
        <button
          type="button"
          onClick={loadRoute}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          Refresh Route
        </button>
      </div>

      {error ? (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      {data ? (
        <>
          <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Scheduled Today</p>
              <p className="mt-1 text-xl font-bold">{data.total_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Pending</p>
              <p className="mt-1 text-xl font-bold text-sky-700">{data.pending_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Delivered</p>
              <p className="mt-1 text-xl font-bold text-emerald-700">{data.delivered_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Not Delivered</p>
              <p className="mt-1 text-xl font-bold text-rose-700">{data.not_delivered_count}</p>
            </div>
          </section>

          <section className="space-y-3">
            {loading && data.items.length === 0 ? (
              <p className="text-sm text-slate-500">Loading households...</p>
            ) : data.items.length === 0 ? (
              <p className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
                No active non-paused households scheduled for delivery today.
              </p>
            ) : (
              data.items.map((item) => (
                <div
                  key={item.household_id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-base font-semibold text-slate-900">
                          {item.household_name}
                        </h2>
                        <StatusBadge status={item.status} />
                      </div>
                      <p className="mt-1 text-sm text-slate-700">{item.address}</p>
                      {item.landmark ? (
                        <p className="text-xs text-slate-500">Landmark: {item.landmark}</p>
                      ) : null}
                      <p className="mt-1 text-xs font-semibold text-emerald-700">
                        Quantity: {formatLitresFromMl(item.daily_quantity_ml)} ({item.daily_quantity_ml} ml)
                      </p>
                      {item.not_delivered_reason ? (
                        <p className="mt-1 text-xs text-rose-700">
                          Reason: {item.not_delivered_reason}
                        </p>
                      ) : null}
                    </div>

                    {item.status === "pending" ? (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => handleMarkDelivered(item.household_id)}
                          className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
                        >
                          Mark Delivered
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setActiveNotDeliveredId(item.household_id);
                            setReasonText("");
                          }}
                          className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                        >
                          Mark Not Delivered
                        </button>
                      </div>
                    ) : null}
                  </div>

                  {activeNotDeliveredId === item.household_id ? (
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                      <input
                        type="text"
                        aria-label={`Reason for ${item.household_name}`}
                        value={reasonText}
                        onChange={(e) => setReasonText(e.target.value)}
                        placeholder="Enter reason (e.g. Gate locked)"
                        className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleMarkNotDelivered(item.household_id)}
                        className="rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800"
                      >
                        Confirm Not Delivered
                      </button>
                      <button
                        type="button"
                        onClick={() => setActiveNotDeliveredId(null)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-600"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : null}
                </div>
              ))
            )}
          </section>
        </>
      ) : null}
    </main>
  );
}
