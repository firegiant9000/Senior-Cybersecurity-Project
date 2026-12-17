import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router";
import {
  DEFAULT_QUESTIONS_VERSION,
  checkDomain,
  getQuestions,
  scoreAnswers,
  sendFunnelEvent,
} from "../api/readiness";
import type {
  DomainCheckResult,
  DomainRating,
  ReadinessQuestions,
  ReadinessScore,
} from "../api/readiness";
import "./CheckPage.css";

type Step = "domain" | "quiz" | "result";
type DomainPhase = "idle" | "loading" | "done" | "invalid" | "rate_limited" | "unavailable";
type QuizPhase = "loading" | "ready" | "not_found" | "rate_limited" | "error";
type ScorePhase = "loading" | "done" | "rate_limited" | "error";

const RATING_LABELS: Record<DomainRating, string> = {
  protected: "Protected",
  monitoring_only: "Monitoring only",
  spoofable: "Spoofable",
};

const OPTION_LABELS: Record<string, string> = {
  yes: "Yes",
  partly: "Partly",
  no: "No",
  not_sure: "Not sure",
  not_applicable: "Doesn't apply",
};

const INVALID_DOMAIN_MESSAGE = "Enter a domain name such as example.com.";
const RATE_LIMITED_MESSAGE = "Too many requests. Please wait a moment and try again.";

function errorKind(err: unknown): string {
  const kind = (err as { kind?: unknown } | null)?.kind;
  return typeof kind === "string" ? kind : "unavailable";
}

