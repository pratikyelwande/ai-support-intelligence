import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { api, login, logout, session, percent, human } from "./api";
import { aggregate } from "./reports";
import { Badge, Failure } from "./ui";

describe("session isolation", () => {
  beforeEach(() => {
    const values = new Map<string, string>();
    vi.stubGlobal("sessionStorage", {
      getItem: (k: string) => values.get(k) ?? null,
      setItem: (k: string, v: string) => values.set(k, v),
      removeItem: (k: string) => values.delete(k),
    });
  });
  afterEach(() => vi.unstubAllGlobals());
  it("rotates only once for two expired requests and clears the session on logout", async () => {
    const send = vi.fn(async (url: string, options: RequestInit) => {
      if (url.endsWith("/login"))
        return Response.json({ access_token: "expired", refresh_token: "old" });
      if (url.endsWith("/refresh"))
        return Response.json({ access_token: "fresh", refresh_token: "next" });
      if (
        (options.headers as Headers).get("Authorization") === "Bearer expired"
      )
        return new Response(null, { status: 401 });
      return Response.json({ ok: true });
    });
    vi.stubGlobal("fetch", send);
    await login("a@example.org", "unused");
    expect(await Promise.all([api("/tickets"), api("/auth/me")])).toEqual([
      { ok: true },
      { ok: true },
    ]);
    expect(
      send.mock.calls.filter(([path]) => path.endsWith("/refresh")),
    ).toHaveLength(1);
    await logout();
    expect(session()).toBe(false);
  });
  it("ends a session if the refresh token has also expired", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          Response.json({ access_token: "expired", refresh_token: "expired" }),
        )
        .mockImplementation(() =>
          Promise.resolve(new Response(null, { status: 401 })),
        ),
    );
    await login("b@example.org", "unused");
    await expect(api("/tickets")).rejects.toMatchObject({ status: 401 });
    expect(session()).toBe(false);
  });
});
it("groups reviewed intent counts across priorities and keeps missing labels distinct", () => {
  expect(
    aggregate([
      { intent: "track_order", priority: "normal", count: 3 },
      { intent: null, priority: "high", count: 1 },
      { intent: "track_order", priority: "high", count: 2 },
    ]),
  ).toEqual([
    { label: "Track order", count: 5 },
    { label: "Unclassified", count: 1 },
  ]);
  expect(aggregate([])).toEqual([]);
});
it("renders status words and escapes untrusted content", () => {
  expect(renderToStaticMarkup(<Badge status="in_review" />)).toContain(
    "In review",
  );
  expect(
    renderToStaticMarkup(<Failure error={new Error("<script>")} />),
  ).toContain("&lt;script&gt;");
  expect(percent(0.99357)).toBe("99.36%");
  expect(human("change_shipping_address")).toBe("Change shipping address");
});
