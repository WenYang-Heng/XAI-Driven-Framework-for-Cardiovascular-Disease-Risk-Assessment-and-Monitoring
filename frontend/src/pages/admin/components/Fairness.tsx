import { useState } from "react";
import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { comparisonModels, modelLabels } from "../../domain-expert/constants";
import { studyOf } from "../../domain-expert/studies";
import type { ModelKey } from "../../domain-expert/types";
import { percent } from "../../domain-expert/utils";
import { fairnessFindings } from "../summaries";
import type { Fairness as FairnessData, FairnessGroup } from "../types";
import { useAdminData } from "../useAdminData";
import { Choice, Loadable, ShareBar, Table } from "./parts";

export function Fairness() {
  const [model, setModel] = useState<ModelKey | "">("");
  const { data, error, reload } = useAdminData<FairnessData>(model ? `fairness?model_name=${model}` : "fairness");
  return (
    <div className="space-y-6">
      <Choice<ModelKey | "">
        label="Model" value={model} onChange={setModel}
        options={[{ value: "", label: "Default model" }, ...comparisonModels.map((name) => ({ value: name, label: modelLabels[name] }))]}
      />
      <Loadable data={data} error={error} onRetry={reload}>{(fairness) => <FairnessContent data={fairness} />}</Loadable>
    </div>
  );
}

export function FairnessContent({ data }: { data: FairnessData }) {
  const findings = data.attributes.flatMap((attribute) => fairnessFindings(attribute));
  return (
    <div className="space-y-6">
      <Notice tone={findings.length ? "warning" : "success"}>
        <p className="font-semibold">
          {findings.length ? `${modelLabels[data.model_name]} does not serve every group equally` : `No clear difference between groups for ${modelLabels[data.model_name]}`}
        </p>
        {findings.length ? <ul className="mt-1 list-disc pl-5">{findings.map((finding) => <li key={finding}>{finding}</li>)}</ul> : null}
      </Notice>

      {data.attributes.map((attribute) => (
        <Card key={attribute.attribute} className="p-6">
          <CardHeader title={attribute.label} />
          <Table label={`Fairness by ${attribute.label.toLowerCase()}`} head={["Group", "People", "Events found", "False alarms", "Average predicted risk", "Had an event", "Risk estimate"]}>
            {attribute.groups.map((group) => <GroupRow key={group.group} group={group} />)}
          </Table>
        </Card>
      ))}

      <Card className="p-6 text-sm leading-6 text-slate-600">
        <CardHeader title="How to read this" />
        <ul className="mt-3 max-w-[80ch] list-disc space-y-1 pl-5">
          <li>
            <b>Events found</b> is the share of people with an event who were flagged as high risk ({percent(data.decision_threshold)} or
            more). A group is marked when it is at least {Math.round(data.sensitivity_gap_limit * 100)} points behind the best group and chance is an unlikely reason.
          </li>
          <li>Younger people and women have lower risk overall, so fewer of them reach the high-risk line. Some gap is expected even when estimates are right.</li>
          <li><b>Risk estimate</b> compares predicted risk with what happened. "Matches" means the difference could be chance.</li>
          <li>
            Based on {data.sample_size.toLocaleString("en")} people in the training study with known outcomes. Each was scored by a model
            that had not seen them ({data.folds} rounds).
          </li>
          <li>The study is from {studyOf(data.model_name).place} and its data does not include ethnicity, so this cannot show how the model does for Malaysian groups.</li>
        </ul>
      </Card>
    </div>
  );
}

const calibrationLabels = {
  in_line: ["Matches", "green"], underestimates: ["Too low", "amber"], overestimates: ["Too high", "amber"], not_enough_data: ["Too few events", "slate"],
} as const;

function GroupRow({ group }: { group: FairnessGroup }) {
  const [label, tone] = calibrationLabels[group.calibration_status];
  return (
    <tr>
      <th scope="row" className="px-4 py-3 font-semibold text-slate-900">{group.group}</th>
      <td className="px-4 py-3">{group.sample_size.toLocaleString("en")}</td>
      <td className="px-4 py-3">
        {group.sensitivity === null ? "–" : (
          <ShareBar value={group.sensitivity}>
            <span className="tabular-nums">{percent(group.sensitivity)}</span>
            {group.sensitivity_status === "misses_more" ? <Badge tone="amber" className="whitespace-nowrap">Misses more</Badge> : null}
          </ShareBar>
        )}
      </td>
      <td className="px-4 py-3">{percent(group.false_positive_rate)}</td>
      <td className="px-4 py-3">{percent(group.predicted_rate, 1)}</td>
      <td className="px-4 py-3">{percent(group.observed_rate, 1)} <span className="text-slate-600">({group.events})</span></td>
      <td className="px-4 py-3"><Badge tone={tone} className="whitespace-nowrap">{label}</Badge></td>
    </tr>
  );
}
