/**
 * A stand-in for M07's public surface, used by CI only, and only when CI cannot read the Live_Coding repo
 * (its read token is not granted that repo). The workflow copies this file to
 * Live_Coding/ui/src/index.ts, which is where `@ai/m07` points (tsconfig.base.json, vite.config.ts).
 *
 * It declares exactly what M06 imports from M07 (`LiveCoding`, `CodingRequest`, `Language`; see src/coding.ts
 * and components/InterviewStage.tsx), copied from M07's ui/src/types.ts and components/LiveCoding.tsx.
 * So CI still catches M06 misusing that surface. It cannot catch M07 changing it: that needs the real
 * checkout, which is why the workflow prints a warning whenever it falls back to this file.
 *
 * It must not import anything: it sits outside this repo's node_modules.
 */

export type Language = "python" | "javascript" | "java" | "cpp";

export interface TestCase {
  id: string;
  name: string;
  /** JSON array of arguments, e.g. `[[2,7,11,15],9]`. */
  input: string;
  /** JSON of the expected return value. */
  expected: string;
  /** Visible tests run first and are shown row by row; hidden ones only count. */
  visible: boolean;
  /** Written by the student, not the question author. */
  mine?: boolean;
}

export interface CodingQuestion {
  id: string;
  title: string;
  prompt: string;
  constraints: string[];
  examples: { input: string; output: string }[];
  /** Name of the function the tests call. */
  entry: string;
  starters: Record<Language, string>;
  tests: TestCase[];
}

export interface CodingRequest {
  question: CodingQuestion;
  language?: Language;
  reason?: string;
  timeBudgetSec?: number;
  origin: "standalone" | "interviewer";
  mode?: "standard" | "ai_assisted";
}

export interface LiveCodingProps {
  request: CodingRequest;
  layout?: "page" | "embedded";
  hideQuestion?: boolean;
  onSubmit?: (submission: { language: Language; code: string }) => void;
  submitLabel?: string;
  submitDisabled?: boolean;
  pinnedProblem?: string;
  resetKey?: string;
}

export function LiveCoding(_props: LiveCodingProps): null {
  return null;
}
