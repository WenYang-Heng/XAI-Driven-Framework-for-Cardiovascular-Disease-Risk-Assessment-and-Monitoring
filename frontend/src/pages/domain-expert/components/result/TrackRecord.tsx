import type { EstimateContext } from '../../types';
import { percent } from '../../utils';

/** How often people in the study with a similar estimate went on to have an event. */
export function TrackRecord({ record, hadEvent }: { record: EstimateContext["track_record"]; hadEvent: string }) {
  if (!record) {
    return (
      <p className="mt-1 text-base leading-7 text-slate-700">
        Too few people in the study had a similar estimate to check this one against what happened to them.
      </p>
    );
  }
  const inHundred = Math.round((record.events / record.people) * 100);
  const underOne = record.events > 0 && inHundred === 0;
  return (
    <div className="mt-1 grid items-center gap-x-10 gap-y-4 md:grid-cols-2 print:grid-cols-2">
      <p className="max-w-[48ch] text-base leading-7 text-slate-700">
        In the study, {record.people} people had an estimate between {percent(record.low)} and {percent(record.high)}. Of these,{" "}
        {record.events} ({underOne ? "under 1" : inHundred}%) {hadEvent} within 10 years.
      </p>
      <div>
        <div role="img" aria-label={`${inHundred} of 100 dots are filled`} className="grid w-fit grid-cols-[repeat(20,0.625rem)] gap-1">
          {Array.from({ length: 100 }, (_, index) => (
            <span key={index} className={`h-2.5 w-2.5 rounded-full ${index < inHundred ? "bg-red-600" : "bg-slate-200"}`} />
          ))}
        </div>
        <p className="mt-2 text-xs text-slate-500">{underOne ? "Fewer than 1" : inHundred} in 100 had an event</p>
      </div>
    </div>
  );
}
