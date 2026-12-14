import { act, render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, it, expect, vi, beforeEach } from "vitest";
import CheckPage from "./CheckPage";

vi.mock("../api/readiness", () => ({
  DEFAULT_QUESTIONS_VERSION: "v1",
  checkDomain: vi.fn(),
  getQuestions: vi.fn(),
  scoreAnswers: vi.fn(),
  sendFunnelEvent: vi.fn(),
}));

import * as readiness from "../api/readiness";

const checkDomain = vi.mocked(readiness.checkDomain);
const getQuestions = vi.mocked(readiness.getQuestions);
const scoreAnswers = vi.mocked(readiness.scoreAnswers);
const sendFunnelEvent = vi.mocked(readiness.sendFunnelEvent);

const QUESTIONS = {
  version: "v1",
  questions: [
    {
      id: "mfa",
      text: "Is multi-factor sign-in turned on for email?",
      help: "MFA asks for a second proof besides the password.",
      options: ["yes", "partly", "no", "not_sure"] as readiness.AnswerOption[],
    },
    {
      id: "backups",
      text: "Do you keep backups you have tested?",
      help: "A backup you have never restored may not work.",
      options: ["yes", "no", "not_sure"] as readiness.AnswerOption[],
    },
  ],
};

const SCORE: readiness.ReadinessScore = {
  version: "v1",
  band: "some_gaps",
  band_label: "Some gaps to close",
  partial: false,
  answered: 2,
  total_questions: 2,
  gaps: [{ id: "mfa", title: "No multi-factor sign-in", first_step: "Turn on MFA for email first." }],
  worth_finding_out: [
    { id: "backups", question: "Do you keep backups you have tested?", help: "A backup you have never restored may not work." },
  ],
  note: "These are gaps that insurers commonly ask about. This is not insurance advice.",
};

function apiError(kind: string): Error {
  return Object.assign(new Error(kind), { kind });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <CheckPage />
    </MemoryRouter>,
  );
}

function checkDomainWith(value: string) {
  fireEvent.change(screen.getByLabelText(/company domain/i), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: /^check$/i }));
}

beforeEach(() => {
  vi.resetAllMocks();
  sendFunnelEvent.mockResolvedValue(undefined);
  getQuestions.mockResolvedValue(QUESTIONS);
  scoreAnswers.mockResolvedValue(SCORE);
});

