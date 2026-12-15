// Thin wrapper around the FastAPI backend. Errors throw with the server's message.
async function request(method, path, body) {
  const opts = { method, headers: {} };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(`/api${path}`, opts);
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* empty body */
  }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
  return data;
}

const enc = encodeURIComponent;

export const api = {
  state: () => request("GET", "/state"),
  models: () => request("GET", "/models"),
  settings: (s) => request("PUT", "/settings", s),
  upload: (files) => {
    const fd = new FormData();
    [...files].forEach((f) => fd.append("files", f));
    return request("POST", "/files", fd);
  },
  sample: () => request("POST", "/sample"),
  removeFile: (id) => request("DELETE", `/files/${enc(id)}`),
  clearData: () => request("DELETE", "/data"),
  profile: (t) => request("GET", `/tables/${enc(t)}/profile`),
  preview: (t, n) => request("GET", `/tables/${enc(t)}/preview?n=${n}`),
  column: (t, c) => request("GET", `/tables/${enc(t)}/columns/${enc(c)}`),
  suggestions: () => request("GET", "/suggestions"),
  ask: (question, context) => request("POST", "/ask", { question, context }),
  rerun: (id, sql) => request("POST", `/answers/${enc(id)}/sql`, { sql }),
  rechart: (id, spec) => request("POST", `/answers/${enc(id)}/chart`, spec),
  chartTypes: () => request("GET", "/chart-types"),
  history: () => request("GET", "/history"),
  clearHistory: () => request("DELETE", "/history"),
};
