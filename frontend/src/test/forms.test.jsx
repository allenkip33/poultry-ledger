import { beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { queue } from "../api.js";
import { SaleForm, StockForm } from "../pages/Record.jsx";
import { BATCH, mockFetch, renderAt, signIn, USERS } from "./helpers.jsx";

beforeEach(() => signIn(USERS.attendant));

describe("stock event form (spec 4.3)", () => {
  it("needs a cause, labels the save, and sends the death", async () => {
    const calls = mockFetch({
      "GET /api/batches?include_closed=0": [BATCH],
      "POST /api/batches/2026-B07/stock": ({ body }) => [201, { entry: { id: 9 }, warnings: [], alive: 108 - body.count, status: "saved" }],
    });
    const user = userEvent.setup();
    renderAt(<StockForm />);
    const save = await screen.findByRole("button", { name: "Save 1 death" });
    expect(save).toBeDisabled();                         // cause is required for a death
    await user.click(screen.getByRole("button", { name: "Disease" }));
    expect(save).toBeEnabled();
    await user.click(save);
    await waitFor(() => expect(document.querySelector(".balance").textContent).toContain("alive: 107"));
    const post = calls.find(c => c.method === "POST");
    expect(post.body).toMatchObject({ event_type: "death", count: 1, cause: "disease" });
    expect(post.body.client_uuid).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("sick (recovered) is a health event that does not reduce alive", async () => {
    const calls = mockFetch({
      "GET /api/batches?include_closed=0": [BATCH],
      "POST /api/batches/2026-B07/stock": [201, { entry: {}, warnings: [], alive: 108 }],
    });
    const user = userEvent.setup();
    renderAt(<StockForm />);
    await user.click(await screen.findByRole("button", { name: "Sick (recovered)" }));
    await user.click(screen.getByRole("button", { name: "Save 1 health event" }));
    await waitFor(() => expect(calls.some(c => c.method === "POST")).toBe(true));
    expect(calls.find(c => c.method === "POST").body.event_type).toBe("sick_recovered");
  });

  it("disables save when the count exceeds alive birds", async () => {
    mockFetch({ "GET /api/batches?include_closed=0": [BATCH] });
    const user = userEvent.setup();
    renderAt(<StockForm />);
    await user.click(await screen.findByRole("button", { name: "Disease" }));
    const count = screen.getByRole("spinbutton", { name: "Count" });
    await user.clear(count); await user.type(count, "109");
    expect(screen.getByRole("button", { name: /^Save 109/ })).toBeDisabled();
    expect(document.querySelector(".balance").textContent).toContain("Only 108 birds are alive");
  });

  it("queues the entry offline with offline:true so the server keeps conflicts", async () => {
    mockFetch({ "GET /api/batches?include_closed=0": [BATCH] });
    Object.defineProperty(navigator, "onLine", { configurable: true, get: () => false });
    const user = userEvent.setup();
    renderAt(<StockForm />);
    await user.click(await screen.findByRole("button", { name: "Accident" }));
    await user.click(screen.getByRole("button", { name: "Save 1 death" }));
    await screen.findByText(/saved on this phone/);
    const [item] = queue.all();
    expect(item).toMatchObject({ state: "waiting", url: "/api/batches/2026-B07/stock" });
    expect(item.body).toMatchObject({ offline: true, event_type: "death", cause: "accident" });
    // The balance chip already counts the waiting entry.
    expect(document.querySelector(".balance").textContent).toContain("alive: 107");
    Object.defineProperty(navigator, "onLine", { configurable: true, get: () => true });
  });
});

describe("sale form (spec 4.5)", () => {
  it("pre-fills the target price and blocks fractional birds", async () => {
    mockFetch({ "GET /api/batches?include_closed=0": [BATCH], "GET /api/buyers": [] });
    const user = userEvent.setup();
    renderAt(<SaleForm />);
    const price = await screen.findByLabelText(/Price per bird/);
    expect(price).toHaveValue(400);
    await user.click(screen.getByRole("button", { name: "Amount paid" }));
    await user.type(screen.getByLabelText(/Total amount/), "20000");
    await user.clear(price); await user.type(price, "350");
    expect(screen.getByText("This calculation gives 57.14 birds. Check the amount or the price per bird.")).toBeTruthy();
  });
});
