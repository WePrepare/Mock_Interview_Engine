/**
 * What the screen reader is told when the interviewer speaks (the polite live region in the interview room).
 *
 * A line said by one person is "Priya asks: ...". A hand-over is one line said by two: the one leaving names the
 * one arriving, who thanks them and takes the round. Read as a single block under the last speaker it said
 * "Priya asks: Priya, over to you. Thanks, Sanjay." (20 Dec live run, row 14): the words were right and the speaker
 * wrong. Each part is announced under its own speaker, as the conversation panel already shows it.
 */
import type { TurnPart, TurnView } from "./types";

type Said = Pick<TurnView, "text" | "speaker_id" | "parts">;

export function announcement(turn: Said | undefined, nameOf: (id: string) => string, fallbackName: string): string {
  if (!turn || !turn.text) return "";
  const parts: TurnPart[] = turn.parts && turn.parts.length > 0 ? turn.parts : [];
  // The same voice twice in a row is one speech, not two.
  const speeches: { id: string; text: string }[] = [];
  for (const part of parts) {
    if (!part.text) continue;
    const last = speeches[speeches.length - 1];
    if (last && last.id === part.speaker_id) last.text += ` ${part.text}`;
    else speeches.push({ id: part.speaker_id, text: part.text });
  }
  if (speeches.length > 1) return speeches.map((s) => `${nameOf(s.id)} says: ${s.text}`).join(" ");
  const id = speeches[0]?.id ?? turn.speaker_id;
  const name = id ? nameOf(id) : fallbackName;
  return `${name} asks: ${speeches[0]?.text ?? turn.text}`;
}
