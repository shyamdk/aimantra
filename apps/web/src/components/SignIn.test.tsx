import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SignIn } from "./SignIn";

const params = vi.hoisted(() => ({ value: new URLSearchParams() }));
vi.mock("next/navigation", () => ({ useSearchParams: () => params.value }));

afterEach(cleanup);

describe("SignIn", () => {
  it("starts Google sign-in and keeps where the person was going", () => {
    params.value = new URLSearchParams({ next: "/videos?id=1" });
    render(<SignIn appName="AI Mantra" />);
    const link = screen.getByRole("link", { name: "Continue with Google" });
    expect(link.getAttribute("href")).toBe("/api/auth/google/start?next=%2Fvideos%3Fid%3D1");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("explains a refusal", () => {
    params.value = new URLSearchParams({ error: "not_invited" });
    render(<SignIn appName="AI Mantra" />);
    expect(screen.getByRole("alert").textContent).toContain("hasn't been invited");
  });

  it("has a fallback for unknown errors", () => {
    params.value = new URLSearchParams({ error: "weird" });
    render(<SignIn appName="AI Mantra" />);
    expect(screen.getByRole("alert").textContent).toContain("Sign-in failed");
  });
});
