import { useEffect, useState } from 'react';
import { Database, ShieldCheck } from 'lucide-react';
import type { GlobalShapExplanation, ModelKey, ModelPerformance } from '../types';
import { modelLabels } from '../constants';
import { studyOf, TEHRAN_MODEL } from '../studies';
import { ApiError, modelApi } from '../api';
import { Card } from '../../../components/ui/Card';
import { MetricCard, ModelPerformancePanel } from './Shared';
import { GlobalShapPanel } from './Xai';

export function ModelEvidence() {
  const [defaultModel, setDefaultModel] = useState<ModelKey | null>(null);
  const [performance, setPerformance] = useState<ModelPerformance | null>(null);
  const [globalShap, setGlobalShap] = useState<GlobalShapExplanation | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [metricsError, setMetricsError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    async function load() {
      const model = await modelApi.list().then((body) => body.default_model).catch(() => TEHRAN_MODEL);
      if (!current) {
        return;
      }
      setDefaultModel(model);
      await Promise.all([
        modelApi.metrics(model).then(setPerformance).catch((caught: ApiError) => setMetricsError(caught.message)),
        // A 404 just means global SHAP hasn't been generated yet; the panel explains how.
        modelApi.globalShap(model).then(setGlobalShap).catch(() => setGlobalShap(null)),
      ]);
      if (current) {
        setIsLoading(false);
      }
    }
    load();
    return () => {
      current = false;
    };
  }, []);

  const modelLabel = defaultModel ? modelLabels[defaultModel] : "Loading…";
  const study = studyOf(defaultModel ?? TEHRAN_MODEL);

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2">
        <MetricCard icon={ShieldCheck} label="Model in use" value={modelLabel} detail="Set by admin" tone="purple" />
        <MetricCard icon={Database} label="Trained on" value={study.name} detail={study.trainedOn} tone="slate" />
      </div>
      <ModelPerformancePanel modelLabel={modelLabel} performance={performance} isLoading={isLoading} error={metricsError} />
      <GlobalShapPanel globalShap={globalShap} isLoading={isLoading} />
      <Card className="p-6 text-sm leading-6 text-slate-600">
        <h3 className="text-base font-bold text-slate-950">Known limitations</h3>
        <ul className="mt-3 list-disc space-y-1 pl-5">
          {study.limitations.map((item) => <li key={item}>{item}</li>)}
        </ul>
      </Card>
    </div>
  );
}
