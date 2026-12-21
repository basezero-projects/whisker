export type Status = "pending" | "done" | "error";
export type Phase = "queued" | "downloading" | "loading model" | "transcribing" | null;

export interface Segment {
  start: number;
  end: number;
  text: string;
  words?: Array<{ start: number; end: number; text: string }>;
}

export interface Tag {
  id: number;
  name: string;
}

export interface TagWithCount extends Tag {
  transcript_count: number;
  created_at: string;
}

export interface TagRule {
  id: number;
  tag_id: number;
  tag_name: string;
  keyword: string;
  created_at: string;
}

export interface ApplyRulesSummary {
  transcripts_scanned: number;
  transcripts_tagged: number;
  tag_assignments_added: number;
}

export interface Transcript {
  id: number;
  url: string;
  title: string | null;
  status: Status;
  phase: Phase;
  progress?: number | null;
  duration: number | null;
  text: string | null;
  segments: Segment[] | null;
  error: string | null;
  created_at: string;
  tags: Tag[];
  audio_path: string | null;
}

export interface TranscriptRow {
  id: number;
  url: string;
  title: string | null;
  status: Status;
  phase: Phase;
  duration: number | null;
  created_at: string;
  tags: Tag[];
}

export type VisualTranscriptStatus = "none" | "pending" | "processing" | "done" | "error";

export interface VisualTranscriptImage {
  timestamp: number;
  segment_start: number;
  segment_index: number;
  file: string;
  url: string;
  reason: string;
}

export interface VisualTranscriptResult {
  status: VisualTranscriptStatus;
  phase: string | null;
  error: string | null;
  images: VisualTranscriptImage[];
  warning?: string | null;
}

export interface VisualTranscriptExport {
  markdown_path: string;
  export_dir: string;
  image_count: number;
}

export interface SearchHit extends TranscriptRow {
  snippet: string; // may contain <mark>…</mark> tags
  rank: number;
}

export interface PlaylistItem {
  url: string;
  title: string;
  duration: number | null;
  existing_id: number | null;
}

export interface PlaylistPreview {
  title: string;
  uploader: string;
  count: number;
  items: PlaylistItem[];
}

export interface PlaylistSubmitResult {
  queued: number;
  skipped: number;
  skipped_ids: number[];
  tag_id: number | null;
}

export type TranscribeResponse =
  | { id: number; status: string; duplicate: false }
  | (Transcript & { duplicate: true });

export interface ModelOption {
  id: string;
  label: string;
  size_gb: number;
  en_only: boolean;
  metal_compute?: "bfloat16" | "8bit";
  note: string;
}

export interface ComputeOption {
  id: string;
  label: string;
  note: string;
}

export type TranscriptionDevice = "cuda" | "mps" | "cpu";

export interface AppSettings {
  model: string;
  device: "auto" | TranscriptionDevice;
  compute: string;
  resolved_device: TranscriptionDevice;
  resolved_compute: string;
  auto_device: TranscriptionDevice;
  model_catalog: ModelOption[];
  compute_catalog: ComputeOption[];
}

export interface MediaAskTimestamp {
  seconds: number;
  label: string;
}

export interface MediaAskResult {
  answer: string;
  timestamps: MediaAskTimestamp[];
}
