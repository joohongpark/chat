import { useState } from "react";
import { post, useLang, useT, State, Content, formatPhone } from "./lib";
import { Button, Card, CheckRow, ChoiceRow, ErrorNote } from "./ui";

export default function Consent({
  content, onRegistered, onBack,
}: {
  content: Content;
  onRegistered: (token: string, state: State) => void;
  onBack: () => void;
}) {
  const { lang } = useLang();
  const t = useT();
  const c = content.consent;
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [phone, setPhone] = useState("");
  const [privacy, setPrivacy] = useState<null | boolean>(null);
  const [agree, setAgree] = useState<null | boolean>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [declined, setDeclined] = useState(false);

  const allChecked = c.confirm_items.every((i: any) => checks[i.id]);
  const ready = allChecked && privacy === true && agree === true;
  const phoneOk = /^010\d{8}$/.test(phone.replace(/\D/g, ""));
  const anyDeclined = privacy === false || agree === false;

  const submit = async () => {
    setErr("");
    setBusy(true);
    try {
      const answers: Record<string, boolean> = { privacy: true, agree: true };
      c.confirm_items.forEach((i: any) => (answers[i.id] = true));
      const r = await post("/api/register", { phone, consent_answers: answers, lang });
      onRegistered(r.token, r.state);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (declined) {
    return (
      <Card className="p-8 text-center">
        <div className="text-3xl">🙏</div>
        <h2 className="mt-3 text-lg font-bold">
          {t({ ko: "알겠습니다", en: "We understand" })}
        </h2>
        <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
          {t({
            ko: "동의하지 않으면 연구에 참여할 수 없어요. 시간을 내 주셔서 감사합니다. 마음이 바뀌면 언제든지 다시 시작할 수 있어요.",
            en: "You cannot participate without consent. Thank you for your time. You can start again anytime if you change your mind.",
          })}
        </p>
        <div className="mt-5">
          <Button variant="secondary" onClick={onBack}>
            {t({ ko: "처음으로", en: "Back to start" })}
          </Button>
        </div>
      </Card>
    );
  }

  const yesNo = (value: null | boolean, setValue: (v: boolean) => void) => (
    <div className="grid grid-cols-2 gap-2">
      <ChoiceRow selected={value === true} onSelect={() => setValue(true)}>
        {t({ ko: "동의합니다", en: "I agree" })}
      </ChoiceRow>
      <ChoiceRow selected={value === false} onSelect={() => setValue(false)}>
        {t({ ko: "동의하지 않습니다", en: "I do not agree" })}
      </ChoiceRow>
    </div>
  );

  return (
    <div className="space-y-4">
      {/* 설명서 본문 */}
      <Card className="p-5">
        <h1 className="text-lg font-bold leading-snug">{t(c.title)}</h1>
        <div className="mt-3 space-y-1 rounded-xl bg-stone-50 p-3 text-[13px] leading-relaxed text-stone-600">
          {c.header.map((h: any, i: number) => (
            <p key={i}>{t(h)}</p>
          ))}
        </div>
        <p className="mt-4 text-[15px] leading-relaxed text-stone-700">{t(c.intro)}</p>
        {c.sections.map((s: any, i: number) => (
          <section key={i} className="mt-5">
            <h2 className="font-bold text-stone-900">{t(s.heading)}</h2>
            <p className="mt-1.5 whitespace-pre-line text-[15px] leading-relaxed text-stone-700">
              {t(s.body)}
            </p>
          </section>
        ))}
      </Card>

      {/* 개인정보 */}
      <Card className="p-5">
        <h2 className="font-bold">{t(c.privacy.title)}</h2>
        <p className="mt-1.5 text-[15px] leading-relaxed text-stone-700">{t(c.privacy.intro)}</p>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[420px] text-[13px]">
            <thead>
              <tr className="bg-stone-100 text-left text-stone-600">
                <th className="rounded-l-lg p-2.5">{t({ ko: "수집 항목", en: "Items" })}</th>
                <th className="p-2.5">{t({ ko: "수집 및 이용 목적", en: "Purpose" })}</th>
                <th className="rounded-r-lg p-2.5">{t({ ko: "보유 및 이용 기간", en: "Retention" })}</th>
              </tr>
            </thead>
            <tbody>
              {c.privacy.table.map((r: any, i: number) => (
                <tr key={i} className="border-b border-stone-100">
                  <td className="p-2.5 align-top">{t(r.items)}</td>
                  <td className="p-2.5 align-top">{t(r.purpose)}</td>
                  <td className="p-2.5 align-top">{t(r.retention)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 whitespace-pre-line text-[13px] leading-relaxed text-stone-500">
          {t(c.privacy.notes)}
        </p>
        <p className="mt-4 text-[15px] font-semibold">{t(c.privacy.question)}</p>
        <div className="mt-2">{yesNo(privacy, setPrivacy)}</div>
      </Card>

      {/* 동의 확인 */}
      <Card className="p-5">
        <h2 className="font-bold">{t(c.confirm_heading)}</h2>
        <p className="mt-1 text-sm text-stone-500">
          {t({
            ko: "아래 내용을 하나씩 읽고 확인해 주세요.",
            en: "Please read and confirm each statement below.",
          })}
        </p>
        <div className="mt-3 space-y-2">
          {c.confirm_items.map((item: any) => (
            <CheckRow key={item.id} checked={!!checks[item.id]}
              onChange={(v) => setChecks((prev) => ({ ...prev, [item.id]: v }))}>
              {t(item)}
            </CheckRow>
          ))}
        </div>
        <p className="mt-5 text-[15px] font-semibold">{t(c.final_question)}</p>
        <div className="mt-2">{yesNo(agree, setAgree)}</div>

        {ready && (
          <div className="mt-5">
            <p className="text-[15px] font-semibold">
              {t({
                ko: "참여 확인과 사례 지급을 위한 휴대폰 번호를 입력해 주세요.",
                en: "Please enter your phone number for participation tracking and the reward.",
              })}
            </p>
            <p className="mt-1 text-sm text-stone-500">
              {t({
                ko: "사례(문자 기프티콘) 발송을 위해 010으로 시작하는 한국 휴대폰 번호만 사용할 수 있어요. 한국 휴대폰 번호가 없으면 참여할 수 없습니다.",
                en: "Only Korean mobile numbers starting with 010 can be used, because the reward is sent as a text-message gift voucher. You cannot participate without a Korean mobile number.",
              })}
            </p>
            <p className="mt-1 text-sm font-semibold text-crimson-600">
              {t({
                ko: "사례가 이 번호로 문자 발송되니, 번호를 정확하게 입력했는지 다시 한 번 확인해 주세요.",
                en: "The reward will be sent by text message to this number, so please double-check that you have entered it correctly.",
              })}
            </p>
            <input
              type="tel"
              inputMode="tel"
              value={phone}
              onChange={(e) => setPhone(formatPhone(e.target.value))}
              placeholder="010-1234-5678"
              className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-lg tracking-wide focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
            />
          </div>
        )}

        <div className="mt-6 space-y-3">
          {err && <ErrorNote msg={err} />}
          {anyDeclined ? (
            <Button full variant="secondary" onClick={() => setDeclined(true)}>
              {t({ ko: "확인", en: "OK" })}
            </Button>
          ) : (
            <Button full disabled={!ready || !phoneOk || busy} onClick={submit}>
              {busy
                ? t({ ko: "저장 중…", en: "Saving…" })
                : t({ ko: "동의하고 시작하기", en: "Agree and continue" })}
            </Button>
          )}
          {(!ready || !phoneOk) && !anyDeclined && (
            <p className="text-center text-xs text-stone-400">
              {t({
                ko: "모든 항목을 확인하고 동의한 뒤, 전화번호를 입력하면 시작할 수 있어요.",
                en: "Confirm all items, select agree, and enter your phone number to continue.",
              })}
            </p>
          )}
        </div>
      </Card>
    </div>
  );
}
