/**
 * How much of a typed answer was pasted in (26 Dec), for the notes' concern card.
 *
 * Only the count leaves this file: what was pasted is never sent or kept. It is counted from the answer
 * as it is sent, so a paste that was deleted or rewritten does not count, and neither does the student's
 * own text: their notes beside the conversation, or anything already said in the interview.
 */

/** Shorter pieces are a term or a name, which anyone may paste. */
const MIN_PIECE = 20;

const pieces = (text: string) =>
  text
    .split(/\n+|(?<=[.!?])\s+/)
    .map((piece) => piece.trim())
    .filter((piece) => piece.length >= MIN_PIECE);

export function pastedIn(answer: string, pastes: string[], own: string): number {
  const found = new Set(pastes.flatMap(pieces).filter((piece) => answer.includes(piece) && !own.includes(piece)));
  return [...found].reduce((sum, piece) => sum + piece.length, 0);
}
