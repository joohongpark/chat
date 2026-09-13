import { createContext, useContext } from "react";

// ---------- 이중 언어 ----------
export type Lang = "ko" | "en";
export type BiText = { ko: string; en: string };

export const LangContext = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({
  lang: "ko",
  setLang: () => {},
});

export function useLang() {
  return useContext(LangContext);
}

/** 이중 언어 텍스트에서 현재 언어를 고른다. */
export function useT() {
  const { lang } = useLang();
  return (t: BiText | undefined | null) => (t ? t[lang] : "");
}

// ---------- API ----------
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getToken(): string | null {
  return localStorage.getItem("sp_token");
}

export function setToken(t: string | null) {
  if (t) localStorage.setItem("sp_token", t);
  else localStorage.removeItem("sp_token");
}

export async function api(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {},
  admin = false,
): Promise<any> {
  const { timeoutMs, ...rest } = options;
  const token = admin ? sessionStorage.getItem("sp_admin_token") : getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  // 타임아웃: 서버·터널이 응답 없이 매달릴 때 요청을 끊는다 (status 0으로 구분)
  const ctrl = timeoutMs ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  let res: Response;
  try {
    res = await fetch(path, { ...rest, headers, signal: ctrl?.signal });
  } catch (e: any) {
    throw new ApiError(0, e?.name === "AbortError" ? "요청 시간이 초과되었습니다." : "네트워크 오류가 발생했습니다.");
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = `오류가 발생했습니다 (${res.status})`;
    try {
      const j = await res.json();
      if (j.detail) detail = typeof j.detail === "string" ? j.detail
        : (j.detail.message ?? JSON.stringify(j.detail));
    } catch {}
    throw new ApiError(res.status, detail);
  }
  return res.json();
}

export const post = (path: string, body: any, admin = false, timeoutMs?: number) =>
  api(path, { method: "POST", body: JSON.stringify(body), timeoutMs }, admin);

// ---------- 타입 ----------
export interface State {
  step: string;
  phone_tail: string;
  lang: Lang;
  sessions_done: number;
  session_count: number;
  next_session_no: number | null;
  next_topic: BiText | null;
  in_progress_session_id: string | null;
  next_open_at: string | null;
  post_deadline: string | null;
  post_deadline_passed: boolean;
  pre_done: boolean;
  post_done: boolean;
  session_dates: string[];
  draft_min_chars: number;
  draft_max_chars: number;
  feedback_budget_secs?: number;
}

export interface Content {
  recruitment_open?: boolean;
  consent: any;
  survey: any;
  topics: any[];
}

/** 입력 중 자동 대시: 한국 휴대폰(01x)은 3-4-4, 그 외(외국 번호 등)는 숫자만. */
export function formatPhone(raw: string): string {
  const d = raw.replace(/\D/g, "");
  if (!d.startsWith("01")) return d.slice(0, 15);
  const k = d.slice(0, 11);
  if (k.length <= 3) return k;
  if (k.length <= 7) return `${k.slice(0, 3)}-${k.slice(3)}`;
  return `${k.slice(0, 3)}-${k.slice(3, 7)}-${k.slice(7)}`;
}
