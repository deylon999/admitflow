import type { CatalogProgram } from '../../catalog/types';

export type MatchStatus = 'eligible' | 'ineligible' | 'unknown';
export type MatchOptionState = 'passed' | 'failed' | 'missing' | 'unknown';
export type MatchTestState = 'passed' | 'failed' | 'unknown';

export type MatchReason = {
  code: string;
  message: string;
  testPosition: number | null;
  subject: string | null;
  score: number | null;
  minScore: number | null;
};

export type MatchOption = {
  subject: string;
  title: string;
  minScore: number | null;
  providedScore: number | null;
  state: MatchOptionState;
};

export type MatchTest = {
  position: number;
  kind: 'required' | 'additional';
  options: MatchOption[];
  state: MatchTestState;
};

export type MatchItem = {
  program: CatalogProgram;
  status: MatchStatus;
  reasons: MatchReason[];
  tests: MatchTest[];
};

export type MatchResponse = {
  modelVersion: 'exam-match-v1';
  year: number;
  items: MatchItem[];
  total: number;
  assumptions: string[];
  disclaimer: string;
  officialResultAvailable: false;
};
