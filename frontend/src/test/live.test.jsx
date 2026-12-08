// Integration run of the real app against a running backend with the demo farm:
//   flask --app wsgi seed-demo && flask --app wsgi run --port 5077
//   E2E_BASE=http://localhost:5077 npx vitest run src/test/live.test.jsx
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App.jsx";
import { login, session } from "../api.js";

const BASE = process.env.E2E_BASE;
const realFetch = globalThis.fetch;
const errors = [];

async function visit(hash) {
  await act(async () => {
    window.location.hash = hash;
    await new Promise(r => setTimeout(r, 60));   // let the router react to hashchange
  });
  await waitFor(() => {
    const view = document.getElementById("view");
    expect(view.textContent).not.toMatch(/Loading…|Finding open sales/);
  }, { timeout: 5000 });
  const err = document.querySelector(".form-error");
  if (err) errors.push(`${hash}: ${err.textContent}`);
  return document.getElementById("view").textContent;
}

async function as(phone) {
  localStorage.clear();
  await act(async () => { await login(phone, "changeme123"); });
  await screen.findByRole("navigation");
}

describe.skipIf(!BASE)("live app against the demo farm", () => {
  beforeAll(() => {
    globalThis.fetch = (url, opts) => realFetch(url.startsWith("/") ? BASE + url : url, opts);
    vi.spyOn(console, "error").mockImplementation((...a) => {
      const text = a.join(" ");
      if (!text.includes("not wrapped in act")) errors.push("console.error: " + text.slice(0, 300));   // async-fetch noise in tests
    });
  });
  beforeEach(() => { errors.length = 0; });
  afterAll(() => { globalThis.fetch = realFetch; session.clear(); });

  it("owner sees every screen with money", async () => {
    render(<App />);
    await as("0700000001");
    let t = await visit("#/home");
    expect(t).toContain("Realized profit");
    expect(t).toContain("Needs attention");
    expect(document.querySelectorAll(".heat .cell")).toHaveLength(56);
    expect(document.querySelectorAll(".bars path.bar").length).toBeGreaterThan(0);

    t = await visit("#/batches/2026-B07");
    expect(t).toContain("108 × KES 400 = KES 43,200");
    t = await visit("#/attention");
    for (const s of ["Confirm 7 stolen birds have a report", "Feed entry, KES 3,450", "appears twice", "Unpaid 48h+"]) expect(t).toContain(s);

    for (const h of ["#/batches", "#/entries?batch=2026-B07&kind=dead", "#/entries?batch=2026-B07&kind=received",
      "#/entries?batch=2026-B07&kind=costs", "#/entries?batch=2026-B07&kind=open", "#/cash", "#/cash?tab=receivables",
      "#/cash/match/10", "#/reports", "#/reports?tab=pnl", "#/reports?tab=losses", "#/reports?tab=cashflow",
      "#/settings", "#/record", "#/record/feed", "#/record/expense", "#/record/headcount", "#/record/sale",
      "#/record/payment", "#/sync", "#/batches/new"]) {
      expect((await visit(h)).length, h).toBeGreaterThan(40);
    }
    expect(errors).toEqual([]);
  });

  it("records an M-Pesa payment and matches it to the open sale (spec 4.6)", async () => {
    const user = userEvent.setup();
    render(<App />);
    await as("0700000001");
    await visit("#/record/payment");
    await user.type(screen.getByLabelText("M-Pesa code"), "TST1234567");
    await user.type(screen.getByLabelText("Amount (KES)"), "5250");
    const box = await screen.findByRole("checkbox", { name: /Use sale to Buyer 8/ }, { timeout: 4000 });
    expect(screen.getByText("Same amount")).toBeTruthy();       // exact amount ranked first
    await user.click(box);
    expect(screen.getByText("Fully matched")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Match to sale" }));
    await screen.findByText(/Payment TST1234567 saved/);
    expect(document.querySelector(".form-warn.good").textContent).toContain("Matched");
    expect(errors).toEqual([]);
  });

  it("attendant never sees money", async () => {
    render(<App />);
    await as("0700000002");
    const nav = [...document.querySelectorAll(".nav a")].map(a => a.textContent);
    expect(nav.join(" ")).not.toMatch(/Cash|Reports/);
    for (const h of ["#/home", "#/batches/2026-B07", "#/attention", "#/record/stock"]) {
      expect(await visit(h), h).not.toMatch(/KES|Unpaid/);
    }
    await visit("#/cash");                      // guarded route sends them home
    expect(window.location.hash).toBe("#/home");
    expect(errors).toEqual([]);
  });

  it("accountant reads but cannot record", async () => {
    render(<App />);
    await as("0700000003");
    const nav = [...document.querySelectorAll(".nav a")].map(a => a.textContent);
    expect(nav.join(" ")).not.toContain("Record");
    expect(await visit("#/reports?tab=pnl")).toContain("Realized profit");
    expect(errors).toEqual([]);
  });
});
