import { useCallback, useEffect, useState } from "react";
import AlertBanner from "../components/AlertBanner";
import ConfirmDialog from "../components/ConfirmDialog";
import StatusBadge from "../components/StatusBadge";
import { formatLitresFromMl, staffApi } from "../services/api";

export default function StaffDashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [activeNotDeliveredId, setActiveNotDeliveredId] = useState(null);
  const [reasonText, setReasonText] = useState("");
  const [confirmNotDelivered, setConfirmNotDelivered] = useState(null);
  const [busyHouseholdId, setBusyHouseholdId] = useState(null);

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
    setBusyHouseholdId(householdId);
    try {
      await staffApi.markDelivery(householdId, "delivered", null);
      setNotice("Delivery marked as delivered.");
      await loadRoute();
    } catch (err) {
      setError(err.message || "Failed to mark delivered.");
    } finally {
      setBusyHouseholdId(null);
    }
  }

  function requestNotDeliveredConfirmation(item) {
    setError("");
    setNotice("");
    if (!reasonText.trim()) {
      setError("Please enter a reason when marking a delivery as not delivered.");
      return;
    }
    setConfirmNotDelivered({
      householdId: item.household_id,
      householdName: item.household_name,
      reason: reasonText.trim(),
    });
  }

  async function confirmMarkNotDelivered() {
    if (!confirmNotDelivered) return;
    setBusyHouseholdId(confirmNotDelivered.householdId);
    setError("");
    try {
      await staffApi.markDelivery(
        confirmNotDelivered.householdId,
        "not_delivered",
        confirmNotDelivered.reason
      );
      setConfirmNotDelivered(null);
      setActiveNotDeliveredId(null);
      setReasonText("");
      setNotice("Delivery marked as not delivered.");
      await loadRoute();
    } catch (err) {
      setConfirmNotDelivered(null);
      setError(err.message || "Failed to mark not delivered.");
    } finally {
      setBusyHouseholdId(null);
    }
  }

  const completedCount = data ? data.delivered_count + data.not_delivered_count : 0;
  const progressPct =
    data && data.total_count > 0
      ? Math.round((completedCount / data.total_count) * 100)
      : 0;

  return (
    <main className="mx-auto max-w-lg space-y-5 px-4 py-6">
      <ConfirmDialog
        open={Boolean(confirmNotDelivered)}
        title="Confirm Not Delivered"
        message={
          confirmNotDelivered
            ? `Mark ${confirmNotDelivered.householdName} as Not Delivered with reason "${confirmNotDelivered.reason}"?`
            : ""
        }
        confirmLabel="Confirm Not Delivered"
        variant="danger"
        busy={Boolean(busyHouseholdId)}
        onConfirm={confirmMarkNotDelivered}
        onCancel={() => setConfirmNotDelivered(null)}
      />

      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 sm:text-2xl">
            Today&apos;s Delivery Route
          </h1>
          <p className="text-xs text-slate-600 sm:text-sm">
            {data ? `Date: ${data.delivery_date}` : "Loading today's route..."}
          </p>
        </div>
        <button
          type="button"
          onClick={loadRoute}
          className="min-h-[40px] rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
        >
          Refresh
        </button>
      </div>

      <AlertBanner type="error" message={error} onDismiss={() => setError("")} />
      <AlertBanner type="success" message={notice} onDismiss={() => setNotice("")} />

      {data ? (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="rounded-lg bg-slate-50 p-2.5">
                <p className="text-[11px] font-medium uppercase text-slate-500">Total</p>
                <p className="mt-0.5 text-xl font-bold text-slate-900">{data.total_count}</p>
              </div>
              <div className="rounded-lg bg-emerald-50 p-2.5">
                <p className="text-[11px] font-medium uppercase text-emerald-800">Completed</p>
                <p className="mt-0.5 text-xl font-bold text-emerald-800">{completedCount}</p>
              </div>
              <div className="rounded-lg bg-sky-50 p-2.5">
                <p className="text-[11px] font-medium uppercase text-sky-800">Pending</p>
                <p className="mt-0.5 text-xl font-bold text-sky-800">{data.pending_count}</p>
              </div>
            </div>

            <div className="mt-3">
              <div className="flex justify-between text-xs text-slate-500">
                <span>Route Progress</span>
                <span>{progressPct}%</span>
              </div>
              <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className="h-full bg-emerald-600 transition-all"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          </section>

          <section className="space-y-3">
            {loading && data.items.length === 0 ? (
              <p className="text-sm text-slate-500">Loading households...</p>
            ) : data.items.length === 0 ? (
              <p className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-600">
                No active deliveries scheduled for today.
              </p>
            ) : (
              data.items.map((item) => (
                <article
                  key={item.household_id}
                  className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="text-lg font-bold text-slate-900">{item.household_name}</h2>
                      <p className="mt-0.5 text-sm text-slate-700">{item.address}</p>
                      {item.landmark ? (
                        <p className="text-xs text-slate-500">Landmark: {item.landmark}</p>
                      ) : null}
                    </div>
                    <StatusBadge status={item.status} />
                  </div>

                  <p className="mt-2 text-sm font-semibold text-emerald-700">
                    {formatLitresFromMl(item.daily_quantity_ml)} ({item.daily_quantity_ml} ml)
                  </p>

                  {item.not_delivered_reason ? (
                    <p className="mt-1.5 rounded bg-rose-50 px-2.5 py-1.5 text-xs text-rose-700">
                      Reason: {item.not_delivered_reason}
                    </p>
                  ) : null}

                  {item.status === "pending" ? (
                    <div className="mt-4 grid grid-cols-2 gap-2.5">
                      <button
                        type="button"
                        disabled={busyHouseholdId === item.household_id}
                        onClick={() => handleMarkDelivered(item.household_id)}
                        className="min-h-[48px] rounded-xl bg-emerald-700 px-3 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                      >
                        {busyHouseholdId === item.household_id ? "Saving..." : "Delivered"}
                      </button>
                      <button
                        type="button"
                        disabled={busyHouseholdId === item.household_id}
                        onClick={() => {
                          setActiveNotDeliveredId(item.household_id);
                          setReasonText("");
                        }}
                        className="min-h-[48px] rounded-xl border border-rose-300 bg-rose-50 px-3 py-3 text-sm font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
                      >
                        Not Delivered
                      </button>
                    </div>
                  ) : null}

                  {activeNotDeliveredId === item.household_id ? (
                    <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
                      <label
                        htmlFor={`reason-${item.household_id}`}
                        className="block text-xs font-medium text-slate-700"
                      >
                        Reason for not delivering
                      </label>
                      <input
                        id={`reason-${item.household_id}`}
                        type="text"
                        aria-label={`Reason for ${item.household_name}`}
                        value={reasonText}
                        onChange={(e) => setReasonText(e.target.value)}
                        placeholder="e.g. Gate locked, customer away"
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => requestNotDeliveredConfirmation(item)}
                          className="min-h-[44px] flex-1 rounded-lg bg-rose-700 px-3 py-2 text-xs font-semibold text-white hover:bg-rose-800"
                        >
                          Confirm Not Delivered
                        </button>
                        <button
                          type="button"
                          onClick={() => setActiveNotDeliveredId(null)}
                          className="min-h-[44px] rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-600"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : null}
                </article>
              ))
            )}
          </section>

          {/* Paused Households Excluded From Today's Route */}
          <section className="rounded-xl border border-amber-200 bg-amber-50/70 p-4">
            <h2 className="text-sm font-semibold text-amber-950">
              Paused Households Excluded Today ({data.paused_households?.length || 0})
            </h2>
            {!data.paused_households || data.paused_households.length === 0 ? (
              <p className="mt-1 text-xs text-amber-900">
                No households are paused today.
              </p>
            ) : (
              <ul className="mt-2.5 space-y-2">
                {data.paused_households.map((paused) => (
                  <li
                    key={paused.household_id}
                    className="rounded-lg border border-amber-200 bg-white p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">
                        {paused.household_name}
                      </span>
                      <StatusBadge status="paused" />
                    </div>
                    <p className="mt-1 text-slate-600">{paused.address}</p>
                    <p className="mt-1 text-slate-500">
                      {formatLitresFromMl(paused.daily_quantity_ml)} · Paused{" "}
                      {paused.pause_start_date} → {paused.pause_end_date || "Until resumed"}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}
    </main>
  );
}
