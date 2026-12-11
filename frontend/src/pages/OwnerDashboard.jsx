import { useCallback, useEffect, useState } from "react";
import AlertBanner from "../components/AlertBanner";
import ConfirmDialog from "../components/ConfirmDialog";
import StatusBadge from "../components/StatusBadge";
import SummaryStatCard from "../components/SummaryStatCard";
import {
  formatLitresFromMl,
  formatRupeesFromPaise,
  ownerApi,
} from "../services/api";

const MESSAGE_STATUS_STYLES = {
  open: "bg-amber-100 text-amber-800 border-amber-200",
  under_review: "bg-sky-100 text-sky-800 border-sky-200",
  resolved: "bg-emerald-100 text-emerald-800 border-emerald-200",
};

export default function OwnerDashboard() {
  const [tab, setTab] = useState("bills");
  const [dashboard, setDashboard] = useState(null);
  const [households, setHouseholds] = useState([]);
  const [selectedMonth, setSelectedMonth] = useState("");
  const [proofDate, setProofDate] = useState("");
  const [proofItems, setProofItems] = useState([]);
  const [unmarkedItems, setUnmarkedItems] = useState([]);
  const [corrections, setCorrections] = useState([]);
  const [messages, setMessages] = useState([]);

  // Individual household view state
  const [selectedHouseholdId, setSelectedHouseholdId] = useState("");
  const [householdDetail, setHouseholdDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Correction form state
  const [corrHouseholdId, setCorrHouseholdId] = useState("");
  const [corrDate, setCorrDate] = useState("");
  const [corrStatus, setCorrStatus] = useState("delivered");
  const [corrReason, setCorrReason] = useState("");
  const [corrNotDeliveredReason, setCorrNotDeliveredReason] = useState("");
  const [pendingCorrectionConfirm, setPendingCorrectionConfirm] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Optional pasted-WhatsApp AI assistant state
  const [waHouseholdId, setWaHouseholdId] = useState("");
  const [waMessage, setWaMessage] = useState("");
  const [waLoading, setWaLoading] = useState(false);
  const [waPreview, setWaPreview] = useState(null);
  const [waError, setWaError] = useState("");

  const loadHouseholdDetail = useCallback(async (householdId, monthVal) => {
    if (!householdId) return;
    setDetailLoading(true);
    try {
      const detail = await ownerApi.householdDetail(householdId, monthVal);
      setHouseholdDetail(detail);
    } catch (err) {
      setError(err.message || "Failed to load household details.");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const loadAll = useCallback(
    async (monthVal, dateVal) => {
      setError("");
      try {
        const dash = await ownerApi.dashboard(monthVal);
        setDashboard(dash);

        const effectiveMonth = monthVal || dash.today_ist.slice(0, 7);
        const effectiveDate = dateVal || dash.today_ist;
        if (!monthVal) setSelectedMonth(effectiveMonth);
        if (!dateVal) setProofDate(effectiveDate);

        const [hhList, proofList, unmarkedList, corrList, msgList] = await Promise.all([
          ownerApi.households(effectiveMonth),
          ownerApi.deliveries(effectiveDate),
          ownerApi.unmarked(),
          ownerApi.corrections(),
          ownerApi.messages(),
        ]);
        setHouseholds(hhList);
        setProofItems(proofList);
        setUnmarkedItems(unmarkedList);
        setCorrections(corrList);
        setMessages(msgList);

        if (!corrHouseholdId && hhList.length > 0) {
          setCorrHouseholdId(hhList[0].household.id);
        }
        if (!waHouseholdId && hhList.length > 0) {
          setWaHouseholdId(hhList[0].household.id);
        }
        if (selectedHouseholdId) {
          await loadHouseholdDetail(selectedHouseholdId, effectiveMonth);
        }
      } catch (err) {
        setError(err.message || "Failed to load owner dashboard.");
      }
    },
    [corrHouseholdId, selectedHouseholdId, loadHouseholdDetail]
  );

  useEffect(() => {
    loadAll(selectedMonth || undefined, proofDate || undefined);
  }, [selectedMonth, proofDate]); // eslint-disable-line react-hooks/exhaustive-deps

  function handleOpenHouseholdView(householdId) {
    setSelectedHouseholdId(householdId);
    setCorrHouseholdId(householdId);
    setTab("household");
    loadHouseholdDetail(householdId, selectedMonth || undefined);
  }

  function requestCorrectionConfirmation(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (!corrHouseholdId || !corrDate || !corrReason.trim()) {
      setError("Household, date, and audit correction reason are required.");
      return;
    }
    if (corrStatus === "not_delivered" && !corrNotDeliveredReason.trim()) {
      setError("Please provide a not-delivered reason.");
      return;
    }
    setPendingCorrectionConfirm(true);
  }

  async function submitConfirmedCorrection() {
    setActionBusy(true);
    setError("");
    try {
      await ownerApi.correctDelivery({
        household_id: corrHouseholdId,
        delivery_date: corrDate,
        corrected_status: corrStatus,
        correction_reason: corrReason.trim(),
        not_delivered_reason:
          corrStatus === "not_delivered" ? corrNotDeliveredReason.trim() : null,
      });
      setPendingCorrectionConfirm(false);
      setCorrReason("");
      setCorrNotDeliveredReason("");
      setNotice("Delivery record updated and audit entry preserved.");
      await loadAll(selectedMonth, proofDate);
    } catch (err) {
      setPendingCorrectionConfirm(false);
      setError(err.message || "Failed to apply correction.");
    } finally {
      setActionBusy(false);
    }
  }

  async function handleUpdateMessageStatus(msgId, nextStatus) {
    setError("");
    setNotice("");
    try {
      await ownerApi.updateMessageStatus(msgId, nextStatus);
      setNotice(`Message marked as ${nextStatus.replace("_", " ")}.`);
      await loadAll(selectedMonth, proofDate);
    } catch (err) {
      setError(err.message || "Failed to update message status.");
    }
  }

  async function handleWaPreview(event) {
    event.preventDefault();
    setWaError("");
    setWaPreview(null);
    if (!waHouseholdId || !waMessage.trim()) {
      setWaError("Please select a household and paste the WhatsApp message.");
      return;
    }
    setWaLoading(true);
    try {
      const res = await ownerApi.aiWhatsappPreview(waHouseholdId, waMessage.trim());
      setWaPreview(res);
    } catch (err) {
      setWaError(err.message || "WhatsApp AI assistant is unavailable right now.");
    } finally {
      setWaLoading(false);
    }
  }

  async function handleWaConfirm() {
    if (!waPreview || !waPreview.can_confirm) return;
    setActionBusy(true);
    setWaError("");
    setNotice("");
    try {
      await ownerApi.aiWhatsappConfirm({
        household_id: waHouseholdId,
        original_message: waMessage.trim(),
        intent: waPreview.intent,
        pause_start_date: waPreview.pause_start_date,
        pause_end_date: waPreview.pause_end_date,
        is_indefinite_pause: waPreview.is_indefinite_pause,
        resume_date: waPreview.resume_date,
      });
      setWaMessage("");
      setWaPreview(null);
      setNotice("Confirmed WhatsApp request and updated household schedule.");
      await loadAll(selectedMonth, proofDate);
    } catch (err) {
      setWaError(err.message || "Could not save WhatsApp request.");
    } finally {
      setActionBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:py-8">
      <ConfirmDialog
        open={pendingCorrectionConfirm}
        title="Confirm Delivery Correction"
        message={`Save correction for ${corrDate} as "${corrStatus}" with audit reason "${corrReason.trim()}"?`}
        confirmLabel="Save Correction"
        variant="primary"
        busy={actionBusy}
        onConfirm={submitConfirmedCorrection}
        onCancel={() => setPendingCorrectionConfirm(false)}
      />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Owner Operations Dashboard</h1>
          <p className="text-sm text-slate-600">
            Household billing, daily proof, unmarked resolution, and customer inbox.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="owner-month" className="text-xs font-medium text-slate-600">
            Billing Month:
          </label>
          <input
            id="owner-month"
            type="month"
            aria-label="Billing month"
            value={selectedMonth}
            onChange={(e) => setSelectedMonth(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
          />
        </div>
      </div>

      <AlertBanner type="error" message={error} onDismiss={() => setError("")} />
      <AlertBanner type="success" message={notice} onDismiss={() => setNotice("")} />

      {dashboard ? (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <SummaryStatCard
            label="Active Households"
            value={dashboard.active_household_count}
            subtext="Active subscriptions"
          />
          <SummaryStatCard
            label={`Today's Progress (${dashboard.today_ist})`}
            value={`${dashboard.today_delivered_count} / ${dashboard.today_total_active_route}`}
            subtext={`${dashboard.today_not_delivered_count} not delivered`}
          />
          <SummaryStatCard
            label="Pending Attention"
            value={dashboard.today_pending_count}
            subtext={`${dashboard.unmarked_past_count} past unmarked · ${dashboard.open_messages_count} open msgs`}
            accent={dashboard.today_pending_count > 0 || dashboard.unmarked_past_count > 0 ? "amber" : "default"}
          />
          <SummaryStatCard
            label={`Tomorrow's Milk (${dashboard.tomorrow_ist})`}
            value={formatLitresFromMl(dashboard.tomorrow_total_ml)}
            subtext={`${dashboard.tomorrow_household_count} scheduled households`}
            accent="emerald"
          />
          <SummaryStatCard
            label={`Total Monthly Bill (${selectedMonth || dashboard.today_ist.slice(0, 7)})`}
            value={formatRupeesFromPaise(dashboard.total_monthly_bill_paise)}
            subtext="Delivered milk only"
            accent="emerald"
          />
        </section>
      ) : null}

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {[
          ["bills", "Households & Bills"],
          ["household", "Individual Household View"],
          ["proof", "Daily Proof & Corrections"],
          ["messages", `Inbox (${messages.length})`],
          ["whatsapp", "WhatsApp Assistant"],
        ].map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`rounded-lg px-3.5 py-2 text-xs font-semibold ${
              tab === key
                ? "bg-slate-900 text-white"
                : "bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Tab 1: All Households & Monthly Bills */}
      {tab === "bills" ? (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-900">
              All Households & Monthly Bills ({selectedMonth})
            </h2>
            {dashboard ? (
              <span className="text-sm font-bold text-emerald-700">
                Total: {formatRupeesFromPaise(dashboard.total_monthly_bill_paise)}
              </span>
            ) : null}
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Household</th>
                  <th className="py-2 pr-4">Daily Qty</th>
                  <th className="py-2 pr-4">Delivered</th>
                  <th className="py-2 pr-4">Paused</th>
                  <th className="py-2 pr-4">Not Delivered</th>
                  <th className="py-2 pr-4">Unmarked</th>
                  <th className="py-2 pr-4">Monthly Bill</th>
                  <th className="py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {households.map((row) => (
                  <tr key={row.household.id}>
                    <td className="py-2.5 pr-4 font-medium">
                      {row.household.household_name}
                      {!row.household.is_active ? (
                        <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500">
                          Inactive
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2.5 pr-4 text-xs">
                      {formatLitresFromMl(row.household.daily_quantity_ml)}
                    </td>
                    <td className="py-2.5 pr-4 text-xs">{row.monthly_bill.delivered_days}</td>
                    <td className="py-2.5 pr-4 text-xs">{row.monthly_bill.paused_days}</td>
                    <td className="py-2.5 pr-4 text-xs">{row.monthly_bill.not_delivered_days}</td>
                    <td className="py-2.5 pr-4 text-xs">{row.monthly_bill.unmarked_days}</td>
                    <td className="py-2.5 pr-4 text-xs font-semibold text-emerald-700">
                      {formatRupeesFromPaise(row.monthly_bill.total_amount_paise)}
                    </td>
                    <td className="py-2.5">
                      <button
                        type="button"
                        onClick={() => handleOpenHouseholdView(row.household.id)}
                        className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                      >
                        View Details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {/* Tab 2: Individual Household View */}
      {tab === "household" ? (
        <section className="space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-slate-900">Individual Household View</h2>
              <select
                aria-label="Select household"
                value={selectedHouseholdId}
                onChange={(e) => handleOpenHouseholdView(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="">-- Choose a household --</option>
                {households.map((row) => (
                  <option key={row.household.id} value={row.household.id}>
                    {row.household.household_name}
                  </option>
                ))}
              </select>
            </div>

            {detailLoading ? (
              <p className="mt-4 text-sm text-slate-500">Loading household details...</p>
            ) : !householdDetail ? (
              <p className="mt-4 text-sm text-slate-500">
                Select a household from the dropdown or click &ldquo;View Details&rdquo; in Households &amp; Bills.
              </p>
            ) : (
              <div className="mt-4 space-y-5">
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs space-y-1">
                    <p className="text-sm font-bold text-slate-900">
                      {householdDetail.household.household_name}
                    </p>
                    <p className="text-slate-700">{householdDetail.household.address}</p>
                    {householdDetail.household.landmark ? (
                      <p className="text-slate-500">Landmark: {householdDetail.household.landmark}</p>
                    ) : null}
                    <p className="pt-1 font-medium text-slate-800">
                      Daily: {formatLitresFromMl(householdDetail.household.daily_quantity_ml)} · Start:{" "}
                      {householdDetail.household.start_date}
                    </p>
                  </div>

                  <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4">
                    <p className="text-xs font-medium uppercase text-emerald-900">
                      Monthly Bill ({selectedMonth})
                    </p>
                    <p className="mt-1 text-2xl font-bold text-emerald-900">
                      {formatRupeesFromPaise(householdDetail.monthly_bill.total_amount_paise)}
                    </p>
                    <p className="mt-1 text-xs text-emerald-800">
                      {formatLitresFromMl(householdDetail.monthly_bill.total_delivered_ml)} delivered
                    </p>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-center text-xs">
                    <div className="rounded-lg border border-slate-200 p-2">
                      <p className="text-slate-500">Delivered</p>
                      <p className="text-lg font-bold text-emerald-700">
                        {householdDetail.monthly_bill.delivered_days}
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-200 p-2">
                      <p className="text-slate-500">Paused</p>
                      <p className="text-lg font-bold text-amber-700">
                        {householdDetail.monthly_bill.paused_days}
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-200 p-2">
                      <p className="text-slate-500">Not Delivered</p>
                      <p className="text-lg font-bold text-rose-700">
                        {householdDetail.monthly_bill.not_delivered_days}
                      </p>
                    </div>
                    <div className="rounded-lg border border-slate-200 p-2">
                      <p className="text-slate-500">Unmarked</p>
                      <p className="text-lg font-bold text-orange-700">
                        {householdDetail.monthly_bill.unmarked_days}
                      </p>
                    </div>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                        <th className="py-2 pr-4">Date</th>
                        <th className="py-2 pr-4">Status</th>
                        <th className="py-2 pr-4">Qty</th>
                        <th className="py-2 pr-4">Amount</th>
                        <th className="py-2 pr-4">Reason</th>
                        <th className="py-2">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {householdDetail.history.map((item) => (
                        <tr key={item.delivery_date}>
                          <td className="py-2 pr-4 font-mono text-xs">{item.delivery_date}</td>
                          <td className="py-2 pr-4">
                            <StatusBadge status={item.status} />
                          </td>
                          <td className="py-2 pr-4 text-xs">
                            {formatLitresFromMl(item.quantity_ml)}
                          </td>
                          <td className="py-2 pr-4 text-xs font-medium">
                            {item.status === "delivered"
                              ? formatRupeesFromPaise(item.amount_paise)
                              : "—"}
                          </td>
                          <td className="py-2 pr-4 text-xs text-slate-600">
                            {item.not_delivered_reason || "—"}
                          </td>
                          <td className="py-2">
                            <button
                              type="button"
                              onClick={() => {
                                setCorrHouseholdId(householdDetail.household.id);
                                setCorrDate(item.delivery_date);
                                setTab("proof");
                              }}
                              className="rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                            >
                              Correct
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </section>
      ) : null}

      {/* Tab 3: Daily Delivery Proof, Unmarked & Corrections */}
      {tab === "proof" ? (
        <section className="space-y-6">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">Daily Delivery Proof</h2>
              <input
                type="date"
                aria-label="Proof date"
                value={proofDate}
                onChange={(e) => setProofDate(e.target.value)}
                className="rounded border border-slate-300 px-2.5 py-1 text-xs"
              />
            </div>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <th className="py-2 pr-4">Household</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Quantity</th>
                    <th className="py-2 pr-4">Marked By</th>
                    <th className="py-2 pr-4">Reason</th>
                    <th className="py-2">Corrections</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {proofItems.map((item) => (
                    <tr key={item.household_id}>
                      <td className="py-2 pr-4 font-medium">{item.household_name}</td>
                      <td className="py-2 pr-4">
                        <StatusBadge status={item.status} />
                      </td>
                      <td className="py-2 pr-4 text-xs">{formatLitresFromMl(item.quantity_ml)}</td>
                      <td className="py-2 pr-4 text-xs">{item.marked_by_name || "—"}</td>
                      <td className="py-2 pr-4 text-xs text-slate-600">
                        {item.not_delivered_reason || "—"}
                      </td>
                      <td className="py-2 text-xs">{item.correction_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Past Unmarked Deliveries ({unmarkedItems.length})
              </h2>
              <div className="mt-3 space-y-2">
                {unmarkedItems.length === 0 ? (
                  <p className="text-xs text-slate-500">No unmarked past deliveries found.</p>
                ) : (
                  unmarkedItems.map((item) => (
                    <div
                      key={`${item.household_id}-${item.delivery_date}`}
                      className="flex items-center justify-between rounded-lg border border-slate-200 p-2.5 text-xs"
                    >
                      <div>
                        <span className="font-semibold text-slate-800">{item.household_name}</span>
                        <span className="ml-2 font-mono text-slate-600">{item.delivery_date}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setCorrHouseholdId(item.household_id);
                          setCorrDate(item.delivery_date);
                        }}
                        className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800"
                      >
                        Select
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Resolve Unmarked or Correct Delivery
              </h2>
              <form onSubmit={requestCorrectionConfirmation} className="mt-3 space-y-3">
                <div>
                  <label htmlFor="corr-hh" className="block text-xs font-medium text-slate-700">
                    Household
                  </label>
                  <select
                    id="corr-hh"
                    value={corrHouseholdId}
                    onChange={(e) => setCorrHouseholdId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                  >
                    {households.map((row) => (
                      <option key={row.household.id} value={row.household.id}>
                        {row.household.household_name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="corr-date" className="block text-xs font-medium text-slate-700">
                      Delivery Date
                    </label>
                    <input
                      id="corr-date"
                      type="date"
                      value={corrDate}
                      onChange={(e) => setCorrDate(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="corr-status" className="block text-xs font-medium text-slate-700">
                      Corrected Status
                    </label>
                    <select
                      id="corr-status"
                      value={corrStatus}
                      onChange={(e) => setCorrStatus(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      <option value="delivered">Delivered</option>
                      <option value="not_delivered">Not Delivered</option>
                    </select>
                  </div>
                </div>
                {corrStatus === "not_delivered" ? (
                  <div>
                    <label
                      htmlFor="corr-nd-reason"
                      className="block text-xs font-medium text-slate-700"
                    >
                      Not-Delivered Reason
                    </label>
                    <input
                      id="corr-nd-reason"
                      type="text"
                      value={corrNotDeliveredReason}
                      onChange={(e) => setCorrNotDeliveredReason(e.target.value)}
                      placeholder="e.g. Gate locked"
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                ) : null}
                <div>
                  <label htmlFor="corr-reason" className="block text-xs font-medium text-slate-700">
                    Audit Correction Reason
                  </label>
                  <textarea
                    id="corr-reason"
                    rows={2}
                    value={corrReason}
                    onChange={(e) => setCorrReason(e.target.value)}
                    placeholder="Reason for this correction..."
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  Save Correction
                </button>
              </form>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">Correction Audit History</h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <th className="py-2 pr-4">Household</th>
                    <th className="py-2 pr-4">Date</th>
                    <th className="py-2 pr-4">Original → Corrected</th>
                    <th className="py-2 pr-4">Reason</th>
                    <th className="py-2">Owner</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {corrections.map((c) => (
                    <tr key={c.id}>
                      <td className="py-2 pr-4 font-medium">{c.household_name}</td>
                      <td className="py-2 pr-4 font-mono text-xs">{c.delivery_date}</td>
                      <td className="py-2 pr-4 text-xs">
                        <StatusBadge status={c.original_status} /> →{" "}
                        <StatusBadge status={c.corrected_status} />
                      </td>
                      <td className="py-2 pr-4 text-xs text-slate-700">{c.correction_reason}</td>
                      <td className="py-2 text-xs text-slate-600">{c.owner_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      ) : null}

      {/* Tab 4: Messages & Complaints Inbox */}
      {tab === "messages" ? (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Messages & Complaints Inbox
          </h2>
          <div className="mt-4 space-y-3">
            {messages.length === 0 ? (
              <p className="text-xs text-slate-500">No messages reported.</p>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3.5 text-sm"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-900">{msg.household_name}</span>
                      <span className="text-xs text-slate-500">
                        {msg.message_type}
                        {msg.delivery_date ? ` · Date: ${msg.delivery_date}` : ""}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-xs font-medium capitalize ${
                          MESSAGE_STATUS_STYLES[msg.status] || "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {msg.status.replace("_", " ")}
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs text-slate-700">{msg.message}</p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      ["open", "Open"],
                      ["under_review", "Under Review"],
                      ["resolved", "Resolved"],
                    ].map(([statusVal, label]) => (
                      <button
                        key={statusVal}
                        type="button"
                        disabled={msg.status === statusVal}
                        onClick={() => handleUpdateMessageStatus(msg.id, statusVal)}
                        className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                          msg.status === statusVal
                            ? "border-slate-900 bg-slate-900 text-white"
                            : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      ) : null}

      {/* Tab 5: Optional Owner Pasted-WhatsApp Assistant */}
      {tab === "whatsapp" ? (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Pasted WhatsApp Message Assistant (Manual Review Required)
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Paste a customer&apos;s WhatsApp message to extract pause or resume dates with Gemini. Nothing is saved until you review and confirm.
          </p>

          <form onSubmit={handleWaPreview} className="mt-4 space-y-3">
            <div>
              <label htmlFor="wa-hh" className="block text-xs font-medium text-slate-700">
                Select Household
              </label>
              <select
                id="wa-hh"
                value={waHouseholdId}
                onChange={(e) => setWaHouseholdId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm sm:max-w-sm"
              >
                {households.map((row) => (
                  <option key={row.household.id} value={row.household.id}>
                    {row.household.household_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="wa-msg" className="block text-xs font-medium text-slate-700">
                Pasted WhatsApp Message
              </label>
              <textarea
                id="wa-msg"
                rows={3}
                maxLength={500}
                value={waMessage}
                onChange={(e) => setWaMessage(e.target.value)}
                placeholder="Paste customer WhatsApp message here..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={waLoading}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
            >
              {waLoading ? "Extracting..." : "Preview Interpreted Dates"}
            </button>
          </form>

          {waError ? (
            <div role="alert" className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {waError}
            </div>
          ) : null}

          {waPreview ? (
            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs space-y-2">
              <p className="font-semibold uppercase text-slate-700">
                Interpreted Intent: {waPreview.intent}
              </p>
              {waPreview.intent === "pause" && waPreview.pause_start_date ? (
                <p>
                  Dates: <span className="font-mono font-semibold">{waPreview.pause_start_date}</span>{" "}
                  to{" "}
                  <span className="font-mono font-semibold">
                    {waPreview.pause_end_date ||
                      (waPreview.is_indefinite_pause ? "Until resumed" : "Unspecified")}
                  </span>
                </p>
              ) : null}
              {waPreview.intent === "resume" && waPreview.resume_date ? (
                <p>
                  Resume date: <span className="font-mono font-semibold">{waPreview.resume_date}</span>
                </p>
              ) : null}
              {waPreview.clarification_question ? (
                <p className="text-amber-900">{waPreview.clarification_question}</p>
              ) : null}
              {waPreview.validation_error ? (
                <p className="font-medium text-rose-700">{waPreview.validation_error}</p>
              ) : null}

              <div className="flex gap-2 pt-1">
                {waPreview.can_confirm ? (
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={handleWaConfirm}
                    className="rounded-lg bg-emerald-700 px-3.5 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                  >
                    {actionBusy ? "Saving..." : "Confirm & Apply"}
                  </button>
                ) : null}
                <button
                  type="button"
                  onClick={() => setWaPreview(null)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-600"
                >
                  Clear Preview
                </button>
              </div>
            </div>
          ) : null}
        </section>
      ) : null}
    </main>
  );
}