describe("CheckPage", () => {
  it("goes from the domain check through the quiz to the result", async () => {
    checkDomain.mockResolvedValue({
      status: "ok",
      spf_found: true,
      dmarc_found: false,
      dmarc_policy: null,
      rating: "monitoring_only",
      explanation: "Your domain publishes SPF but no DMARC policy.",
    });
    renderPage();
    checkDomainWith("example.com");
    expect(await screen.findByText(/publishes SPF but no DMARC/i)).toBeInTheDocument();
    expect(checkDomain).toHaveBeenCalledWith("example.com");

    fireEvent.click(screen.getByRole("button", { name: /continue to the quiz/i }));
    expect(await screen.findByText("1 of 2")).toBeInTheDocument();
    expect(screen.getByText(/second proof besides the password/i)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /not sure/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("radio", { name: /^no$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(await screen.findByText("2 of 2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /see my result/i }));

    expect(await screen.findByText("Some gaps to close")).toBeInTheDocument();
    expect(scoreAnswers).toHaveBeenCalledWith("v1", { mfa: "no", backups: "yes" });
    expect(screen.getByText("No multi-factor sign-in")).toBeInTheDocument();
    expect(screen.getByText("Turn on MFA for email first.")).toBeInTheDocument();
    expect(screen.getByText(/not insurance advice/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /create a free account/i })).toHaveAttribute("href", "/signup");
  });

  it("skips the domain step without calling the domain check", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    expect(await screen.findByText("1 of 2")).toBeInTheDocument();
    expect(checkDomain).not.toHaveBeenCalled();
  });

  it("Back returns to the previous question and keeps the answer", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^partly$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await screen.findByText("2 of 2");
    fireEvent.click(screen.getByRole("button", { name: /back/i }));
    expect(await screen.findByText("1 of 2")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /^partly$/i })).toBeChecked();
  });

  it("moves focus to the new question on each step", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    await screen.findByText("1 of 2");
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: /multi-factor sign-in/i })).toHaveFocus(),
    );
    fireEvent.click(screen.getByRole("radio", { name: /^no$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: /backups you have tested/i })).toHaveFocus(),
    );
  });

  describe("domain step errors", () => {
    it("shows a message for an invalid domain and stays on the step", async () => {
      checkDomain.mockRejectedValue(apiError("invalid_domain"));
      renderPage();
      checkDomainWith("not a domain");
      expect(await screen.findByRole("alert")).toHaveTextContent(/enter a domain name such as example\.com/i);
      expect(screen.getByLabelText(/company domain/i)).toBeInTheDocument();
    });

    it("shows a message when the domain is not found", async () => {
      checkDomain.mockResolvedValue({
        status: "domain_not_found",
        spf_found: null,
        dmarc_found: null,
        dmarc_policy: null,
        rating: null,
        explanation: "We could not find that domain.",
      });
      renderPage();
      checkDomainWith("nope.example");
      expect(await screen.findByText(/could not find that domain/i)).toBeInTheDocument();
    });

    it("offers to continue to the quiz when the check is unavailable", async () => {
      checkDomain.mockRejectedValue(apiError("unavailable"));
      renderPage();
      checkDomainWith("example.com");
      expect(await screen.findByRole("alert")).toHaveTextContent(/unavailable/i);
      fireEvent.click(screen.getByRole("button", { name: /continue to the quiz/i }));
      expect(await screen.findByText("1 of 2")).toBeInTheDocument();
    });

    it("treats an unavailable status in the response the same way", async () => {
      checkDomain.mockResolvedValue({
        status: "unavailable",
        spf_found: null,
        dmarc_found: null,
        dmarc_policy: null,
        rating: null,
        explanation: "We could not complete the check.",
      });
      renderPage();
      checkDomainWith("example.com");
      expect(await screen.findByRole("button", { name: /continue to the quiz/i })).toBeInTheDocument();
    });

    it("shows a rate limit message on 429", async () => {
      checkDomain.mockRejectedValue(apiError("rate_limited"));
      renderPage();
      checkDomainWith("example.com");
      expect(await screen.findByRole("alert")).toHaveTextContent(/too many requests/i);
    });

    it("shows a loading state while the check runs", async () => {
      checkDomain.mockReturnValue(new Promise(() => {}));
      renderPage();
      checkDomainWith("example.com");
      expect(await screen.findByText(/checking/i)).toBeInTheDocument();
    });
  });

  it("lists 'Not sure' answers under worth finding out", async () => {
    scoreAnswers.mockResolvedValue({
      ...SCORE,
      gaps: [],
      worth_finding_out: [
        { id: "backups", question: "Do you keep backups you have tested?", help: "A backup you have never restored may not work." },
      ],
    });
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await screen.findByText("2 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /not sure/i }));
    fireEvent.click(screen.getByRole("button", { name: /see my result/i }));

    expect(await screen.findByRole("heading", { name: /worth finding out/i })).toBeInTheDocument();
    expect(scoreAnswers).toHaveBeenCalledWith("v1", { mfa: "yes", backups: "not_sure" });
    expect(screen.getByText("Do you keep backups you have tested?")).toBeInTheDocument();
  });

  it("shows 'not available yet' when the questions are not published (404)", async () => {
    getQuestions.mockRejectedValue(apiError("not_found"));
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    expect(await screen.findByText(/not available yet/i)).toBeInTheDocument();
  });

  it("shows a rate limit message when loading the questions is rate limited", async () => {
    getQuestions.mockRejectedValue(apiError("rate_limited"));
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/too many requests/i);
  });

  it("does not break the flow when funnel events fail", async () => {
    sendFunnelEvent.mockRejectedValue(new Error("network down"));
    checkDomain.mockResolvedValue({
      status: "ok",
      spf_found: true,
      dmarc_found: true,
      dmarc_policy: "reject",
      rating: "protected",
      explanation: "Your domain is protected against spoofing.",
    });
    renderPage();
    checkDomainWith("example.com");
    fireEvent.click(await screen.findByRole("button", { name: /continue to the quiz/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await screen.findByText("2 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /see my result/i }));
    expect(await screen.findByText("Some gaps to close")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(sendFunnelEvent).toHaveBeenCalledWith("v1", "domain_check_started");
    expect(sendFunnelEvent).toHaveBeenCalledWith("v1", "quiz_started");
    expect(sendFunnelEvent).toHaveBeenCalledWith("v1", "question_answered:mfa");
    expect(sendFunnelEvent).toHaveBeenCalledWith("v1", "quiz_completed");
  });

  it("keeps answers out of web storage", async () => {
    const setItem = vi.spyOn(window.Storage.prototype, "setItem");
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^no$/i }));
    expect(setItem).not.toHaveBeenCalled();
    setItem.mockRestore();
  });

  it("sends question_answered once per question even after Back", async () => {
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^no$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await screen.findByText("2 of 2");
    fireEvent.click(screen.getByRole("button", { name: /back/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await screen.findByText("2 of 2");
    await waitFor(() => expect(sendFunnelEvent).toHaveBeenCalledWith("v1", "question_answered:mfa"));
    const sent = sendFunnelEvent.mock.calls.filter(([, s]) => s === "question_answered:mfa");
    expect(sent).toHaveLength(1);
  });

  it("moves focus to the heading when a domain error or result appears", async () => {
    checkDomain.mockRejectedValueOnce(apiError("invalid_domain"));
    renderPage();
    checkDomainWith("bad");
    await screen.findByRole("alert");
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: /check your email domain/i })).toHaveFocus(),
    );
  });

  it("moves focus to the heading after Try another domain", async () => {
    checkDomain.mockResolvedValue({
      status: "domain_not_found",
      spf_found: null,
      dmarc_found: null,
      dmarc_policy: null,
      rating: null,
      explanation: "We could not find that domain.",
    });
    renderPage();
    checkDomainWith("nope.example");
    const another = await screen.findByRole("button", { name: /try another domain/i });
    const heading = screen.getByRole("heading", { name: /check your email domain/i });
    heading.blur();
    expect(heading).not.toHaveFocus();
    fireEvent.click(another);
    await waitFor(() => expect(heading).toHaveFocus());
  });

  it("ignores a second Skip click while the questions are loading", async () => {
    renderPage();
    const skip = screen.getByRole("button", { name: /skip/i });
    // Both clicks land before React re-renders, so the button is still attached.
    act(() => {
      skip.click();
      skip.click();
    });
    await screen.findByText("1 of 2");
    expect(getQuestions).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(sendFunnelEvent).toHaveBeenCalledWith("v1", "quiz_started"));
    expect(sendFunnelEvent.mock.calls.filter(([, s]) => s === "quiz_started")).toHaveLength(1);
  });

  it("sends question_answered again after a restarted attempt", async () => {
    scoreAnswers.mockRejectedValue(apiError("unavailable"));
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: /skip/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await screen.findByText("2 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /see my result/i }));
    fireEvent.click(await screen.findByRole("button", { name: /back to the questions/i }));
    await screen.findByText("1 of 2");
    fireEvent.click(screen.getByRole("radio", { name: /^yes$/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await waitFor(() =>
      expect(sendFunnelEvent.mock.calls.filter(([, s]) => s === "question_answered:mfa")).toHaveLength(2),
    );
  });

  it("keeps focus where it is while the domain check is loading", async () => {
    checkDomain.mockRejectedValueOnce(apiError("invalid_domain"));
    renderPage();
    checkDomainWith("bad");
    await screen.findByRole("alert");
    checkDomain.mockReturnValue(new Promise(() => {}));
    const input = screen.getByLabelText(/company domain/i);
    fireEvent.change(input, { target: { value: "example.com" } });
    input.focus();
    fireEvent.click(screen.getByRole("button", { name: /^check$/i }));
    await screen.findByText(/checking/i);
    expect(input).toHaveFocus();
  });
});

describe("readiness client requests", () => {
  it("send no Authorization header and no credentials option", async () => {
    const actual = await vi.importActual<typeof import("../api/readiness")>("../api/readiness");
    const fetchStub = vi.fn(
      async () => new Response(JSON.stringify({ version: "v1", questions: [] }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchStub);
    try {
      await actual.getQuestions();
      await actual.scoreAnswers("v1", {});
      await actual.sendFunnelEvent("v1", "quiz_started");
      await actual.checkDomain("example.com");
      expect(fetchStub).toHaveBeenCalledTimes(4);
      for (const call of fetchStub.mock.calls) {
        const init = ((call as unknown[])[1] ?? {}) as { headers?: Record<string, string>; credentials?: string };
        expect(new window.Headers(init.headers).has("authorization")).toBe(false);
        expect(init.credentials).toBeUndefined();
      }
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
