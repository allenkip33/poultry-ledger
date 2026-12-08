import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { kes, pct } from "../format.js";
import { BalanceChip, birdsFromAmount } from "../pages/Record.jsx";

describe("formatting", () => {
  it("shows KES with thousands separators and a true minus", () => {
    expect(kes("62750.00")).toBe("KES 62,750");
    expect(kes(-62785)).toBe("−KES 62,785");
    expect(kes("7000.50")).toBe("KES 7,000.5");
    expect(pct(3.0)).toBe("3%");
  });
});

describe("spec 6 validation, client side", () => {
  it("blocks a fractional bird count with the spec message", () => {
    expect(birdsFromAmount("20000", "350").error)
      .toBe("This calculation gives 57.14 birds. Check the amount or the price per bird.");
    expect(birdsFromAmount("20000", "400")).toEqual({ n: 50 });
  });

  it("balance chip turns red with the limit message when the count exceeds alive", () => {
    const { container, rerender } = render(<BalanceChip code="B07" alive={108} count={1} removes />);
    expect(container.textContent).toContain("→ 107 after this");
    rerender(<BalanceChip code="B07" alive={108} count={109} removes />);
    expect(container.firstChild.className).toContain("bad");
    expect(screen.getByRole("status").textContent).toContain("Only 108 birds are alive in B07. Enter 108 or fewer.");
  });
});
