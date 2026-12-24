import { Activity, ChevronRight, LogOut, Plus } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import type { NavKey } from '../types';
import { navMeta } from '../constants';
import { useClinician } from '../ClinicianContext';
import { Button } from '../../../components/ui/Button';
import { reviewsApi } from '../reviewsApi';

const navItems = Object.entries(navMeta) as [NavKey, (typeof navMeta)[NavKey]][];

/** Sidebar + page area shared by every clinician route. */
export function ClinicianShell({ onLogout }: { onLogout?: () => void }) {
  const waiting = useWaitingReviews();
  return (
    <main className="min-h-screen bg-[#F8FAFC] font-sans text-slate-950 print:bg-white">
      <div className="flex min-h-screen">
        <Sidebar onLogout={onLogout} waiting={waiting} />
        <section className="min-w-0 flex-1 px-4 py-5 lg:px-8">
          <MobileNav waiting={waiting} />
          <Outlet />
        </section>
      </div>
    </main>
  );
}

/** Plans waiting for this doctor's review, refreshed on each page change (0 when the queue can't be read). */
function useWaitingReviews() {
  const { pathname } = useLocation();
  const [count, setCount] = useState(0);
  useEffect(() => {
    let current = true;
    reviewsApi
      .queue("not_reviewed")
      .then((plans) => current && setCount(plans.length))
      .catch(() => current && setCount(0));
    return () => {
      current = false;
    };
  }, [pathname]);
  return count;
}

function CountBadge({ count, active }: { count: number; active?: boolean }) {
  if (!count) return null;
  return (
    <span
      aria-label={`${count} waiting`}
      className={`ml-auto rounded-full px-2 py-0.5 text-xs font-bold ${active ? "bg-cyan-600 text-white" : "bg-amber-100 text-amber-800"}`}
    >
      {count}
    </span>
  );
}

function Sidebar({ onLogout, waiting }: { onLogout?: () => void; waiting: number }) {
  const { currentUser } = useClinician();
  const displayName = currentUser?.fullName || currentUser?.email || "Signed-in clinician";

  return (
    <aside className="sticky top-0 hidden h-screen w-[260px] shrink-0 flex-col border-r border-slate-200 bg-white px-4 py-5 lg:flex print:hidden">
      <Link to="/home" className="flex items-center gap-3 rounded-[22px] bg-slate-950 p-4 text-white">
        <span className="flex h-10 w-10 items-center justify-center rounded-2xl bg-cyan-400/20 text-cyan-200">
          <Activity className="h-5 w-5" />
        </span>
        <span>
          <span className="block text-lg font-bold">CardioXAI</span>
          <span className="block text-xs text-slate-300">Clinician workspace</span>
        </span>
      </Link>

      <Link
        to="/assessments/new"
        className="mt-5 flex min-h-12 items-center justify-center gap-2 rounded-2xl bg-cyan-600 px-4 text-sm font-bold text-white shadow-sm transition hover:bg-cyan-700"
      >
        <Plus className="h-4 w-4" />
        New assessment
      </Link>

      <nav className="mt-5 space-y-1.5">
        {navItems.map(([id, item]) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={id}
              to={item.path}
              end={id === "assessments"}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-2xl px-4 py-3 text-sm font-semibold transition ${
                  isActive ? "bg-cyan-50 text-cyan-700 ring-1 ring-cyan-100" : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon className="h-5 w-5" />
                  {item.label}
                  {id === "reviews" ? <CountBadge count={waiting} active={isActive} /> : null}
                </>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="mt-auto rounded-2xl border border-slate-200 p-4">
        <p className="truncate text-sm font-bold text-slate-900">{displayName}</p>
        {currentUser?.email && currentUser.fullName ? <p className="truncate text-xs text-slate-500">{currentUser.email}</p> : null}
        {onLogout ? (
          <Button variant="secondary" className="mt-3 w-full" onClick={onLogout}>
            <LogOut className="h-4 w-4" />
            Log out
          </Button>
        ) : null}
      </div>
    </aside>
  );
}

/** Compact nav for screens narrower than the sidebar breakpoint. */
function MobileNav({ waiting }: { waiting: number }) {
  return (
    <nav className="mb-4 flex gap-2 overflow-x-auto lg:hidden print:hidden">
      <Link to="/assessments/new" className="shrink-0 rounded-2xl bg-cyan-600 px-4 py-2 text-sm font-semibold text-white">
        + New
      </Link>
      {navItems.map(([id, item]) => (
        <NavLink
          key={id}
          to={item.path}
          end={id === "assessments"}
          className={({ isActive }) =>
            `shrink-0 rounded-2xl px-4 py-2 text-sm font-semibold ${
              isActive ? "bg-slate-950 text-white" : "bg-white text-slate-600 ring-1 ring-slate-200"
            }`
          }
        >
          {item.label}
          {id === "reviews" && waiting ? ` (${waiting})` : null}
        </NavLink>
      ))}
    </nav>
  );
}

export type Crumb = { label: string; to?: string };

/** Title block at the top of each page, with optional breadcrumbs and actions. */
export function PageHeader({
  title,
  subtitle,
  crumbs,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  crumbs?: Crumb[];
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-col gap-4 print:hidden lg:flex-row lg:items-end lg:justify-between">
      <div className="min-w-0">
        {crumbs?.length ? (
          <ol className="mb-2 flex flex-wrap items-center gap-1 text-sm text-slate-500">
            {crumbs.map((crumb, index) => (
              <li key={`${crumb.label}-${index}`} className="flex items-center gap-1">
                {index > 0 ? <ChevronRight className="h-3.5 w-3.5" /> : null}
                {crumb.to ? (
                  <Link to={crumb.to} className="font-semibold hover:text-cyan-700">{crumb.label}</Link>
                ) : (
                  <span>{crumb.label}</span>
                )}
              </li>
            ))}
          </ol>
        ) : null}
        <h1 className="text-2xl font-bold tracking-tight text-slate-950 md:text-3xl">{title}</h1>
        {subtitle ? <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-500">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-3">{actions}</div> : null}
    </header>
  );
}