export default function CheckPage() {
  const [step, setStep] = useState<Step>("domain");

  const [domainInput, setDomainInput] = useState("");
  const [domainPhase, setDomainPhase] = useState<DomainPhase>("idle");
  const [domainResult, setDomainResult] = useState<DomainCheckResult | null>(null);

  const [quizPhase, setQuizPhase] = useState<QuizPhase>("loading");
  const [questions, setQuestions] = useState<ReadinessQuestions | null>(null);
  const [index, setIndex] = useState(0);
  // Answers live in component state only; nothing is written to web storage.
  const [answers, setAnswers] = useState<Record<string, string>>({});

  const [scorePhase, setScorePhase] = useState<ScorePhase>("loading");
  const [score, setScore] = useState<ReadinessScore | null>(null);

  const headingRef = useRef<{ focus: () => void } | null>(null);
  const setHeading = (el: { focus: () => void } | null) => {
    headingRef.current = el;
  };
  const lastFocusKey = useRef<string | null>(null);
  const loadingQuiz = useRef(false);
  const answeredSent = useRef(new Set<string>());

  const version = questions?.version ?? DEFAULT_QUESTIONS_VERSION;

  // Best-effort funnel event: never awaited by the flow, never surfaces an error.
  function track(eventVersion: string, eventStep: string) {
    Promise.resolve()
      .then(() => sendFunnelEvent(eventVersion, eventStep))
      .catch(() => undefined);
  }

  // Move focus to the new screen's heading (the question on each quiz step).
  let focusKey: string = step;
  if (step === "domain") focusKey = `domain-${domainPhase}`;
  if (step === "quiz") focusKey = quizPhase === "ready" ? `q${index}` : `quiz-${quizPhase}`;
  if (step === "result") focusKey = `result-${scorePhase}`;
  useEffect(() => {
    // Loading must not steal focus; focus moves when the result or error appears.
    if (lastFocusKey.current !== null && lastFocusKey.current !== focusKey && focusKey !== "domain-loading") {
      headingRef.current?.focus();
    }
    lastFocusKey.current = focusKey;
  }, [focusKey]);

  async function loadQuiz() {
    if (loadingQuiz.current) return;
    setStep("quiz");
    if (questions) {
      setQuizPhase("ready");
      return;
    }
    loadingQuiz.current = true;
    setQuizPhase("loading");
    try {
      const loaded = await getQuestions();
      setQuestions(loaded);
      setIndex(0);
      setQuizPhase("ready");
      track(loaded.version, "quiz_started");
    } catch (err) {
      const kind = errorKind(err);
      setQuizPhase(kind === "not_found" ? "not_found" : kind === "rate_limited" ? "rate_limited" : "error");
    } finally {
      loadingQuiz.current = false;
    }
  }

  async function onCheck(event: FormEvent) {
    event.preventDefault();
    const domain = domainInput.trim();
    if (!domain) {
      setDomainPhase("invalid");
      return;
    }
    setDomainPhase("loading");
    track(version, "domain_check_started");
    try {
      const result = await checkDomain(domain);
      setDomainResult(result);
      setDomainPhase("done");
      if (result.status === "ok") track(version, "domain_check_completed");
    } catch (err) {
      const kind = errorKind(err);
      if (kind === "invalid_domain") setDomainPhase("invalid");
      else if (kind === "rate_limited") setDomainPhase("rate_limited");
      else setDomainPhase("unavailable");
    }
  }

  async function finish(finalAnswers: Record<string, string>) {
    setStep("result");
    setScorePhase("loading");
    try {
      const result = await scoreAnswers(version, finalAnswers);
      setScore(result);
      setScorePhase("done");
    } catch (err) {
      setScorePhase(errorKind(err) === "rate_limited" ? "rate_limited" : "error");
    }
  }

  function onNext() {
    if (!questions) return;
    const question = questions.questions[index];
    if (!answeredSent.current.has(question.id)) {
      answeredSent.current.add(question.id);
      track(questions.version, `question_answered:${question.id}`);
    }
    if (index + 1 < questions.questions.length) {
      setIndex(index + 1);
    } else {
      track(questions.version, "quiz_completed");
      void finish(answers);
    }
  }

  function onBack() {
    if (index > 0) setIndex(index - 1);
    else setStep("domain");
  }

  function restart() {
    answeredSent.current.clear();
    setAnswers({});
    setIndex(0);
    setScore(null);
    setQuizPhase("ready");
    setStep("quiz");
  }

  function renderDomain() {
    const showForm = domainPhase !== "done";
    const result = domainResult;
    return (
      <section aria-labelledby="check-heading">
        <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
          Check your email domain
        </h2>
        <p>
          Enter your company domain to see whether it is set up to resist email spoofing. This
          step is optional.
        </p>
        {showForm && (
          <form onSubmit={onCheck} noValidate className="check-form">
            <label htmlFor="check-domain">Company domain</label>
            <input
              id="check-domain"
              type="text"
              inputMode="url"
              autoComplete="off"
              placeholder="example.com"
              value={domainInput}
              onChange={(e) => setDomainInput(e.target.value)}
              aria-invalid={domainPhase === "invalid"}
              aria-describedby={domainPhase === "invalid" ? "check-domain-error" : undefined}
            />
            <div className="check-actions">
              <button type="submit" className="check-primary" disabled={domainPhase === "loading"}>
                Check
              </button>
              <button type="button" className="check-link" onClick={() => void loadQuiz()}>
                Skip
              </button>
            </div>
          </form>
        )}
        {domainPhase === "loading" && <p role="status">Checking your domain…</p>}
        {domainPhase === "invalid" && (
          <p id="check-domain-error" role="alert" className="check-error">
            {INVALID_DOMAIN_MESSAGE}
          </p>
        )}
        {domainPhase === "rate_limited" && (
          <p role="alert" className="check-error">
            {RATE_LIMITED_MESSAGE}
          </p>
        )}
        {domainPhase === "unavailable" && (
          <div>
            <p role="alert" className="check-error">
              The domain check is unavailable right now. You can still take the quiz.
            </p>
            <button type="button" className="check-primary" onClick={() => void loadQuiz()}>
              Continue to the quiz
            </button>
          </div>
        )}
        {domainPhase === "done" && result && (
          <div className="check-result-card">
            {result.status === "ok" && result.rating && (
              <p className={`check-rating check-rating-${result.rating}`}>
                {RATING_LABELS[result.rating]}
              </p>
            )}
            <p>{result.explanation}</p>
            <div className="check-actions">
              <button type="button" className="check-primary" onClick={() => void loadQuiz()}>
                Continue to the quiz
              </button>
              {result.status !== "ok" && (
                <button type="button" className="check-link" onClick={() => setDomainPhase("idle")}>
                  Try another domain
                </button>
              )}
            </div>
          </div>
        )}
      </section>
    );
  }

  function renderQuiz() {
    if (quizPhase === "loading") {
      return (
        <section aria-labelledby="check-heading">
          <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
            Readiness quiz
          </h2>
          <p role="status">Loading the questions…</p>
        </section>
      );
    }
    if (quizPhase !== "ready" || !questions) {
      return (
        <section aria-labelledby="check-heading">
          <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
            Readiness quiz
          </h2>
          {quizPhase === "not_found" && (
            <p>The readiness quiz is not available yet. Please check back soon.</p>
          )}
          {quizPhase === "rate_limited" && (
            <p role="alert" className="check-error">
              {RATE_LIMITED_MESSAGE}
            </p>
          )}
          {quizPhase === "error" && (
            <p role="alert" className="check-error">
              We could not load the quiz right now.
            </p>
          )}
          <div className="check-actions">
            {quizPhase !== "not_found" && (
              <button type="button" className="check-primary" onClick={() => void loadQuiz()}>
                Try again
              </button>
            )}
            <button type="button" className="check-link" onClick={() => setStep("domain")}>
              Back
            </button>
          </div>
        </section>
      );
    }

    const total = questions.questions.length;
    const question = questions.questions[index];
    const selected = answers[question.id];
    const isLast = index + 1 === total;
    return (
      <section aria-labelledby="check-heading">
        <p className="check-progress">
          {index + 1} of {total}
        </p>
        <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
          {question.text}
        </h2>
        <p id="check-help" className="check-help">
          {question.help}
        </p>
        <fieldset className="check-options" aria-labelledby="check-heading" aria-describedby="check-help">
          {question.options.map((option) => (
            <label key={option} className="check-option">
              <input
                type="radio"
                name={`question-${question.id}`}
                value={option}
                checked={selected === option}
                onChange={() => setAnswers((prev) => ({ ...prev, [question.id]: option }))}
              />
              {OPTION_LABELS[option] ?? option}
            </label>
          ))}
        </fieldset>
        <div className="check-actions">
          <button type="button" className="check-secondary" onClick={onBack}>
            Back
          </button>
          <button type="button" className="check-primary" disabled={!selected} onClick={onNext}>
            {isLast ? "See my result" : "Next"}
          </button>
        </div>
      </section>
    );
  }

  function renderResult() {
    if (scorePhase === "loading") {
      return (
        <section aria-labelledby="check-heading">
          <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
            Your result
          </h2>
          <p role="status">Working out your result…</p>
        </section>
      );
    }
    if (scorePhase !== "done" || !score) {
      return (
        <section aria-labelledby="check-heading">
          <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
            Your result
          </h2>
          <p role="alert" className="check-error">
            {scorePhase === "rate_limited"
              ? RATE_LIMITED_MESSAGE
              : "We could not work out your result right now."}
          </p>
          <div className="check-actions">
            <button type="button" className="check-primary" onClick={() => void finish(answers)}>
              Try again
            </button>
            <button type="button" className="check-link" onClick={restart}>
              Back to the questions
            </button>
          </div>
        </section>
      );
    }
    return (
      <section aria-labelledby="check-heading">
        <h2 id="check-heading" ref={setHeading} tabIndex={-1}>
          Your result
        </h2>
        <p className={`check-band check-band-${score.band ?? "none"}`}>
          {score.band_label ?? "Not enough answers to rate yet"}
        </p>
        {score.partial && (
          <p>
            You answered {score.answered} of {score.total_questions} questions.
          </p>
        )}
        {score.gaps.length > 0 && (
          <div>
            <h3>Gaps to close, biggest first</h3>
            <ol className="check-gaps">
              {score.gaps.map((gap) => (
                <li key={gap.id}>
                  <strong>{gap.title}</strong>
                  <span className="check-first-step">{gap.first_step}</span>
                </li>
              ))}
            </ol>
          </div>
        )}
        {score.worth_finding_out.length > 0 && (
          <div>
            <h3>Worth finding out</h3>
            <ul className="check-worth">
              {score.worth_finding_out.map((item) => (
                <li key={item.id}>
                  <strong>{item.question}</strong>
                  <span className="check-first-step">{item.help}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="check-note">{score.note}</p>
        <Link to="/signup" className="check-primary check-cta" onClick={() => track(score.version, "signup_clicked")}>
          Create a free account
        </Link>
      </section>
    );
  }

  return (
    <main className="check-page">
      <p className="check-brand">
        <Link to="/">Hacker Tracker</Link>
      </p>
      {step === "domain" && renderDomain()}
      {step === "quiz" && renderQuiz()}
      {step === "result" && renderResult()}
      <p className="check-footnote">
        This check covers gaps insurers commonly ask about. It is general information only.
      </p>
    </main>
  );
}
