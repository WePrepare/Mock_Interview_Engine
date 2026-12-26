/** The words the job's practice page puts to its counts, kept apart so they can be tested. */

export function times(n: number): string {
  return n === 1 ? "once" : n === 2 ? "twice" : `${n} times`;
}

export function practisedLine(n: number): string {
  return n > 0 ? `Practised ${times(n)}` : "Not practised yet";
}

/** "Inside Sales Associate at Learnly"; either half alone when the posting gives only one. */
export function jobTitle(job: { role: string | null; company: string | null }): string {
  if (job.role && job.company) return `${job.role} at ${job.company}`;
  return job.role ?? job.company ?? "This job";
}

/** The server's sentence, without the status its client puts in front of it. */
export function saidBy(error: unknown): string | null {
  const text = error instanceof Error ? error.message.replace(/^\d{3}:\s*/, "").trim() : "";
  return text || null;
}

/** The rounds that are a conversation: there is nothing to write code for, so the room offers no code box. */
const TALKED = new Set(["hr", "roleplay", "discussion"]);

export function offersCode(session: { round?: string | null } | undefined): boolean {
  return !TALKED.has(session?.round ?? "");
}

/** Where a planned session came from, for "Not now" and "Discard". */
export function homeOf(session: { round?: string | null; jd_id: string | null } | undefined): string {
  return session?.round && session.jd_id ? `/mock/for/${session.jd_id}` : "/mock";
}
