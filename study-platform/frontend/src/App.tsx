import { useEffect, useState } from "react";
import { Lang, LangContext, api, Content } from "./lib";
import Participant from "./Participant";
import Admin from "./Admin";
import Expert from "./Expert";
import { Spinner } from "./ui";

export default function App() {
  const isAdmin = window.location.pathname.startsWith("/admin");
  const isExpert = window.location.pathname.startsWith("/expert");
  const [lang, setLangState] = useState<Lang>(
    () => (localStorage.getItem("sp_lang") as Lang) || "ko"
  );
  const setLang = (l: Lang) => {
    setLangState(l);
    localStorage.setItem("sp_lang", l);
  };

  const [content, setContent] = useState<Content | null>(null);
  const [err, setErr] = useState(false);

  useEffect(() => {
    if (isAdmin || isExpert) return;
    api("/api/content")
      .then(setContent)
      .catch(() => setErr(true));
  }, [isAdmin, isExpert]);

  if (isAdmin) return <Admin />;
  if (isExpert) return <Expert />;

  return (
    <LangContext.Provider value={{ lang, setLang }}>
      {err ? (
        <div className="mx-auto max-w-md p-8 text-center text-slate-500">
          연결에 문제가 있어요. 잠시 후 다시 열어 주세요.
          <br />
          Connection problem. Please try again later.
        </div>
      ) : content ? (
        <Participant content={content} />
      ) : (
        <Spinner />
      )}
    </LangContext.Provider>
  );
}
