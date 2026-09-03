import { ReactNode } from "react";

export function Button({
  children, onClick, disabled, variant = "primary", full, small, type,
}: {
  children: ReactNode; onClick?: () => void; disabled?: boolean;
  variant?: "primary" | "secondary" | "ghost" | "danger"; full?: boolean; small?: boolean;
  type?: "button" | "submit";
}) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition " +
    "focus:outline-none focus-visible:ring-2 focus-visible:ring-crimson-400 " +
    "disabled:opacity-40 disabled:cursor-not-allowed active:scale-[0.98] ";
  const size = small ? "px-3 py-1.5 text-sm " : "px-5 py-3 text-base ";
  const styles = {
    primary: "bg-crimson-600 text-white hover:bg-crimson-700 shadow-sm shadow-crimson-200",
    secondary: "bg-white text-stone-800 border border-stone-300 hover:bg-stone-100",
    ghost: "text-stone-600 hover:bg-stone-100",
    danger: "bg-rose-600 text-white hover:bg-rose-700",
  }[variant];
  return (
    <button type={type ?? "button"} onClick={onClick} disabled={disabled}
      className={base + size + styles + (full ? " w-full" : "")}>
      {children}
    </button>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={"bg-white rounded-2xl border border-stone-200 shadow-sm " + className}>
      {children}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 py-8 text-stone-500">
      <div className="h-5 w-5 animate-spin rounded-full border-2 border-stone-300 border-t-crimson-600" />
      {label && <span className="text-sm">{label}</span>}
    </div>
  );
}

export function CheckRow({
  checked, onChange, children,
}: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode }) {
  return (
    <label className={
      "flex items-start gap-3 rounded-xl border p-3.5 cursor-pointer transition select-none " +
      (checked ? "border-crimson-400 bg-crimson-50/60" : "border-stone-200 bg-white hover:bg-stone-50")
    }>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)}
        className="mt-1 h-5 w-5 shrink-0 accent-crimson-600" />
      <span className="text-[15px] leading-relaxed">{children}</span>
    </label>
  );
}

export function ChoiceRow({
  selected, onSelect, children,
}: { selected: boolean; onSelect: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onSelect}
      className={
        "w-full text-left rounded-xl border px-4 py-3 transition text-[15px] " +
        (selected
          ? "border-crimson-500 bg-crimson-50 font-semibold text-crimson-900"
          : "border-stone-200 bg-white hover:bg-stone-50")
      }>
      {children}
    </button>
  );
}

/** 1~5 리커트 선택 줄 */
export function LikertRow({
  value, onChange, labels,
}: { value: number | null; onChange: (v: number) => void; labels: string[] }) {
  return (
    <div>
      <div className="grid grid-cols-5 gap-1.5">
        {[1, 2, 3, 4, 5].map((v) => (
          <button key={v} type="button" onClick={() => onChange(v)}
            className={
              "rounded-lg py-2.5 text-sm font-semibold transition border " +
              (value === v
                ? "bg-crimson-600 text-white border-crimson-600 shadow-sm"
                : "bg-white text-stone-600 border-stone-200 hover:border-crimson-300")
            }>
            {v}
          </button>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-stone-400">
        <span>{labels[0]}</span>
        <span>{labels[4]}</span>
      </div>
    </div>
  );
}

export function Modal({ children, onClose }: { children: ReactNode; onClose?: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-stone-900/50 p-4"
      onClick={onClose}>
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}>
        {children}
      </div>
    </div>
  );
}

export function StepDots({ total, done, active }: { total: number; done: number; active?: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      {Array.from({ length: total }, (_, i) => (
        <div key={i} className={
          "h-2.5 rounded-full transition-all " +
          (i < done ? "w-6 bg-crimson-600"
            : i === done && active ? "w-6 bg-crimson-300"
            : "w-2.5 bg-stone-200")
        } />
      ))}
    </div>
  );
}

export function ErrorNote({ msg }: { msg: string }) {
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
      {msg}
    </div>
  );
}
