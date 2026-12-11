import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const ROLE_LABELS = {
  household: "Customer",
  staff: "Delivery Staff",
  owner: "Dairy Owner",
};

export default function Navbar() {
  const { user, logout } = useAuth();

  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
        <div>
          <span className="text-base font-bold text-slate-900">Gokula MilkFlow</span>
          <span className="ml-2 hidden text-xs text-slate-500 sm:inline">
            Gokula Fresh Dairy · Vijayanagar, Mysuru
          </span>
        </div>

        <div className="flex items-center gap-3">
          <Link
            to="/health"
            className="text-xs font-medium text-slate-600 hover:text-slate-900"
          >
            System Health
          </Link>

          {user ? (
            <>
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
                {user.name} · {ROLE_LABELS[user.role] || user.role}
              </span>
              <button
                type="button"
                onClick={logout}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Logout
              </button>
            </>
          ) : null}
        </div>
      </div>
    </header>
  );
}
