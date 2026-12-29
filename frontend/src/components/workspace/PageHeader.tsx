import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";

export type Crumb = { label: string; to?: string };

/** Title block at the top of each page, with optional breadcrumbs and actions. */
export function PageHeader({ title, subtitle, crumbs, actions }: {
  title: ReactNode;
  subtitle?: ReactNode;
  crumbs?: Crumb[];
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4 print:hidden">
      <div className="min-w-0">
        {crumbs?.length ? (
          <nav aria-label="Breadcrumb">
            <ol className="mb-2 flex flex-wrap items-center gap-1 text-sm text-slate-600">
              {crumbs.map((crumb, index) => (
                <li key={`${crumb.label}-${index}`} className="flex items-center gap-1">
                  {index > 0 ? <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" /> : null}
                  {crumb.to
                    ? <Link to={crumb.to} className="font-semibold hover:text-cyan-700 hover:underline">{crumb.label}</Link>
                    : <span aria-current="page">{crumb.label}</span>}
                </li>
              ))}
            </ol>
          </nav>
        ) : null}
        <h1 className="text-2xl font-bold tracking-tight text-slate-950">{title}</h1>
        {subtitle ? <div className="mt-1 max-w-3xl text-sm leading-6 text-slate-600">{subtitle}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}
