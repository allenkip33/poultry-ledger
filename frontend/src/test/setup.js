import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => { cleanup(); localStorage.clear(); });
import "@testing-library/jest-dom/vitest";

// jsdom does not implement these browser APIs.
window.scrollTo = () => {};
