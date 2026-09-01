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

export async function api(path: string, options: RequestInit = {}, admin = false): Promise<any> {
  const token = admin ? sessionStorage.getItem("sp_admin_token") : getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let detail = `오류가 발생했습니다 (${res.status})`;
    try {
      const j = await res.json();
      if (j.detail) detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new ApiError(res.status, detail);
  }
  return res.json();
}

export const post = (path: string, body: any, admin = false) =>
  api(path, { method: "POST", body: JSON.stringify(body) }, admin);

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
}

export interface Content {
  consent: any;
  survey: any;
  topics: any[];
}
