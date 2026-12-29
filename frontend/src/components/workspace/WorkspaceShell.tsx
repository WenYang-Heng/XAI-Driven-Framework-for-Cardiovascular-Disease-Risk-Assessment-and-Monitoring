import { useEffect, useLayoutEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { Activity, LogOut, Menu, X, type LucideIcon } from "lucide-react";
import { Button } from "../ui/Button";

export type WorkspaceNavItem = {
  id: string;
  label: string;
  icon: LucideIcon;
  to: string;
  active: boolean;
  /** Things waiting there. Nothing is shown for 0. */
  waiting?: number;
};
export type WorkspaceNavGroup = { label?: string; items: WorkspaceNavItem[] };

type WorkspaceShellProps = {
  /** "Clinician workspace" or "Administration". */
  area: string;
  home: string;
  groups: WorkspaceNavGroup[];
  /** The one main action, kept above the menu on every page. */
  action?: { label: string; icon: LucideIcon; to: string };
  user?: { fullName?: string; email?: string } | null;
  onLogout?: () => void;
  children: ReactNode;
};

const focusRing = "focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100";

/** Menu and page area shared by the clinician and admin workspaces, so both work the same way. */
export function WorkspaceShell({ children, ...menu }: WorkspaceShellProps) {
  // On <body>, not on a wrapper, because dialogs are drawn outside the page (index.css has the styles).
  useLayoutEffect(() => {
    document.body.classList.add("workspace");
    return () => document.body.classList.remove("workspace");
  }, []);
  return (
    <main className="min-h-screen bg-[#F8FAFC] text-slate-950 lg:flex print:bg-white">
      <aside className="sticky top-0 hidden h-screen w-[248px] shrink-0 flex-col overflow-y-auto border-r border-slate-200 bg-white px-3 py-5 lg:flex print:hidden">
        <Brand area={menu.area} home={menu.home} />
        <MenuContent {...menu} />
      </aside>
      <TopBar {...menu} />
      <section className="min-w-0 flex-1 px-4 py-6 lg:px-8 print:p-0">{children}</section>
    </main>
  );
}

function Brand({ area, home }: { area: string; home: string }) {
  return (
    <Link to={home} className={`flex items-center gap-3 rounded-xl px-2 py-1 ${focusRing}`}>
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-slate-950 text-cyan-300">
        <Activity className="h-5 w-5" aria-hidden="true" />
      </span>
      <span className="min-w-0">
        <span className="block font-bold leading-5">CardioXAI</span>
        <span className="block truncate text-xs text-slate-600">{area}</span>
      </span>
    </Link>
  );
}

function MenuContent({ groups, action, user, onLogout }: Omit<WorkspaceShellProps, "children" | "area" | "home">) {
  const name = user?.fullName || user?.email;
  return (
    <>
      {action ? (
        <Link
          to={action.to}
          className={`mt-5 flex min-h-11 items-center justify-center gap-2 rounded-xl bg-cyan-600 px-4 text-sm font-semibold text-white transition hover:bg-cyan-700 ${focusRing}`}
        >
          <action.icon className="h-4 w-4" aria-hidden="true" />
          {action.label}
        </Link>
      ) : null}
      <nav className="mt-5 space-y-5" aria-label="Main menu">
        {groups.map((group, index) => (
          <div key={group.label ?? index}>
            {group.label ? <p className="px-3 pb-1 text-xs font-semibold text-slate-600">{group.label}</p> : null}
            <ul className="space-y-0.5">
              {group.items.map((item) => <li key={item.id}><MenuLink item={item} /></li>)}
            </ul>
          </div>
        ))}
      </nav>
      {name || onLogout ? (
        <div className="mt-6 border-t border-slate-200 px-3 pt-4 lg:mt-auto">
          {name ? <p className="truncate text-sm font-semibold text-slate-900">{name}</p> : null}
          {user?.fullName && user.email ? <p className="truncate text-xs text-slate-600">{user.email}</p> : null}
          {onLogout ? (
            <Button variant="ghost" className="-ml-3 mt-1 px-3!" onClick={onLogout}>
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Log out
            </Button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

function MenuLink({ item }: { item: WorkspaceNavItem }) {
  return (
    <Link
      to={item.to}
      aria-current={item.active ? "page" : undefined}
      className={`flex min-h-11 items-center gap-3 rounded-xl px-3 text-sm font-semibold transition ${focusRing} ${
        item.active ? "bg-cyan-50 text-cyan-800" : "text-slate-600 hover:bg-slate-100 hover:text-slate-950"
      }`}
    >
      <item.icon className="h-5 w-5 shrink-0" aria-hidden="true" />
      {item.label}
      {item.waiting ? (
        <span className="ml-auto rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-900">
          {item.waiting}<span className="sr-only"> waiting</span>
        </span>
      ) : null}
    </Link>
  );
}

/** Below the sidebar's width the same menu opens from a bar at the top. */
function TopBar(menu: Omit<WorkspaceShellProps, "children">) {
  const { pathname, search } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [pathname, search]);
  const waiting = menu.groups.some((group) => group.items.some((item) => item.waiting));

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200 bg-white px-4 py-2 lg:hidden print:hidden">
      <div className="flex items-center justify-between gap-3">
        <Brand area={menu.area} home={menu.home} />
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className={`flex min-h-11 items-center gap-2 rounded-xl px-3 text-sm font-semibold text-slate-700 hover:bg-slate-100 ${focusRing}`}
        >
          {open ? <X className="h-5 w-5" aria-hidden="true" /> : <Menu className="h-5 w-5" aria-hidden="true" />}
          Menu
          {waiting && !open ? <span className="h-2 w-2 rounded-full bg-amber-500"><span className="sr-only">Something is waiting</span></span> : null}
        </button>
      </div>
      {open ? <div className="max-h-[calc(100vh-4rem)] overflow-y-auto pb-4"><MenuContent {...menu} /></div> : null}
    </header>
  );
}
