export type Project = {
  id: string;
  title: string;
  status: string;
  original_filename?: string | null;
  duration_seconds?: number | null;
  created_at?: string | null;
};

export type SubtitleSegment = { index: number; start_seconds: number; end_seconds: number; text: string };
export type ScriptParagraph = { section: string; estimated_seconds: number; narration: string; source_times: number[] };
export type ScriptVersion = { id: string; version_number: number; title: string; content: { title: string; estimated_duration_minutes: number; paragraphs: ScriptParagraph[] }; status: string };
export type TimelineClip = { id?: string; order: number; start_seconds: number; end_seconds: number; narration_section: string; narration_text: string; purpose: string; audio_mode?: "narration" | "original_anchor" | "music_only"; original_audio_caption?: string };
export type TimelineVersion = { id: string; version_number: number; script_version_id?: string | null; timeline: { title: string; clips: TimelineClip[] }; status: string };
export type Voiceover = { id: string; source: string; original_filename: string; duration_seconds?: number | null; download_url: string };
export type MusicAsset = { id: string; source: string; original_filename: string; duration_seconds?: number | null; prompt?: string | null; download_url: string };
export type Render = { id: string; status: string; output_filename?: string | null; duration_seconds?: number | null; error_message?: string | null; download_url?: string | null; subtitle_download_url?: string | null };
export type WorkflowRun = { id: string; status: string; step: string; generation_mode: string; error_message?: string | null; created_at?: string | null; completed_at?: string | null };
export type RoughCut = { id: string; status: string; output_filename?: string | null; duration_seconds?: number | null; clip_count: number; error_message?: string | null; download_url?: string | null };
export type SceneIndex = { id: string; threshold: number; scenes: { index: number; start_seconds: number; end_seconds?: number | null; score?: number | null }[]; created_at?: string | null };

export type ProductionPackage = {
  generation_mode: string;
  summary: string;
  characters: { name: string; role: string; relationship: string }[];
  story_structure?: { phase: string; range: string; purpose: string; evidence: string }[];
  three_act_structure?: { act: string; range: string; purpose: string; evidence: string }[];
  story_points: { time: number; type: string; description: string; importance: string }[];
  commentary_plan: { hook?: string; sections?: { name: string; duration_seconds: number; goal: string }[] };
  narration_script: { title?: string; paragraphs?: ScriptParagraph[] };
  clip_matches: { narration_section: string; start_seconds: number; end_seconds: number; purpose: string; confidence: string }[];
  review: { status?: string; checks?: string[]; risks?: string[] };
};

export type Workspace = {
  phase: string;
  target_duration_seconds: number;
  output_aspect_ratio: "9:16" | "16:9" | "1:1";
  subtitle_style: { enabled: boolean; font_size: number; font_color: string; outline_color: string; outline_width: number; bottom_margin: number };
  review: Record<string, boolean>;
  scripts: ScriptVersion[];
  timelines: TimelineVersion[];
  voiceovers: Voiceover[];
  music_assets: MusicAsset[];
  renders: Render[];
};

export type ProjectDetail = Project & {
  mime_type?: string | null;
  width?: number | null;
  height?: number | null;
  has_video: boolean;
  subtitle?: SubtitleSegment[] | null;
  production_package?: ProductionPackage | null;
  latest_run?: WorkflowRun | null;
  latest_rough_cut?: RoughCut | null;
  workspace?: Workspace | null;
};
