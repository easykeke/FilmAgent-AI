"use client";

import { Scissors, Save } from "lucide-react";
import { useEffect, useState } from "react";

import { api, formatTime } from "./lib";
import type { ProjectDetail, ScriptVersion, TimelineVersion } from "./types";

type PanelProps = { project: ProjectDetail; refresh: () => Promise<void>; notify: (text: string) => void; fail: (text: string) => void };

export function TimelinePanel({ project, timelines, scripts, roughCut, generateRoughCut, busy, refresh, notify, fail }: PanelProps & { timelines: TimelineVersion[]; scripts: ScriptVersion[]; roughCut: ProjectDetail["latest_rough_cut"]; generateRoughCut: () => Promise<void>; busy: boolean }) {
  const active = timelines[0];
  const [draft, setDraft] = useState(active.timeline);
  useEffect(() => setDraft(active.timeline), [active.id]);
  function update(index: number, change: Partial<typeof draft.clips[number]>) {
    const clips = [...draft.clips];
    clips[index] = { ...clips[index], ...change };
    setDraft({ ...draft, clips });
  }
  async function saveVersion() {
    try {
      await api(`/api/projects/${project.id}/timelines?script_version_id=${active.script_version_id || ""}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(draft) });
      await refresh(); notify("已保存新的时间线版本。");
    } catch (error) { fail(error instanceof Error ? error.message : "时间线保存失败"); }
  }
  return <div className="timeline-layout"><section className="panel timeline-editor"><div className="panel-heading"><div><Scissors size={18} /><h2>剪辑时间线 · V{active.version_number}</h2></div><div className="inline-actions"><button className="outline-button" disabled={!project.has_video || busy} onClick={generateRoughCut}><Scissors size={15} />自动粗剪</button><button className="small-primary" onClick={saveVersion}><Save size={15} />保存版本</button></div></div><div className="timeline-list">{[...draft.clips].sort((left, right) => left.order - right.order).map((clip, index) => <article key={clip.id || index}><span className="clip-order">{String(index + 1).padStart(2, "0")}</span><input type="number" step="0.1" value={clip.start_seconds} onChange={(event) => update(index, { start_seconds: Number(event.target.value) })} /><span>至</span><input type="number" step="0.1" value={clip.end_seconds} onChange={(event) => update(index, { end_seconds: Number(event.target.value) })} /><div><strong>{clip.narration_section || "未命名段落"}</strong><p>{clip.purpose}</p><select className="audio-mode" value={clip.audio_mode || "narration"} onChange={(event) => update(index, { audio_mode: event.target.value as "narration" | "original_anchor" | "music_only" })}><option value="narration">旁白主导</option><option value="original_anchor">原声锚点</option><option value="music_only">音乐 / 空镜</option></select>{clip.audio_mode === "original_anchor" ? <textarea value={clip.original_audio_caption || ""} placeholder="原片台词字幕（可选）" onChange={(event) => update(index, { original_audio_caption: event.target.value })} /> : <textarea value={clip.narration_text} onChange={(event) => update(index, { narration_text: event.target.value })} />}</div></article>)}</div></section><aside className="panel timeline-info"><h3>时间线摘要</h3><dl><div><dt>片段</dt><dd>{draft.clips.length}</dd></div><div><dt>素材时长</dt><dd>{formatTime(draft.clips.reduce((total, clip) => total + clip.end_seconds - clip.start_seconds, 0))}</dd></div><div><dt>原声锚点</dt><dd>{draft.clips.filter((clip) => clip.audio_mode === "original_anchor").length}</dd></div><div><dt>关联脚本</dt><dd>{scripts.find((script) => script.id === active.script_version_id)?.title || "无"}</dd></div></dl>{roughCut?.download_url && <button className="small-primary full" onClick={() => window.open(roughCut.download_url || undefined, "_blank")}><Scissors size={15} />下载自动粗剪</button>}<p className="muted">原声锚点不会生成旁白；渲染时保留原片声音，字幕改用原声台词。旁白段只保留低位环境声。</p></aside></div>;
}
