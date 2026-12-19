/**
 * Was this start refused because the student has no AI key saved? (R4 B4, 2026-12-20.)
 *
 * M06 answers 409 with a sentence naming the Groq key when students' own keys are required
 * and none is saved. That sentence is the instruction itself, so it is shown as the message,
 * never folded away as "technical detail" under "That didn't start."
 */
export function keyRefusal(error: unknown): string | null {
  const status = (error as { status?: unknown } | null)?.status;
  const message = error instanceof Error ? error.message : "";
  if (status !== 409 || !/groq key/i.test(message)) return null;
  return message.replace(/^409:\s*/, "");
}
