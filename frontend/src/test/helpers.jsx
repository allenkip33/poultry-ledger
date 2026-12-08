import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AskProvider, ToastProvider } from "../components/Dialogs.jsx";

export const USERS = {
  owner: { id: 1, name: "Owner", phone: "0700000001", role: "owner", sees_money: true, can_write: true },
  attendant: { id: 2, name: "Attendant", phone: "0700000002", role: "attendant", sees_money: false, can_write: true },
};

export function signIn(user) {
  localStorage.setItem("pl.token", "t");
  localStorage.setItem("pl.user", JSON.stringify(user));
}

export function renderAt(ui, path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ToastProvider><AskProvider>{ui}</AskProvider></ToastProvider>
    </MemoryRouter>,
  );
}

/** fetch mock: routes is { "METHOD /path": body | (req) => body }; records calls. */
export function mockFetch(routes) {
  const calls = [];
  globalThis.fetch = async (url, opts = {}) => {
    const method = opts.method || "GET";
    const path = url.split("?")[0];
    const body = opts.body ? JSON.parse(opts.body) : undefined;
    calls.push({ method, url, body });
    const handler = routes[`${method} ${url}`] ?? routes[`${method} ${path}`];
    if (handler === undefined) return new Response(JSON.stringify({ error: `no mock for ${method} ${url}` }), { status: 404, headers: { "content-type": "application/json" } });
    const [status, data] = typeof handler === "function" ? handler({ body }) : [200, handler];
    return new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });
  };
  return calls;
}

export const BATCH = {
  code: "2026-B07", status: "open", target_price_per_bird: "400.00",
  stock: { received: 306, alive: 108, dead: 21, stolen: 7, sold: 170, culled: 0, transferred_out: 0, gap: 0 },
};
