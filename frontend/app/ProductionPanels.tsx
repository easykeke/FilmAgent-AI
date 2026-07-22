"use client";

import { Bot, CheckCircle2, Download, FileText, Film, LoaderCircle, Save, Scissors, Sparkles, Upload, UsersRound, X } from "lucide-react";
import { useEffect, useState } from "react";

import { api, API_URL, formatSrtTime, formatTime } from "./lib";
import type { ProductionPackage, ProjectDetail, SceneIndex, ScriptVersion, TimelineVersion } from "./types";

const sampleSrt = `1
00:00:00,000 --> 00:00:06,000
在这个看似平静的小镇里，一封匿名信打破了所有人的生活。

2
00:00:06,000 --> 00:00:14,000
主角发现信中提到的秘密，和十年前失踪的朋友有关。

3
00:00:14,000 --> 00:00:24,000
他决定在暴雨到来前找到真相，却发现身边的人都在隐瞒。`;

type PanelProps = { project: ProjectDetail; refresh: () => Promise<void>; notify: (text: string) => void; fail: (text: string) => void };

export function SourcePanel({ project, refresh, notify, fail }: PanelProps) {
  const [editing, setEditing] = useState(!project.subtitle?.length);
  const [srt, setSrt] = useState("");
  const [transcribing, setTranscribing] = useState(false);
  const [transcriptionLanguage, setTranscriptionLanguage] = useState<"auto" | "zh" | "en">("auto");
  const [indexing, setIndexing] = useState(false);
  const [sceneIndex, setSceneIndex] = useState<SceneIndex | null>(null);
  useEffect(() => {
    setSrt(project.subtitle?.map((item) => `${item.index}\n${formatSrtTime(item.start_seconds)} --> ${formatSrtTime(item.end_seconds)}\n${item.text}`).join("\n\n") || "");
    setEditing(!project.subtitle?.length);
  }, [project.id, project.subtitle]);
  useEffect(() => {
    if (!project.has_video) { setSceneIndex(null); return; }
    api<SceneIndex | null>(`/api/projects/${project.id}/scene-index`).then(setSceneIndex).catch(() => setSceneIndex(null));
  }, [project.id, project.has_video]);
  async function transcribe() {
    setTranscribing(true);
    try { await api(`/api/projects/${project.id}/transcribe?language=${transcriptionLanguage}`, { method: "POST" }); await refresh(); notify("已根据原片音频生成字幕时间轴。"); }
    catch (error) { fail(error instanceof Error ? error.message : "字幕识别失败"); }
    finally { setTranscribing(false); }
  }
  async function indexScenes() {
    setIndexing(true);
    try { const value = await api<SceneIndex>(`/api/projects/${project.id}/scene-index?threshold=0.35`, { method: "POST" }); setSceneIndex(value); notify(`已识别 ${value.scenes.length} 个镜头切换点。`); }
    catch (error) { fail(error instanceof Error ? error.message : "镜头识别失败"); }
    finally { setIndexing(false); }
  }
  async function save() {
    try {
      await api(`/api/projects/${project.id}/subtitles`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ raw_srt: srt }) });
      await refresh();
      notify("字幕时间轴已保存。");
    } catch (error) { fail(error instanceof Error ? error.message : "字幕保存失败"); }
  }
  return <div className="workspace-grid">
    <section className="panel source-panel"><div className="panel-heading"><div><FileText size={18} /><h2>字幕时间轴</h2></div><button className="icon-button" onClick={() => setEditing(!editing)}>{editing ? <X size={16} /> : <FileText size={16} />}</button></div>
      {editing ? <div className="subtitle-editor"><textarea value={srt} onChange={(event) => setSrt(event.target.value)} placeholder="粘贴 SRT 字幕内容..." /><div className="editor-actions"><button className="text-button" onClick={() => setSrt(sampleSrt)}>填入示例</button><button className="small-primary" disabled={!srt.trim()} onClick={save}><Save size={15} />保存字幕</button></div></div> : <div className="subtitle-list">{project.subtitle?.map((segment) => <div className="subtitle-segment" key={segment.index}><time>{formatTime(segment.start_seconds)} - {formatTime(segment.end_seconds)}</time><p>{segment.text}</p></div>)}</div>}
    </section>
    <section className="stage-note"><div className="empty-icon"><Upload size={27} /></div><h2>原始素材</h2><p>{project.has_video ? "原片已就绪。可以从原片音频生成字幕，并识别镜头切换点辅助剪辑。" : "当前项目仅包含字幕。上传原片后，即可使用字幕识别、镜头识别与自动粗剪功能。"}</p><div className="media-actions"><select value={transcriptionLanguage} disabled={!project.has_video || transcribing} onChange={(event) => setTranscriptionLanguage(event.target.value as "auto" | "zh" | "en")} aria-label="识别语言"><option value="auto">自动识别中英文</option><option value="zh">中文优先</option><option value="en">英文优先</option></select><button className="outline-button" disabled={!project.has_video || transcribing} onClick={transcribe}>{transcribing ? <LoaderCircle className="spin" size={15} /> : <FileText size={15} />}识别字幕</button><button className="outline-button" disabled={!project.has_video || indexing} onClick={indexScenes}>{indexing ? <LoaderCircle className="spin" size={15} /> : <Scissors size={15} />}识别镜头</button></div>{sceneIndex && <div className="scene-summary"><strong>{sceneIndex.scenes.length} 个镜头切换点</strong><span>{sceneIndex.scenes.slice(0, 5).map((item) => formatTime(item.start_seconds)).join(" · ")}{sceneIndex.scenes.length > 5 ? " ..." : ""}</span></div>}<dl><div><dt>文件</dt><dd>{project.original_filename || "仅字幕项目"}</dd></div><div><dt>状态</dt><dd>{project.status}</dd></div><div><dt>用途</dt><dd>解说素材源</dd></div></dl></section>  </div>;
}

