import { QueryClient } from "@tanstack/react-query";
import { AxiosError } from "axios";
import type { AxiosAdapter, AxiosResponse } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, clearClientSession } from "./client";

afterEach(async () => {
  vi.restoreAllMocks();
  await clearClientSession(new QueryClient());
});

describe("concurrent authenticated saves", () => {
  it("refreshes a stale CSRF token once for concurrent rejected writes", async () => {
    await clearClientSession(new QueryClient());
    const get = vi
      .spyOn(api, "get")
      .mockResolvedValueOnce({ data: { csrf_token: "stale-token" } })
      .mockResolvedValueOnce({ data: { csrf_token: "fresh-token" } });
    let completed = 0;
    const adapter: AxiosAdapter = async (config) => {
      if (config.headers["X-CSRFTOKEN"] === "stale-token") {
        throw new AxiosError("CSRF", "ERR_BAD_REQUEST", config, undefined, {
          data: { detail: "نشست امنیتی صفحه منقضی شده است؛ صفحه را تازه کنید و دوباره تلاش کنید." },
          status: 403,
          statusText: "Forbidden",
          headers: {},
          config,
        });
      }
      completed++;
      return { data: {}, status: 200, statusText: "OK", headers: {}, config };
    };
    await Promise.all(Array.from({ length: 20 }, () => api.post("/api/test-save/", {}, { adapter })));
    expect(completed).toBe(20);
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("does not retry a permission denial or loop on a persistent CSRF failure", async () => {
    await clearClientSession(new QueryClient());
    const get = vi.spyOn(api, "get").mockResolvedValue({ data: { csrf_token: "token" } });
    let calls = 0;
    let message = "مجوز این عملیات را ندارید.";
    const adapter: AxiosAdapter = async (config) => {
      calls++;
      throw new AxiosError("Forbidden", "ERR_BAD_REQUEST", config, undefined, {
        data: { detail: message },
        status: 403,
        statusText: "Forbidden",
        headers: {},
        config,
      });
    };
    await expect(api.post("/api/test-save/", {}, { adapter })).rejects.toMatchObject({ response: { status: 403 } });
    expect(calls).toBe(1);
    message = "CSRF Failed";
    calls = 0;
    await expect(api.post("/api/test-save/", {}, { adapter })).rejects.toMatchObject({ response: { status: 403 } });
    expect(calls).toBe(2);
    expect(get).toHaveBeenCalledTimes(2);
  });
  it("rejects an old session handshake without overwriting the new token", async () => {
    await clearClientSession(new QueryClient());
    let resolveOld: ((response: AxiosResponse) => void) | undefined;
    const get = vi
      .spyOn(api, "get")
      .mockImplementationOnce(
        () =>
          new Promise<AxiosResponse>((resolve) => {
            resolveOld = resolve;
          })
      )
      .mockResolvedValueOnce({ data: { csrf_token: "new-session" } });
    const used: unknown[] = [];
    const adapter: AxiosAdapter = async (config) => {
      used.push(config.headers["X-CSRFTOKEN"]);
      return { data: {}, status: 200, statusText: "OK", headers: {}, config };
    };
    const oldRequest = api.post("/api/test-save/", {}, { adapter });
    const rejected = expect(oldRequest).rejects.toMatchObject({ code: "ERR_CANCELED" });
    await vi.waitFor(() => expect(get).toHaveBeenCalledOnce());
    await clearClientSession(new QueryClient());
    await api.post("/api/test-save/", {}, { adapter });
    resolveOld?.({ data: { csrf_token: "old-session" } } as AxiosResponse);
    await rejected;
    await api.post("/api/test-save/", {}, { adapter });
    expect(used).toEqual(["new-session", "new-session"]);
    expect(get).toHaveBeenCalledTimes(2);
  });
  it("performs one CSRF handshake for concurrent requests", async () => {
    await clearClientSession(new QueryClient());
    let tokens = 0;
    const headers: unknown[] = [];
    const previous = api.defaults.adapter;
    api.defaults.adapter = async (config) => {
      const csrf = config.url === "/auth/get-csrf-token/";
      if (csrf) tokens++;
      else headers.push(config.headers["X-CSRFTOKEN"]);
      return { data: csrf ? { csrf_token: "shared-token" } : {}, status: 200, statusText: "OK", headers: {}, config };
    };
    try {
      await Promise.all(Array.from({ length: 20 }, () => api.post("/api/test-save/", {})));
      expect(tokens).toBe(1);
      expect(headers).toEqual(Array(20).fill("shared-token"));
    } finally {
      api.defaults.adapter = previous;
    }
  });

  it("retries a failed handshake and obtains a fresh token after logout", async () => {
    await clearClientSession(new QueryClient());
    const get = vi
      .spyOn(api, "get")
      .mockRejectedValueOnce(new Error("Offline"))
      .mockResolvedValueOnce({ data: { csrf_token: "first-session" } })
      .mockResolvedValueOnce({ data: { csrf_token: "second-session" } });
    const headers: unknown[] = [];
    const adapter: AxiosAdapter = async (config) => {
      headers.push(config.headers["X-CSRFTOKEN"]);
      return { data: {}, status: 200, statusText: "OK", headers: {}, config };
    };
    await expect(api.post("/api/test-save/", {}, { adapter })).rejects.toThrow("Offline");
    await api.post("/api/test-save/", {}, { adapter });
    await clearClientSession(new QueryClient());
    await api.post("/api/test-save/", {}, { adapter });
    expect(get).toHaveBeenCalledTimes(3);
    expect(headers).toEqual(["first-session", "second-session"]);
  });
});
