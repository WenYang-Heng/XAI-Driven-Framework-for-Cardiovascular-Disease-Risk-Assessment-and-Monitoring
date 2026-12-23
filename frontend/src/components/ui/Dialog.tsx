import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

type DialogProps = {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  /** "right" renders a full-height side drawer. */
  placement?: "center" | "right";
  /** Width of the dialog ("lg" also widens a side drawer). */
  size?: "md" | "lg";
  /** Centre the title on the close button and sit the body closer, for dialogs whose body continues the header. */
  compactHeader?: boolean;
};

/** Modal dialog: traps focus, closes on Escape or backdrop click, and returns focus to the opener. */
export function Dialog({ open, onClose, title, description, children, placement = "center", size = "md", compactHeader = false }: DialogProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    if (!panel) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusables = () => Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE));
    // Prefer the first control in the body (e.g. a form field) over the header's close button.
    (bodyRef.current?.querySelector<HTMLElement>(FOCUSABLE) ?? focusables()[0] ?? panel).focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const items = focusables();
      if (items.length === 0) {
        event.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      opener?.focus();
    };
  }, [open]);

  if (!open) return null;

  const panelClass =
    placement === "right"
      ? `ml-auto flex h-full w-full flex-col overflow-y-auto bg-white p-6 shadow-2xl motion-safe:animate-slide-in-right sm:rounded-[22px] ${
          size === "lg" ? "max-w-2xl" : "max-w-md"
        }`
      : `m-auto max-h-[calc(100dvh-2rem)] w-full overflow-y-auto rounded-[22px] bg-white p-6 shadow-2xl motion-safe:animate-pop-in ${
          size === "lg" ? "max-w-2xl sm:p-8" : "max-w-lg"
        }`;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex bg-slate-950/40 p-0 backdrop-blur-[2px] motion-safe:animate-fade-in sm:p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        tabIndex={-1}
        className={`${panelClass} focus:outline-none ${placement === "center" ? "mx-4 sm:mx-auto" : ""}`}
      >
        <div className={`flex justify-between gap-4 ${compactHeader ? "items-center" : "items-start"}`}>
          <div>
            <h2 id={titleId} className="text-lg font-semibold text-slate-950">
              {title}
            </h2>
            {description ? (
              <p id={descriptionId} className="mt-1 text-sm leading-6 text-slate-500">
                {description}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-950 focus:outline-none focus:ring-4 focus:ring-cyan-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div ref={bodyRef} className={compactHeader ? "mt-2" : "mt-5"}>
          {children}
        </div>
      </div>
    </div>,
    document.body,
  );
}
