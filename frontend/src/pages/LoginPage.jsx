import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import AlertBanner from "../components/AlertBanner";
import { roleHomePath, useAuth } from "../context/AuthContext";

const DEMO_LOGINS = [
  {
    label: "Household customer (Sharma)",
    subtitle: "1.0 L daily · Fictional ID 0000000101",
    phone: "0000000101",
    pin: "1234",
  },
  {
    label: "Delivery staff",
    subtitle: "Today's route · Fictional ID 0000000201",
    phone: "0000000201",
    pin: "2345",
  },
  {
    label: "Owner",
    subtitle: "Operations & billing · Fictional ID 0000000901",
    phone: "0000000901",
    pin: "9999",
  },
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

  async function performLogin(phoneValue, pinValue) {
    setError("");
    if (!phoneValue.trim() || !pinValue.trim()) {
      setError("Please enter both your phone number and PIN.");
      return;
    }

    setSubmitting(true);
    try {
      const loggedInUser = await login(phoneValue.trim(), pinValue.trim());
      navigate(roleHomePath(loggedInUser.role), { replace: true });
    } catch (err) {
      setError(err.message || "Login failed.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleSubmit(event) {
    event.preventDefault();
    performLogin(phone, pin);
  }

  return (
    <main className="mx-auto max-w-md px-4 py-10">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
          Gokula Fresh Dairy · Vijayanagar, Mysuru
        </p>
        <h1 className="mt-1 text-2xl font-bold text-slate-900">Sign in to MilkFlow</h1>
        <p className="mt-1 text-sm text-slate-600">
          Enter your phone number and PIN to open your dashboard.
        </p>

        <div className="mt-4">
          <AlertBanner type="error" message={error} onDismiss={() => setError("")} />
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label htmlFor="phone" className="block text-sm font-medium text-slate-700">
              Phone Number
            </label>
            <input
              id="phone"
              type="text"
              autoComplete="username"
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
              autoComplete="current-password"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Enter PIN"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Login"}
          </button>
        </form>

        <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
          <span>Demo Accounts (Testing Only)</span>
          <Link to="/health" className="font-medium text-emerald-700 hover:underline">
            System Health
          </Link>
        </div>
      </div>

      <section className="mt-5 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Quick Demo Login (Fictional Test Accounts)
        </h2>
        <div className="mt-3 space-y-2">
          {DEMO_LOGINS.map((demo) => (
            <button
              key={demo.phone}
              type="button"
              disabled={submitting}
              onClick={() => {
                setPhone(demo.phone);
                setPin(demo.pin);
                performLogin(demo.phone, demo.pin);
              }}
              className="flex w-full items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-left transition hover:border-emerald-300 hover:bg-emerald-50 disabled:opacity-60"
            >
              <div>
                <p className="text-sm font-semibold text-slate-900">{demo.label}</p>
                <p className="text-xs text-slate-500">{demo.subtitle}</p>
              </div>
              <span className="rounded bg-white px-2 py-1 text-xs font-medium text-emerald-700 shadow-sm">
                Demo Login
              </span>
            </button>
          ))}
        </div>
      </section>
    </main>
  );
}
