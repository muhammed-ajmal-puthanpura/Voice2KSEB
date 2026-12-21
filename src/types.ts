export type Lang = 'en' | 'ml';

export interface CategoryMeta {
  id: string;
  code: string;
  icon: string;
  color: string;
  softColor: string;
  nameEn: string;
  shortEn: string;
  nameMl: string;
  subMl: string;
  deptEn: string;
  deptMl: string;
  defaultPriority: string;
  slaMode: string;
  slaText: string;
  consumerIdPolicy: 'helpful' | 'optional' | 'required' | 'service' | string;
  consumerIdNoteEn: string;
  consumerIdNoteMl: string;
  requiresLocation: boolean;
  shortReasonEn: string;
  tagsEn: string[];
}

export interface DistrictItem {
  id: string;
  ml: string;
}

export interface GateItem {
  id: string;
  titleEn: string;
  titleMl: string;
  status: 'passed' | 'warning' | 'action' | 'emergency' | 'review' | 'pending' | 'confirmed_user' | string;
  detailEn: string;
  detailMl: string;
}

export interface Advisory {
  tone: 'info' | 'warning' | 'danger' | string;
  titleEn: string;
  bodyEn: string;
  titleMl: string;
  bodyMl: string;
}

export interface ScoreItem {
  id: string;
  code: string;
  nameEn: string;
  shortEn: string;
  nameMl: string;
  color: string;
  icon: string;
  probability: number;
  isSelected: boolean;
}

export interface ClassificationResult {
  transcript: string;
  latencyMs?: number;
  language: { code: string; labelEn: string; labelMl: string; confidence: number };
  categoryId: string;
  modelCategoryId: string;
  category: CategoryMeta;
  wasOverridden: boolean;
  isManualSelection: boolean;
  confidence: number;
  confidenceBand: 'high' | 'medium' | 'low' | string;
  margin: number;
  scores: ScoreItem[];
  scorerBreakdown: {
    rulesTop: { id: string; label: string; score: number }[];
    modelTop: { id: string; label: string; score: number }[];
    rulesAgreeWithModel: boolean;
    safetyLockApplied: boolean;
    rulePriorityApplied: boolean;
    modelReferences: string[];
    matchedSignals: string[];
    flags: { paidAndDisconnected: boolean; premisesOnly: boolean; neighbourhood: boolean };
  };
  entities: Record<string, string>;
  rawFlags: { heardInvalidConsumer: boolean; heardDigits: string };
  ambiguity: {
    needed: boolean;
    outOfScope?: boolean;
    reasonEn: string;
    reasonMl: string;
    promptEn: string;
    promptMl: string;
    options: string[];
    resolvedByCaller: boolean;
  };
  advisories: Advisory[];
  warnings: { code: string; textEn: string; textMl: string }[];
  sla: { labelEn: string; labelMl: string; hours: number; basis: string; ref: string };
  priority: string;
  safety: {
    isEmergency: boolean;
    lifeThreat: boolean;
    signals: string[];
    helpline: string;
    lifeHelpline: string;
    adjacentHazardMentioned: boolean;
  };
  validation: {
    hasLocation: boolean;
    hasConsumerId: boolean;
    consumerStatus: string;
    phoneValid: boolean;
    canConfirm: boolean;
    blockers: string[];
    blockersEn: string[];
    blockersMl: string[];
    readyForOfficialFiling: boolean;
    needsConsumerForDirectFiling: boolean;
  };
  gates: GateItem[];
  summaryEn: string;
  summaryMl: string;
  readbackEn: string;
  readbackMl: string;
}

export interface LedgerEventItem {
  seq: number;
  ts: string;
  type: string;
  actor: string;
  summary: string;
  meta: Record<string, unknown>;
  hash: string;
  prevHash: string;
}

export interface IntakeRecord {
  id: string;
  intakeId: string;
  refNo: number;
  transcript: string;
  transcriptHash: string;
  categoryId: string;
  modelCategoryId: string;
  confidence: number;
  initialConfidence: number;
  priority: string;
  status: string;
  district: string;
  landmark: string;
  entities: Record<string, string>;
  wasOverridden: boolean;
  clarified: boolean;
  confirmation: { method: string; phrase: string; confirmedAt: string };
  officialRef: string;
  officialChannel: string;
  note: string;
  source: 'live' | 'sample' | string;
  audioId: string;
  languageLabel: string;
  readbackEn: string;
  readbackMl: string;
  createdAt: string;
  updatedAt: string;
  events?: LedgerEventItem[];
  catMeta?: CategoryMeta;
  sla?: { labelEn: string; labelMl: string; hours: number; basis: string; ref: string };
  officialMessage?: string;
  officialSms?: string;
}

export interface StatsData {
  total: number;
  liveCount: number;
  sampleCount: number;
  last24h: number;
  confirmedCount: number;
  avgConfidence: number;
  reviewQueue: number;
  safetyCount: number;
  idPending: number;
  byCategory: { id: string; shortEn: string; nameMl: string; color: string; count: number; liveCount: number }[];
  byStatus: Record<string, number>;
  topDistricts: { district: string; count: number }[];
}

export interface LedgerVerifyData {
  intact: boolean;
  totalBlocks?: number;
  checkedBlocks?: number;
  headHash?: string;
  headHashShort?: string;
  brokenAt?: number;
  checkedAt: string;
  message?: string;
}

export interface MetaData {
  categories: CategoryMeta[];
  districts: DistrictItem[];
  officialChannels: Record<string, string>;
}

export interface SampleClip {
  id: string;
  titleEn: string;
  titleMl: string;
  langTag: string;
  tagColor: string;
  speechLang: 'ml-IN' | 'en-IN';
  durationLabel: string;
  transcript: string;
  hintEn: string;
  accent: string;
}