export function AnalysisPanel({ project, data, refresh, notify, fail }: PanelProps & { data: ProductionPackage }) {
  const [repairing, setRepairing] = useState(false);
  const phases = data.story_structure?.length ? data.story_structure : (data.three_act_structure || []).map((act) => ({ phase: act.act, range: act.range, purpose: act.purpose, evidence: act.evidence }));
  const containsLatin = (items: Record<string, unknown>[], ignored: string[] = []) => items.some((item) => Object.entries(item).some(([key, value]) => !ignored.includes(key) && /[A-Za-z]/.test(String(value || ""))));
  const incomplete = !data.characters.length || !data.story_structure?.length || phases.length < 3 || phases.length > 8 || data.story_points.length < 6 || data.story_points.length > 12 || containsLatin(data.characters) || containsLatin(phases) || containsLatin(data.story_points, ["time", "importance"]) || !data.summary.trim() || /[A-Za-z]/.test(data.summary);
  async function repair() {
    setRepairing(true);
    try {
      await api(`/api/projects/${project.id}/analysis/repair`, { method: "POST" });
      await refresh();
      notify("\u5267\u60c5\u5206\u6790\u5df2\u8865\u5168\uff0c\u539f\u6709\u811a\u672c\u3001\u65f6\u95f4\u7ebf\u548c\u65c1\u767d\u4fdd\u6301\u4e0d\u53d8\u3002");
    } catch (error) {
      fail(error instanceof Error ? error.message : "\u5267\u60c5\u5206\u6790\u8865\u5168\u5931\u8d25");
    } finally {
      setRepairing(false);
    }
  }
  return <div className="analysis-layout"><section className="panel analysis-summary"><div className="panel-heading-inline"><Bot size={18} /><h2>{"\u5267\u60c5\u5bfc\u6f14\u5206\u6790"}</h2><span className={`mode-chip ${data.generation_mode}`}>{data.generation_mode === "llm" ? "\u6a21\u578b\u751f\u6210" : "\u5f00\u53d1\u6a21\u677f"}</span>{incomplete && <button className="outline-button analysis-repair" disabled={repairing} onClick={repair}>{repairing ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}{repairing ? "\u6b63\u5728\u8865\u5168" : "\u8865\u5168\u5206\u6790"}</button>}</div><p>{data.summary}</p></section>
    <section className="panel"><h3>{"\u4eba\u7269\u5173\u7cfb"}</h3><div className="character-grid">{data.characters.map((character, index) => <article className="character" key={index}><UsersRound size={16} /><strong>{character.name}</strong><span>{character.role}</span><p>{character.relationship}</p></article>)}</div></section>
    <section className="panel"><h3>{"\u53d9\u4e8b\u5206\u5e55"}</h3><div className="act-list">{phases.map((phase, index) => <article key={index}><div className="act-count">{String(index + 1).padStart(2, "0")}</div><div><strong>{phase.phase}</strong><small>{phase.range}</small><p>{phase.purpose}</p><blockquote>{phase.evidence}</blockquote></div></article>)}</div></section>
    <section className="panel"><h3>{"\u5173\u952e\u5267\u60c5\u8282\u70b9"}</h3><div className="story-points">{data.story_points.map((point, index) => <article key={index}><time>{formatTime(point.time)}</time><span>{point.type}</span><p>{point.description}</p></article>)}</div></section>
  </div>;
}

