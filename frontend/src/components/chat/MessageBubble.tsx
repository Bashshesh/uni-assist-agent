import { Bot, User } from "lucide-react";
import type { Message } from "@/types/chat";

type Props = {
  message: Message;
};

const styles = {
  user: {
    wrapper: "flex-row-reverse",
    bubble: "bg-brand-600 text-white border border-slate-800",
    avatar: "bg-slate-700",
  },
  assistant: {
    wrapper: "",
    bubble: "bg-slate-800 text-slate-100",
    avatar: "bg-brand-700",
  },
};

export function MessageBubble({ message }: Props) {
  const s = styles[message.role]; // выбираем нужный стиль по роли

  return (
    <div className={`flex gap-3 ${s.wrapper}`}>
      <div className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${s.avatar}`}>
        {message.role === "assistant"
          ? <Bot className="w-4 h-4 text-white" />
          : <User className="w-4 h-4 text-white" />}
      </div>

      <div className={`max-w-[75%] px-4 py-3 rounded-2xl text-sm leading-relaxed ${s.bubble}`}>
        <div className="whitespace-pre-wrap break-words">{message.content}</div>
        {message.mode === "general" && (
          <p className="mt-2 text-xs text-amber-200">База пуста · Ответ без проверки по документам</p>
        )}
        {message.sources?.length ? (
          <section className="mt-3 space-y-2 border-t border-slate-600 pt-3">
            <h3 className="text-xs font-semibold text-slate-300">Источники</h3>
            {message.sources.map((source) => (
              <details key={source.id} className="rounded-lg bg-slate-900/60 p-2 text-xs">
                <summary className="cursor-pointer break-words">
                  [{source.id}] {source.title} · стр. {source.page}
                </summary>
                <blockquote className="my-2 break-words text-slate-300">{source.excerpt}</blockquote>
                {/^https?:\/\//i.test(source.url) && (
                  <a className="text-sky-300 underline" target="_blank" rel="noopener noreferrer"
                    href={source.url.split("#")[0] + "#page=" + source.page}>
                    Открыть оригинал ↗
                  </a>
                )}
              </details>
            ))}
          </section>
        ) : null}
      </div>
    </div>
  );
}