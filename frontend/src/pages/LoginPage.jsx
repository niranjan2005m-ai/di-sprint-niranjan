import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { roleHomePath, useAuth } from "../context/AuthContext";

const DEMO_ACCOUNTS = [
  { role: "Customer (Sharma, 1 L)", phone: "0000000101", pin: "1234" },
  { role: "Customer (Khan, 1 L)", phone: "0000000104", pin: "1234" },
  { role: "Customer (Reddy, 2 L)", phone: "0000000108", pin: "1234" },
  { role: "Delivery Staff (Ramesh)", phone: "0000000201", pin: "2345" },
  { role: "Dairy Owner", phone: "0000000901", pin: "9999" },
];

export default function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();

  const [phone, setPhone] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (user) {
    return <Navigate to={roleHomePath(user.role)} replace />;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    if (!phone.trim() || !pin.trim()) {
      setError("Please enter both your phone identifier and PIN.");
      return;
    }

    setSubmitting(true);
    try {
      const loggedInUser = await login(phone.trim(), pin.trim());
      navigate(roleHomePath(loggedInUser.role), { replace: true });
    } catch (err) {
      setError(err.message || "Login failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
          Gokula Fresh Dairy · Vijayanagar, Mysuru
        </p>
        <h1 className="mt-1 text-2xl font-bold text-slate-900">Sign in to MilkFlow</h1>
        <p className="mt-1 text-sm text-slate-600">
          Enter your assigned demo phone identifier and PIN.
        </p>

        {error ? (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"
          >
            {error}
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label htmlFor="phone" className="block text-sm font-medium text-slate-700">
              Phone Identifier
            </label>
            <input
              id="phone"
              type="text"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="e.g. 0000000101"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="pin" className="block text-sm font-medium text-slate-700">
              PIN
            </label>
            <input
              id="pin"
              type="password"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Enter PIN"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
          <span>Phase 2 Demo Portal</span>
          <Link to="/health" className="font-medium text-emerald-700 hover:underline">
            Check System Health
          </Link>
        </div>
      </div>

      <section className="mt-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Fictional Demo Accounts (Testing Only)
        </h2>
        <div className="mt-2 space-y-1.5 text-xs text-slate-700">
          {DEMO_ACCOUNTS.map((acct) => (
            <div key={acct.phone} className="flex items-center justify-between">
              <span>{acct.role}</span>
              <button
                type="button"
                onClick={() => {
                  setPhone(acct.phone);
                  setPin(acct.pin);
                }}
                className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-800 hover:bg-slate-200"
              >
                {acct.phone} / {acct.pin}
              </button>
            </div>
          ))}
        </div>
      </section>
    </main>
  );
}
