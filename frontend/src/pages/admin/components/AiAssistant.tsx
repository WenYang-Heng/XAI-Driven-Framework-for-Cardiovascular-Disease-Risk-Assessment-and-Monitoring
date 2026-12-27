import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardHeader } from "../../../components/ui/Card";
import { aiSummary, ringgit, seconds, share } from "../summaries";
import type { AiAssistant as AiAssistantData, BlockedReason, ChatOutcome } from "../types";
import { useAdminData } from "../useAdminData";
import { CHART, Choice, Loadable, PERIODS, Stat, SummaryNotice, Table, formatDate, legendText } from "./parts";

const outcomes: [ChatOutcome, string][] = [
  ["ai_answer", "AI answer that passed the checks"],
  ["prepared", "Prepared answer, no AI needed"],
  ["off_topic", "Off-topic, politely declined"],
  ["unavailable", "AI unavailable, prepared answer shown"],
  ["blocked", "AI answer blocked, prepared answer shown"],
  ["emergency", "Possible emergency, told to call 999"],
  ["limit_reached", "Usage limit reached, asked to wait"],
  ["error", "App error, no answer given"],
];

const blockedReasons: Record<BlockedReason, string> = {
  risk_figure: "Gave a risk figure that is not in the patient's record",
  exercise_limit: "Suggested exercise the patient's limits rule out",
  food_to_avoid: "Suggested a food the patient should avoid",
  score_explanation: "Explained the score differently from the app",
};

const featureNames = { chatbot: "Chatbot", action_plan: "Action plans" };

export function AiAssistant() {
  const [days, setDays] = useState(30);
  const { data, error, reload } = useAdminData<AiAssistantData>(`ai-assistant?days=${days}`);
  return (
    <div className="space-y-6">
      <Choice label="Period" value={days} options={PERIODS} onChange={setDays} />
      <Loadable data={data} error={error} onRetry={reload}>
        {(assistant) => <AiAssistantContent data={assistant} />}
      </Loadable>
    </div>
  );
}

function AiAssistantContent({ data }: { data: AiAssistantData }) {
  const { chat, requests, month } = data;
  const aiAnswers = chat.ai_answer + chat.blocked;
  return (
    <div className="space-y-6">
      <SummaryNotice summary={aiSummary(data)} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Possible emergencies" value={chat.emergency} detail="Told to call 999 at once" />
        <Stat label="Answers blocked" value={share(chat.blocked, aiAnswers)} detail={`${chat.blocked} of ${aiAnswers} AI chat answers`} />
        <Stat label="AI unavailable" value={share(requests.unavailable, requests.total)} detail={`${requests.unavailable} of ${requests.total} AI requests`} />
        <Stat label="Estimated cost this month" value={ringgit(month.cost_rm)} detail={month.budget_rm ? `Budget RM${month.budget_rm}` : "No budget set"} />
      </div>

      <Card className="p-6">
        <CardHeader title="How chat messages were answered" subtitle={`${chat.total} messages in the last ${data.days} days.`} />
        {chat.total ? (
          <Table narrow label="How chat messages were answered" head={["Result", "Messages", "Share"]}>
            {outcomes.map(([outcome, label]) => (
              <tr key={outcome}>
                <th scope="row" className="px-4 py-3 font-semibold text-slate-900">{label}</th>
                <td className="px-4 py-3">{chat[outcome]}</td>
                <td className="px-4 py-3 sm:w-1/3">
                  <div className="flex items-center gap-3">
                    <div className="hidden h-2 flex-1 rounded-full bg-slate-100 sm:block" aria-hidden="true">
                      <div className="h-2 rounded-full" style={{ width: `${(chat[outcome] / chat.total) * 100}%`, background: CHART.here }} />
                    </div>
                    <span className="sm:w-20 sm:text-right">{share(chat[outcome], chat.total)}</span>
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        ) : null}
      </Card>

      <Card className="p-6 print:break-inside-avoid">
        <CardHeader title="AI requests per day" subtitle="Chat answers and action plans together." />
        {requests.total ? (
          <div className="mt-5 h-72">
            <ResponsiveContainer>
              <BarChart data={data.daily} margin={{ left: -20 }}>
                <CartesianGrid vertical={false} stroke={CHART.grid} />
                <XAxis dataKey="day" tickFormatter={formatDate} minTickGap={24} tick={{ fill: CHART.ink, fontSize: 12 }} />
                <YAxis allowDecimals={false} tick={{ fill: CHART.ink, fontSize: 12 }} />
                <Tooltip labelFormatter={(value) => formatDate(String(value))} />
                <Legend formatter={legendText} />
                <Bar dataKey="answered" name="AI answer used" stackId="day" fill={CHART.here} stroke="#fff" maxBarSize={24} isAnimationActive={false} />
                <Bar dataKey="not_answered" name="Unavailable or blocked" stackId="day" fill={CHART.problem} stroke="#fff" maxBarSize={24} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : <p className="mt-4 text-sm text-slate-600">No AI requests in the last {data.days} days.</p>}
      </Card>

      <Card className="p-6">
        <CardHeader title="Why answers were blocked" subtitle="The patient was shown a prepared answer instead." />
        {data.blocked_reasons.length ? (
          <Table narrow label="Why answers were blocked" head={["Reason", "Answers"]}>
            {data.blocked_reasons.map(({ reason, count }) => (
              <tr key={reason}>
                <th scope="row" className="px-4 py-3 font-semibold text-slate-900">{blockedReasons[reason]}</th>
                <td className="px-4 py-3">{count}</td>
              </tr>
            ))}
          </Table>
        ) : <p className="mt-4 text-sm text-slate-600">No answers were blocked in the last {data.days} days.</p>}
      </Card>

      {data.features.length ? (
        <Card className="p-6">
          <CardHeader title="By feature" subtitle={`AI requests in the last ${data.days} days.`} />
          <Table label="AI requests by feature" head={["Feature", "AI requests", "Unavailable", "Typical time", "Slowest 5%", "Tokens each", "Estimated cost"]}>
            {data.features.map((row) => (
              <tr key={row.feature}>
                <th scope="row" className="px-4 py-3 font-semibold text-slate-900">{featureNames[row.feature]}</th>
                <td className="px-4 py-3">{row.requests}</td>
                <td className="px-4 py-3">{row.unavailable}</td>
                <td className="px-4 py-3">{seconds(row.typical_ms)}</td>
                <td className="px-4 py-3">{row.slow_ms === null ? "–" : `${seconds(row.slow_ms)} or more`}</td>
                <td className="px-4 py-3">{row.tokens_each?.toLocaleString("en") ?? "–"}</td>
                <td className="px-4 py-3">{ringgit(row.cost_rm)}</td>
              </tr>
            ))}
          </Table>
          <p className="mt-4 text-sm leading-6 text-slate-600">
            {data.models.length ? `Model: ${data.models.join(", ")}. ` : ""}Cost is estimated from tokens. OpenAI&apos;s bill is the exact figure.
            {data.requests_without_price ? ` ${data.requests_without_price} of these used a model with no saved price, so their cost is missing.` : ""}
            {data.features.some((row) => row.slow_ms === null) ? " A dash means there are too few answers to tell." : ""}
          </p>
        </Card>
      ) : null}

      <p className="text-sm leading-6 text-slate-600">
        Counts only. Messages, names and health details are not saved here. This page shows what the app caught. It can&apos;t show whether
        the answers it let through were medically correct.
      </p>
    </div>
  );
}
