/**
 * Everything one job can be practised as, and how often each has been done.
 *
 * The owner, 26 December: from the same job description a student should be
 * able to do every kind of round, as often as they like, with a count they can
 * see. Each round is written when it is started (`rounds.py`), so there is no
 * number of them to run out of; the counts are of rounds with something
 * answered, never of ones only opened.
 *
 * What the other modules offer (aptitude, communication, coding) and how much
 * of it has been done comes from the host, as the targets on the setup page do.
 */
import { useContext, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ConfirmPopover, ErrorNote, SkeletonRows, api, relativeDays } from "@ai/core";

import { useCreateSession, useHistory, useRounds } from "../api";
import { jobTitle, practisedLine, times } from "../rounds";
import { OtherPracticeContext, type OtherPractice } from "../targets";
import type { JobRound } from "../types";
import { PageIntro } from "../ui/PageIntro";
import { StartError } from "./StartError";

// One width for "Start" and "Practise again", so the counts beside them stand in one column.
const START = "h-9 w-36 shrink-0 rounded-lg px-4 text-sm font-semibold disabled:opacity-50";

function RoundRow({
  round,
  busy,
  starting,
  unfinished,
  onStart,
}: {
  round: JobRound;
  busy: boolean;
  starting: boolean;
  unfinished: boolean;
  onStart: () => void;
}) {
  const label = starting ? "Opening…" : round.practised > 0 ? "Practise again" : "Start";
  const look = `${START} border border-line bg-surface text-ink hover:border-line-strong`;
  return (
    <li className="flex flex-wrap items-center gap-x-8 gap-y-3 border-b border-line py-5 last:border-0">
      <div className="min-w-0 flex-1 basis-72">
        <h3 className="text-base font-medium text-ink">
          {round.title} <span className="ml-1 text-sm font-normal text-ink-faint">{round.minutes} min</span>
        </h3>
        <p className="mt-1 text-sm leading-relaxed text-ink-soft">{round.about}</p>
      </div>
      <div className="w-52 text-sm">
        <p className={round.practised > 0 ? "text-ink" : "text-ink-faint"}>{practisedLine(round.practised)}</p>
        {round.last_session_id && (
          <Link
            to={`/mock/${round.last_session_id}/report`}
            className="text-ink-soft underline-offset-4 hover:text-ink hover:underline"
          >
            Last notes, {relativeDays(round.last_at)}
          </Link>
        )}
      </div>
      {unfinished ? (
        <ConfirmPopover
          title="End the open interview?"
          consequence="You have one in progress. It ends here, and its notes are kept."
          confirmLabel="End it and start this"
          cancelLabel="Keep it"
          onConfirm={onStart}
        >
          {(trigger) => (
            <button {...trigger} type="button" disabled={busy} className={look} aria-label={`${label}: ${round.title}`}>
              {label}
            </button>
          )}
        </ConfirmPopover>
      ) : (
        <button type="button" disabled={busy} onClick={onStart} className={look} aria-label={`${label}: ${round.title}`}>
          {label}
        </button>
      )}
    </li>
  );
}

function OtherRow({ item }: { item: OtherPractice }) {
  return (
    <li className="flex flex-wrap items-center gap-x-8 gap-y-2 border-b border-line py-4 last:border-0">
      <div className="min-w-0 flex-1 basis-72">
        <Link to={item.to} className="text-base font-medium text-ink underline-offset-4 hover:underline">
          {item.label}
        </Link>
        <p className="mt-0.5 text-sm text-ink-soft">{item.about}</p>
      </div>
      <p className={`w-52 text-sm sm:mr-44 ${item.done ? "text-ink" : "text-ink-faint"}`}>
        {item.done === null ? "" : practisedLine(item.done)}
      </p>
    </li>
  );
}

export function JobPractice({ jdId }: { jdId: string }) {
  const rounds = useRounds(jdId);
  const history = useHistory();
  const create = useCreateSession();
  const navigate = useNavigate();
  const others = useContext(OtherPracticeContext);
  const [mode, setMode] = useState<"practice" | "mock">("practice");
  const [starting, setStarting] = useState<string | null>(null);
  const [failed, setFailed] = useState<unknown>(null);

  const open = (history.data ?? []).find((s) => s.status === "live" || s.status === "paused");

  const start = async (round: JobRound) => {
    setStarting(round.id);
    setFailed(null);
    try {
      if (open) await api.post(`/v1/interviews/${open.id}/end`, { reason: "ended_by_student" });
      const session = await create.mutateAsync({
        minutes: round.minutes,
        mode,
        jd_id: jdId,
        // The full interview is planned by M02 and the bank, as it always was.
        round: round.id === "full" ? undefined : round.id,
      });
      navigate(`/mock/${session.id}/plan`);
    } catch (error) {
      setFailed(error);
      setStarting(null);
    }
  };

  if (rounds.isPending) return <SkeletonRows rows={6} label="Loading this job's rounds" />;
  if (rounds.isError || !rounds.data) {
    return (
      <ErrorNote
        message="This job's practice page didn't load."
        detail={rounds.error instanceof Error ? rounds.error.message : undefined}
        onRetry={() => void rounds.refetch()}
      />
    );
  }

  const { data } = rounds;
  const alsoFor = others.filter((item) => !item.when || (data.measured_by ?? []).includes(item.when));
  return (
    <div className="flex flex-col gap-10">
      <PageIntro
        kicker="Practise for this job"
        title={jobTitle(data)}
        subtitle={
          data.practised > 0
            ? `You've practised for it ${times(data.practised)}. Do any of these again as often as you like.`
            : "Pick a round to start. You can do each one as often as you like."
        }
        how={
          <p>
            Each round is made when you start it, from the job description and what you have been asked before, so the
            questions are new every time. Now and then an interviewer comes back on purpose to one that didn't go well,
            and tells you so. Rounds made this way have notes but no score.
          </p>
        }
      />

      <section aria-label="Rounds for this job">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line pb-4">
          <h2 className="text-lg font-semibold text-ink">Rounds</h2>
          <div className="flex items-center gap-2" role="group" aria-label="How to practise">
            {(["practice", "mock"] as const).map((m) => (
              <button
                key={m}
                type="button"
                aria-pressed={mode === m}
                onClick={() => setMode(m)}
                className={`rounded-full border px-3 py-1 text-sm ${
                  mode === m
                    ? "border-brand-line bg-brand-soft font-medium text-brand"
                    : "border-line text-ink-soft hover:border-line-strong hover:text-ink"
                }`}
              >
                {m === "practice" ? "Practice, with hints" : "Like the real one"}
              </button>
            ))}
          </div>
        </div>
        {failed !== null && (
          <div className="pt-4">
            <StartError error={failed} onRetry={() => setFailed(null)} />
          </div>
        )}
        <ul>
          {data.rounds.map((round) => (
            <RoundRow
              key={round.id}
              round={round}
              busy={starting !== null}
              starting={starting === round.id}
              unfinished={Boolean(open)}
              onStart={() => void start(round)}
            />
          ))}
        </ul>
      </section>

      {alsoFor.length > 0 && (
        <section aria-label="Other practice">
          <div className="border-b border-line pb-4">
            <h2 className="text-lg font-semibold text-ink">Also worth practising</h2>
            <p className="mt-1 text-sm text-ink-soft">
              These aren't made from this job description. The counts are everything you've done.
            </p>
          </div>
          <ul>
            {alsoFor.map((item) => (
              <OtherRow key={item.key} item={item} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
