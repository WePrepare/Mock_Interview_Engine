/** Wording the plan page and the setup page build from the plan, kept apart so it can be tested. */
import type { Mode } from "./types";

/**
 * The title of the part that asks the picked track. The warm-up and the closing carry the track's round type
 * too, so the first match used to be "Warm-up" and the page said "Every question is on Warm-up, the track you
 * picked" (20 Dec live run, row 10). Only a part that is not one of those two names the track.
 */
export function trackTitle(
  track: string,
  segments: { kind?: string; title: string; rubric_round_types?: string[] }[],
): string {
  const part = segments.find(
    (s) =>
      s.kind !== "warmup" &&
      s.kind !== "closing" &&
      s.rubric_round_types?.length === 1 &&
      s.rubric_round_types[0] === track,
  );
  return part?.title ?? track.replace(/_verbal$/, "").replace(/_/g, " ");
}

/** The line under "Here is the plan" when the student picked a track. */
export function trackSubtitle(title: string, resumeIncluded: boolean): string {
  return resumeIncluded
    ? `The questions come from ${title}, the track you picked, plus a part on your resume.`
    : `Every question comes from ${title}, the track you picked.`;
}

const START_LABEL: Record<Mode, string> = {
  practice: "Start practice interview",
  mock: "Start mock interview",
  real_drive: "Start real-drive interview",
  final_boss: "Start final boss interview",
};

/** The button on the setup page names the intensity chosen, not always "practice" (row 11). */
export function startLabel(mode: Mode): string {
  return START_LABEL[mode] ?? "Start interview";
}
