import React, { useCallback, useEffect, useRef, useState } from "react";
import { CircleCheck, CircleAlert, Info } from "lucide-react";
import { api } from "./api.js";
import Sidebar, { PAGES } from "./components/Sidebar.jsx";
import { Spinner } from "./components/ui.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Explorer from "./pages/Explorer.jsx";
import Analyst from "./pages/Analyst.jsx";
import QueryHistory from "./pages/QueryHistory.jsx";

const pageFromHash = () => {
  const id = window.location.hash.replace("#/", "");
  return PAGES.some(([p]) => p === id) ? id : "dashboard";
};

export default function App() {
  const [page, setPageState] = useState(pageFromHash);
  const [state, setState] = useState(null);
  const [error, setError] = useState("");
  const [chat, setChat] = useState([]); // AI Analyst conversation: [{id, question, pending, answer}]
  const [pending, setPending] = useState(null); // question queued from another page
  const [toasts, setToasts] = useState([]);
  const dataVersion = useRef(null);
  const chatRef = useRef(chat);
  chatRef.current = chat;

  const toast = useCallback((text, kind = "info") => {
    const id = Math.random();
    setToasts((t) => [...t, { id, text, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  }, []);

  const setPage = (p) => {
    window.location.hash = `#/${p}`;
    setPageState(p);
  };
  useEffect(() => {
    const onHash = () => setPageState(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // Any change to the datasets starts a fresh chat; Query History keeps everything.
  const onState = useCallback(
    (s) => {
      if (dataVersion.current !== null && s.data_version !== dataVersion.current) {
        if (chatRef.current.length) toast("Datasets changed, so the AI Analyst chat was cleared. Past queries stay in Query History.");
        setChat([]);
      }
      dataVersion.current = s.data_version;
      setState(s);
    },
    [toast]
  );
  const refresh = useCallback(() => api.state().then(onState).catch((e) => setError(e.message)), [onState]);
  useEffect(() => {
    refresh();
  }, [refresh]);

  const ask = (question) => {
    setPending(question);
    setPage("analyst");
  };

  if (!state) {
    return (
      <div className="boot">
        {error ? (
          <div className="alert">Can't reach the server: {error}. Is <code>python server.py</code> running?</div>
        ) : (
          <Spinner size={28} />
        )}
      </div>
    );
  }

  const props = { state, onState, refresh, toast, setPage, ask };
  return (
    <div className="app">
      <Sidebar page={page} setPage={setPage} state={state} onState={onState} toast={toast} />
      <main className="main">
        {page === "dashboard" && <Dashboard {...props} />}
        {page === "explorer" && <Explorer {...props} />}
        {page === "analyst" && <Analyst {...props} chat={chat} setChat={setChat} pending={pending} clearPending={() => setPending(null)} />}
        {page === "history" && <QueryHistory {...props} />}
      </main>
      <div className="toasts">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            {t.kind === "ok" ? <CircleCheck size={16} /> : t.kind === "err" ? <CircleAlert size={16} /> : <Info size={16} />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
