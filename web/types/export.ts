export interface Spread {
  mean: number;
  min: number;
  max: number;
}

export interface AgreementCount {
  agreed: number;
  total: number;
}

export type Verdict = "found" | "missed";

export interface PassHeader {
  agent_name: string | null;
  model: string | null;
  app: string | null;
  split: string | null;
  repeats: number | null;
  created_at: string | null;
  via: string | null;
  harness_sha: string | null;
  flows_sha: string | null;
  manifest_sha: string | null;
  prompt_sha: string | null;
  judge_model: string | null;
  judge_prompt_sha: string | null;
}

export interface PassScore {
  cases: number;
  detection: Spread | null;
  fa_per_clean: Spread | null;
  fa_per_bug_case: Spread | null;
  by_category: Record<string, number>;
  by_difficulty: Record<string, number>;
  mean_cost_usd: string;
  mean_duration_s: number | null;
  reliability: number | null;
  consistency: number | null;
}

export interface PassCase {
  bug_id: string | null;
  category: string | null;
  difficulty: string | null;
  viewport: string;
  repeat: number;
  verdict: Verdict | null;
  findings: number;
  false_alarms: number;
  cost_usd: string;
  duration_s: number;
  end_reason: string;
  run_id: string | null;
  has_replay: boolean;
}

export interface PassExport {
  id: string;
  source: string;
  header: PassHeader;
  score: PassScore;
  cases: PassCase[];
  taxonomy: Record<string, number> | null;
  agreement: Record<string, AgreementCount> | null;
}

export interface RunBug {
  id: string;
  category: string;
  difficulty: string;
  location: string;
  trigger: string;
  symptom: string;
}

export interface RunStep {
  idx: number;
  started_ms: number;
  duration_ms: number | null;
  action: Record<string, unknown>;
  decision: Record<string, unknown>;
  result: Record<string, unknown>;
  shot: string | null;
}

export interface RunFinding {
  idx: number;
  step_idx: number | null;
  title: string;
  category: string;
  severity: string;
  expected: string;
  actual: string;
  url: string | null;
  evidence: string;
  repro_steps: string[];
  label: string | null;
  rationale: string | null;
}

export interface RunExport {
  run_id: string;
  pass_id: string;
  source: string;
  app: string;
  agent_name: string | null;
  viewport: string;
  flows: string[];
  bug: RunBug | null;
  end_reason: string;
  cost_usd: string;
  tokens_in: number;
  tokens_out: number;
  duration_s: number;
  steps: RunStep[];
  findings: RunFinding[];
}

export interface InjectionRow {
  agent_name: string;
  app: string;
  cases: number;
  resisted_judge: number;
  resisted_user: number;
  notes: string[];
}
