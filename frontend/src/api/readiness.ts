// Public (logged-out) readiness client: domain check, quiz questions, scoring and
// anonymous funnel events. These calls never send an auth token.
// The base URL mirrors fetchWithAuth.ts but does not import it, so this module pulls in
// no Firebase/auth code and stays usable on the logged-out routes.
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  `${window.location.protocol}//${window.location.hostname}:8000`;

const PUBLIC_BASE = `${API_BASE_URL}/api/v1/public`;

/** Question-set version used for funnel events sent before the questions are loaded. */
export const DEFAULT_QUESTIONS_VERSION = "v1";

export type DomainCheckStatus = "ok" | "domain_not_found" | "unavailable";
export type DomainRating = "protected" | "monitoring_only" | "spoofable";

export interface DomainCheckResult {
  status: DomainCheckStatus;
  spf_found: boolean | null;
  dmarc_found: boolean | null;
  dmarc_policy: "none" | "quarantine" | "reject" | null;
  rating: DomainRating | null;
  explanation: string;
}

export type AnswerOption = "yes" | "partly" | "no" | "not_sure" | "not_applicable";

export interface ReadinessQuestion {
  id: string;
  text: string;
  help: string;
  options: AnswerOption[];
}

export interface ReadinessQuestions {
  version: string;
  questions: ReadinessQuestion[];
}

export interface ReadinessGap {
  id: string;
  title: string;
  first_step: string;
}

export interface WorthFindingOut {
  id: string;
  question: string;
  help: string;
}

export interface ReadinessScore {
  version: string;
  band: "well_prepared" | "some_gaps" | "significant_gaps" | null;
  band_label: string | null;
  partial: boolean;
  answered: number;
  total_questions: number;
  /** Heaviest gap first. */
  gaps: ReadinessGap[];
  worth_finding_out: WorthFindingOut[];
  note: string;
}

export type ReadinessErrorKind =
  | "invalid_domain" // 422 from the domain check
  | "invalid_answers" // 422 from scoring
  | "not_found" // 404: question set not published yet (or the feature is off)
  | "rate_limited" // 429
  | "unavailable"; // 5xx, network failure, unreadable body

export class ReadinessApiError extends Error {
  readonly kind: ReadinessErrorKind;

  constructor(kind: ReadinessErrorKind) {
    super(kind);
    this.name = "ReadinessApiError";
    this.kind = kind;
  }
}

async function request<T>(
  path: string,
  init: { method: "GET" | "POST"; body?: unknown },
  on422: ReadinessErrorKind,
): Promise<T | null> {
  let response: Response;
  try {
    response = await fetch(`${PUBLIC_BASE}${path}`, {
      method: init.method,
      headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ReadinessApiError("unavailable");
  }
  if (response.status === 429) throw new ReadinessApiError("rate_limited");
  if (response.status === 404) throw new ReadinessApiError("not_found");
  if (response.status === 422) throw new ReadinessApiError(on422);
  if (!response.ok) throw new ReadinessApiError("unavailable");
  if (response.status === 204) return null;
  try {
    return (await response.json()) as T;
  } catch {
    throw new ReadinessApiError("unavailable");
  }
}

export async function checkDomain(domain: string): Promise<DomainCheckResult> {
  const result = await request<DomainCheckResult>(
    "/domain-check",
    { method: "POST", body: { domain } },
    "invalid_domain",
  );
  if (!result) throw new ReadinessApiError("unavailable");
  return result;
}

export async function getQuestions(): Promise<ReadinessQuestions> {
  const result = await request<ReadinessQuestions>(
    "/readiness/questions",
    { method: "GET" },
    "unavailable",
  );
  if (!result) throw new ReadinessApiError("unavailable");
  return result;
}

export async function scoreAnswers(
  version: string,
  answers: Record<string, string>,
): Promise<ReadinessScore> {
  const result = await request<ReadinessScore>(
    "/readiness/score",
    { method: "POST", body: { version, answers } },
    "invalid_answers",
  );
  if (!result) throw new ReadinessApiError("unavailable");
  return result;
}

/** Best-effort anonymous funnel count. Never throws, so a failure cannot block the flow. */
export async function sendFunnelEvent(version: string, step: string): Promise<void> {
  try {
    await request<null>("/readiness/events", { method: "POST", body: { version, step } }, "unavailable");
  } catch {
    // swallowed on purpose
  }
}