export function ScriptPanel({ project, scripts, refresh, notify, fail }: PanelProps & { scripts: ScriptVersion[] }) {
  const active = scripts[0];
  const [draft, setDraft] = useState(active.content);
  useEffect(() => setDraft(active.content), [active.id]);
  async function saveVersion() {
    try {
      await api(`/api/projects/${project.id}/scripts`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(draft) });
      await refresh(); notify("已保存为新的脚本版本。");
    } catch (error) { fail(error instanceof Error ? error.message : "脚本保存失败"); }
  }
  return <div className="editor-layout"><aside className="version-rail"><h3>脚本版本</h3>{scripts.map((script) => <div className="version-item active" key={script.id}><strong>V{script.version_number}</strong><span>{script.title}</span></div>)}<button className="text-button" onClick={() => window.open(`${API_URL}/api/projects/${project.id}/export/script`, "_blank")}><Download size={14} />导出脚本</button></aside>
    <section className="panel script-editor"><div className="panel-heading"><div><FileText size={18} /><h2>解说文案 · V{active.version_number}</h2></div><button className="small-primary" onClick={saveVersion}><Save size={15} />保存新版本</button></div><label className="field-label">标题<input value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label><div className="script-lines">{draft.paragraphs.map((paragraph, index) => <article key={index}><div className="script-meta"><input value={paragraph.section} onChange={(event) => { const paragraphs = [...draft.paragraphs]; paragraphs[index] = { ...paragraph, section: event.target.value }; setDraft({ ...draft, paragraphs }); }} /><span>{paragraph.estimated_seconds}s</span></div><textarea value={paragraph.narration} onChange={(event) => { const paragraphs = [...draft.paragraphs]; paragraphs[index] = { ...paragraph, narration: event.target.value }; setDraft({ ...draft, paragraphs }); }} /><div className="source-time">来源 {paragraph.source_times.map(formatTime).join(" / ") || "待标注"}</div></article>)}</div></section>
  </div>;
}

export function TimelinePanel({ project, timelines, scripts, roughCut, generateRoughCut, busy, refresh, notify, fail }: PanelProps & { timelines: TimelineVersion[]; scripts: ScriptVersion[]; roughCut: ProjectDetail["latest_rough_cut"]; generateRoughCut: () => Promise<void>; busy: boolean }) {
  const active = timelines[0];
  const [draft, setDraft] = useState(active.timeline);
  useEffect(() => setDraft(active.timeline), [active.id]);
  async function saveVersion() {
    try {
      await api(`/api/projects/${project.id}/timelines?script_version_id=${active.script_version_id || ""}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(draft) });
      await refresh(); notify("已保存为新的时间线版本。");
    } catch (error) { fail(error instanceof Error ? error.message : "时间线保存失败"); }
  }
  return <div className="timeline-layout"><section className="panel timeline-editor"><div className="panel-heading"><div><Scissors size={18} /><h2>剪辑时间线 · V{active.version_number}</h2></div><div className="inline-actions"><button className="outline-button" disabled={!project.has_video || busy} onClick={generateRoughCut}><Scissors size={15} />自动粗剪</button><button className="small-primary" onClick={saveVersion}><Save size={15} />保存版本</button></div></div><div className="timeline-list">{[...draft.clips].sort((left, right) => left.order - right.order).map((clip, index) => <article key={clip.id || index}><span className="clip-order">{String(index + 1).padStart(2, "0")}</span><input type="number" step="0.1" value={clip.start_seconds} onChange={(event) => { const clips = [...draft.clips]; clips[index] = { ...clip, start_seconds: Number(event.target.value) }; setDraft({ ...draft, clips }); }} /><span>至</span><input type="number" step="0.1" value={clip.end_seconds} onChange={(event) => { const clips = [...draft.clips]; clips[index] = { ...clip, end_seconds: Number(event.target.value) }; setDraft({ ...draft, clips }); }} /><div><strong>{clip.narration_section || "未命名段落"}</strong><p>{clip.purpose}</p><textarea value={clip.narration_text} onChange={(event) => { const clips = [...draft.clips]; clips[index] = { ...clip, narration_text: event.target.value }; setDraft({ ...draft, clips }); }} /></div></article>)}</div></section>
    <aside className="panel timeline-info"><h3>时间线摘要</h3><dl><div><dt>片段</dt><dd>{draft.clips.length}</dd></div><div><dt>总时长</dt><dd>{formatTime(draft.clips.reduce((total, clip) => total + clip.end_seconds - clip.start_seconds, 0))}</dd></div><div><dt>关联脚本</dt><dd>{scripts.find((script) => script.id === active.script_version_id)?.title || "无"}</dd></div></dl>{roughCut?.download_url && <button className="small-primary full" onClick={() => window.open(`${API_URL}${roughCut.download_url}`, "_blank")}><Download size={15} />下载自动粗剪</button>}<p className="muted">自动粗剪用于快速检查叙事节奏；最终成片将使用本时间线重新渲染。</p></aside>
  </div>;
}
