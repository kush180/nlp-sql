import React, { useEffect, useRef, useState } from "react";
import { ArrowUp, Database, MessageSquarePlus, Sparkles, User, Zap } from "lucide-react";
import { api } from "../api.js";
import ResultView from "../components/ResultView.jsx";
import { Button, Chip, Empty, PageHeader, Spinner } from "../components/ui.jsx";

export default function Analyst({ state, onState, refresh, toast, chat, setChat, pending, clearPending }) {
  const [text, setText] = useState("");
  const [suggestions, setSuggestions] = useState([]);
  const busy = chat.some((m) => m.pending);
  const bottom = useRef(null);
  const input = useRef(null);
  const hasData = state.tables.length > 0;

  useEffect(() => {
    if (hasData) api.suggestions().then(setSuggestions).catch(() => setSuggestions([]));
  }, [hasData, state.data_version]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat.length, chat[chat.length - 1]?.pending]);

  const send = async (question) => {
    question = question.trim();
    if (!question || busy) return;
    setText("");
    const local = Math.random().toString(36).slice(2);
    const context = chat.filter((m) => m.answer?.ok).map((m) => m.answer.id);
    setChat((c) => [...c, { local, question, pending: true }]);
    try {
      const answer = await api.ask(question, context);
      setChat((c) => c.map((m) => (m.local === local ? { ...m, pending: false, answer } : m)));
    } catch (e) {
      setChat((c) => c.map((m) => (m.local === local ? { ...m, pending: false, failure: e.message } : m)));
    }
    refresh();
  };

  const handled = useRef(null);
  useEffect(() => {
    if (pending && hasData && handled.current !== pending) {
      handled.current = pending; // StrictMode runs effects twice in development
      clearPending();
      send(pending);
    }
  }, [pending, hasData]); // eslint-disable-line react-hooks/exhaustive-deps

  const update = (local) => (answer) => setChat((c) => c.map((m) => (m.local === local ? { ...m, answer } : m)));

  return (
    <div className="page analyst">
      <PageHeader
        eyebrow="Ask in plain English" title="AI Analyst" subtitle="Ask a question. Get SQL, results, a chart and insights."
        actions={chat.length > 0 && <Button icon={MessageSquarePlus} onClick={() => setChat([])} disabled={busy}>New chat</Button>}
      />

      {!hasData ? (
        <Empty icon={Sparkles} title="Load data to start asking" text="Upload a dataset in the sidebar or load the sample dataset.">
          <Button variant="primary" icon={Database} onClick={() => api.sample().then(onState).catch((e) => toast(e.message, "err"))}>
            Load sample dataset
          </Button>
        </Empty>
      ) : (
        <>
          {chat.length === 0 && (
            <div className="welcome">
              <div className="welcome-orb"><Sparkles size={26} /></div>
              <div className="welcome-title">What would you like to know?</div>
              <div className="chips center">
                <span className="muted small">Tables:</span>
                {state.tables.map((t) => <Chip key={t.name} kind="cyan">{t.name}</Chip>)}
              </div>
              <div className="suggestions">
                {suggestions.map((q) => (
                  <button key={q} className="suggestion" onClick={() => send(q)}>
                    <Zap size={15} /> <span>{q}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="chat">
            {chat.map((m) => (
              <div key={m.local} className="turn">
                <div className="msg user">
                  <div className="avatar user"><User size={16} /></div>
                  <div className="bubble">{m.question}</div>
                </div>
                <div className="msg assistant">
                  <div className="avatar ai"><Sparkles size={16} /></div>
                  <div className="answer-card">
                    {m.pending && (
                      <div className="thinking"><Spinner /> Writing SQL, running it and reading the results…</div>
                    )}
                    {m.failure && <div className="alert">{m.failure}</div>}
                    {m.answer && <ResultView answer={m.answer} onUpdate={update(m.local)} />}
                  </div>
                </div>
              </div>
            ))}
            <div ref={bottom} />
          </div>

          <form className="composer" onSubmit={(e) => { e.preventDefault(); send(text); }}>
            <textarea
              ref={input} rows={1} value={text} disabled={busy}
              placeholder="Ask about your data, e.g. “Share of each pizza type sold as a pie chart”"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}
            />
            <button className="send" type="submit" disabled={busy || !text.trim()} aria-label="Send">
              {busy ? <Spinner /> : <ArrowUp size={18} />}
            </button>
          </form>
        </>
      )}
    </div>
  );
}
