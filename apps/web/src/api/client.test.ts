import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, fetchAll, request } from "./client";

function respond(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: {
      "content-type": status >= 400 ? "application/problem+json" : "application/json",
      ...headers,
    },
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("request", () => {
  it("returns parsed JSON and sends JSON bodies", async () => {
    const fetchMock = vi.fn().mockResolvedValue(respond(201, { id: "w1" }));
    vi.stubGlobal("fetch", fetchMock);
    const out = await request<{ id: string }>("POST", "/worlds", { body: { name: "x" } });
    expect(out.id).toBe("w1");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/worlds");
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"name":"x"}');
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("turns problem+json into an ApiError with code, status and request id", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respond(422, {
          type: "urn:worldos:error:ambiguous_reference",
          title: "Request validation failed",
          status: 422,
          detail: "entity reference 'Machine' matches several objects",
          code: "ambiguous_reference",
          request_id: "abc123",
          errors: [],
          candidates: [{ id: "1", name: "Machine A" }],
        }),
      ),
    );
    const err = await request("GET", "/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    const apiErr = err as ApiError;
    expect(apiErr.status).toBe(422);
    expect(apiErr.code).toBe("ambiguous_reference");
    expect(apiErr.requestId).toBe("abc123");
    expect(apiErr.problem?.candidates?.[0]?.name).toBe("Machine A");
    expect(apiErr.isNetwork).toBe(false);
  });

  it("reports an unreachable server as a network error, not a crash", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const err = (await request("GET", "/health").catch((e: unknown) => e)) as ApiError;
    expect(err.isNetwork).toBe(true);
    expect(err.message).toContain("Cannot reach");
  });

  it("copes with non-JSON error bodies", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad gateway", { status: 502 })));
    const err = (await request("GET", "/x").catch((e: unknown) => e)) as ApiError;
    expect(err.status).toBe(502);
    expect(err.code).toBe("http_error");
  });

  it("recognises routes the backend does not have", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respond(404, {
          type: "t",
          title: "Not found",
          status: 404,
          detail: "Not Found",
          code: "not_found",
          request_id: "r",
          errors: [],
          candidates: [],
        }),
      ),
    );
    const missing = (await api.aiQuery("w", "q").catch((e: unknown) => e)) as ApiError;
    expect(missing.isEndpointMissing).toBe(true);

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respond(404, {
          type: "t",
          title: "Not found",
          status: 404,
          detail: "world not found",
          code: "not_found",
          request_id: "r",
          errors: [],
          candidates: [],
        }),
      ),
    );
    const noWorld = (await api.getWorld("w").catch((e: unknown) => e)) as ApiError;
    expect(noWorld.isEndpointMissing).toBe(false);
  });

  it("treats 501 not_implemented as a missing capability", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respond(501, {
          type: "t",
          title: "Not implemented",
          status: 501,
          detail: "routing",
          code: "not_implemented",
          request_id: "r",
          errors: [],
          candidates: [],
        }),
      ),
    );
    const err = (await request("POST", "/x").catch((e: unknown) => e)) as ApiError;
    expect(err.isEndpointMissing).toBe(true);
  });
});

describe("fetchAll", () => {
  it("follows next_cursor until the list ends", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(respond(200, { items: [1, 2], next_cursor: "c1" }))
      .mockResolvedValueOnce(respond(200, { items: [3], next_cursor: null }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await fetchAll<number>("/things")).toEqual([1, 2, 3]);
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/v1/things?limit=200");
    expect(fetchMock.mock.calls[1]?.[0]).toBe("/api/v1/things?limit=200&cursor=c1");
  });
});
