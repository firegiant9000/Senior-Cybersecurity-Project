import { describe, it, expect, vi, beforeEach } from "vitest";

const { mockGetJsonAuth } = vi.hoisted(() => ({
  mockGetJsonAuth: vi.fn(),
}));

vi.mock("../fetchWithAuth", () => ({
  API_BASE_URL: "http://api",
  getJsonAuth: (...args: unknown[]) => mockGetJsonAuth(...args),
}));

import {
  fetchKevTotal,
  fetchRecentKev,
  fetchRecentNvdCves,
  fetchTemporalTrends,
} from "../tabsApi";

const TRENDS = "http://api/api/v1/ic3/analytics/temporal-trends";

function lastUrl(): URL {
  const calls = mockGetJsonAuth.mock.calls;
  return new URL(calls[calls.length - 1][0] as string);
}

describe("tabsApi", () => {
  let signal: AbortSignal;

  beforeEach(() => {
    mockGetJsonAuth.mockReset();
    mockGetJsonAuth.mockResolvedValue({});
    signal = new AbortController().signal;
  });

  describe("fetchTemporalTrends", () => {
    it("has no query string when no filters are given", async () => {
      await fetchTemporalTrends(signal);

      expect(mockGetJsonAuth).toHaveBeenCalledTimes(1);
      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(TRENDS);
    });

    it("sends only attack_type when only it is given", async () => {
      await fetchTemporalTrends(signal, "Phishing");

      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(`${TRENDS}?attack_type=Phishing`);
    });

    it("sends only sector when only it is given", async () => {
      await fetchTemporalTrends(signal, undefined, "Finance");

      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(`${TRENDS}?sector=Finance`);
    });

    it("sends only year_from when only it is given", async () => {
      await fetchTemporalTrends(signal, undefined, undefined, 2019);

      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(`${TRENDS}?year_from=2019`);
    });

    it("sends only year_to when only it is given", async () => {
      await fetchTemporalTrends(signal, undefined, undefined, undefined, 2023);

      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(`${TRENDS}?year_to=2023`);
    });

    it("sends all four filters together", async () => {
      await fetchTemporalTrends(signal, "Phishing", "Finance", 2019, 2023);

      const u = lastUrl();
      expect(`${u.origin}${u.pathname}`).toBe(TRENDS);
      expect(Object.fromEntries(u.searchParams)).toEqual({
        attack_type: "Phishing",
        sector: "Finance",
        year_from: "2019",
        year_to: "2023",
      });
    });

    it("keeps year 0 because only undefined is treated as missing", async () => {
      await fetchTemporalTrends(signal, undefined, undefined, 0, 0);

      expect(Object.fromEntries(lastUrl().searchParams)).toEqual({
        year_from: "0",
        year_to: "0",
      });
    });

    it("drops an empty attack type and an empty sector", async () => {
      await fetchTemporalTrends(signal, "", "", 2020);

      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(`${TRENDS}?year_from=2020`);
    });

    it("URL-encodes filter values", async () => {
      await fetchTemporalTrends(signal, "Business Email & Fraud");

      const u = lastUrl();
      expect(u.search).not.toContain("&Fraud");
      expect(u.searchParams.get("attack_type")).toBe("Business Email & Fraud");
    });

    it("passes the abort signal through", async () => {
      await fetchTemporalTrends(signal);

      expect(mockGetJsonAuth.mock.calls[0][1]).toBe(signal);
    });
  });

  describe("fetchRecentKev", () => {
    it("defaults page_size to 50 and sorts by kev_date_added desc", async () => {
      await fetchRecentKev(signal);

      const u = lastUrl();
      expect(`${u.origin}${u.pathname}`).toBe("http://api/api/v1/vulnerabilities/exploited");
      expect(Object.fromEntries(u.searchParams)).toEqual({
        sort_by: "kev_date_added",
        sort_order: "desc",
        page_size: "50",
      });
    });

    it("honours a custom page size", async () => {
      await fetchRecentKev(signal, 10);

      const u = lastUrl();
      expect(u.searchParams.get("page_size")).toBe("10");
      expect(u.searchParams.get("sort_by")).toBe("kev_date_added");
      expect(u.searchParams.get("sort_order")).toBe("desc");
    });

    it("passes the abort signal through", async () => {
      await fetchRecentKev(signal);

      expect(mockGetJsonAuth.mock.calls[0][1]).toBe(signal);
    });
  });

  describe("fetchRecentNvdCves", () => {
    it("defaults page_size to 20 and sorts by published_date desc", async () => {
      await fetchRecentNvdCves(signal);

      const u = lastUrl();
      expect(`${u.origin}${u.pathname}`).toBe("http://api/api/v1/nvd/cves");
      expect(Object.fromEntries(u.searchParams)).toEqual({
        sort_by: "published_date",
        sort_order: "desc",
        page_size: "20",
      });
    });

    it("honours a custom page size", async () => {
      await fetchRecentNvdCves(signal, 5);

      const u = lastUrl();
      expect(u.searchParams.get("page_size")).toBe("5");
      expect(u.searchParams.get("sort_by")).toBe("published_date");
      expect(u.searchParams.get("sort_order")).toBe("desc");
    });

    it("passes the abort signal through", async () => {
      await fetchRecentNvdCves(signal);

      expect(mockGetJsonAuth.mock.calls[0][1]).toBe(signal);
    });
  });

  describe("fetchKevTotal", () => {
    it("returns the total field from a page_size=1 request", async () => {
      mockGetJsonAuth.mockResolvedValue({ total: 1234, items: [] });

      await expect(fetchKevTotal(signal)).resolves.toBe(1234);

      expect(mockGetJsonAuth.mock.calls[0][0]).toBe(
        "http://api/api/v1/vulnerabilities/exploited?page_size=1",
      );
    });

    it("passes the abort signal through", async () => {
      mockGetJsonAuth.mockResolvedValue({ total: 0 });

      await fetchKevTotal(signal);

      expect(mockGetJsonAuth.mock.calls[0][1]).toBe(signal);
    });
  });
});
