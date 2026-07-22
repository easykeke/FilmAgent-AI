"use client";

import { Bot, Check, CheckCircle2, Download, FileAudio, FileText, Film, LoaderCircle, Music2, Play, Plus, Save, Sparkles, Upload, X } from "lucide-react";
import { ChangeEvent, FormEvent, useEffect, useState } from "react";

import { api, API_URL, formatTime } from "./lib";
import type { ProjectDetail, Workspace } from "./types";

type PanelProps = { project: ProjectDetail; workspace: Workspace; refresh: () => Promise<void>; notify: (text: string) => void; fail: (text: string) => void };
type VoiceoverJob = { id: string; timeline_version_id: string; status: "queued" | "processing" | "completed" | "failed"; voiceover_asset_id?: string | null; error_message?: string | null; progress?: { current_segment?: number; total_segments?: number; completed_segments?: number; cache_hits?: number; state?: string } };

export function VoicePanel({ project, workspace, refresh, notify, fail }: PanelProps) {
  const [uploading, setUploading] = useState(false);
  const [generatingVoice, setGeneratingVoice] = useState(false);
  const [voiceJobs, setVoiceJobs] = useState<VoiceoverJob[]>([]);
  const [generatingMusic, setGeneratingMusic] = useState(false);
  const [style, setStyle] = useState(workspace.subtitle_style);
  const [musicPrompt, setMusicPrompt] = useState("Cinematic instrumental background music, restrained, no vocals, supports Chinese commentary");
  const timeline = workspace.timelines[0]?.id || "";
  const activeVoiceJob = voiceJobs.find((job) => job.timeline_version_id === timeline && (job.status === "queued" || job.status === "processing"));
  const latestVoiceJob = voiceJobs.find((job) => job.timeline_version_id === timeline);
  const hasAutoVoiceover = workspace.voiceovers.some((voice) => voice.source === "t2a_auto");
  const failedVoiceJob = !hasAutoVoiceover && latestVoiceJob?.status === "failed" ? latestVoiceJob : null;
  useEffect(() => setStyle(workspace.subtitle_style), [workspace]);
  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const next = await api<VoiceoverJob[]>(`/api/projects/${project.id}/voiceover-jobs`);
        if (alive) setVoiceJobs(next);
      } catch { if (alive) setVoiceJobs([]); }
    };
    poll();
    const timer = window.setInterval(poll, 3000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [project.id]);
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const audio = event.target.files?.[0];
    if (!audio) return;
    setUploading(true);
    try {
      const body = new FormData(); body.set("audio", audio);
      if (workspace.scripts[0]) body.set("script_version_id", workspace.scripts[0].id);
      await api(`/api/projects/${project.id}/voiceovers`, { method: "POST", body });
      await refresh(); notify("旁白音频已上传。");
    } catch (error) { fail(error instanceof Error ? error.message : "旁白上传失败"); } finally { setUploading(false); }
  }
  async function generateVoice() {
    if (!timeline || activeVoiceJob) return;
    setGeneratingVoice(true);
    try {
      const job = await api<VoiceoverJob>(`/api/projects/${project.id}/voiceovers/generate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ timeline_version_id: timeline }) });
      setVoiceJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      if (job.status === "completed") {
        await refresh();
        notify("已找到这条时间线的完整自动旁白，直接复用现有音频。");
      } else {
        notify("自动旁白任务已开始。切换页面或刷新不会中断，同一时间线不会重复提交。");
      }
    } catch (error) { fail(error instanceof Error ? error.message : "自动旁白生成失败"); } finally { setGeneratingVoice(false); }
  }
  async function generateMusic() {
    if (!timeline) return;
    setGeneratingMusic(true);
    try {
      await api(`/api/projects/${project.id}/music/generate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ timeline_version_id: timeline, prompt: musicPrompt }) });
      await refresh(); notify("自动配乐已生成，并已匹配成片时长。");
    } catch (error) { fail(error instanceof Error ? error.message : "配乐生成失败"); } finally { setGeneratingMusic(false); }
  }
  async function saveStyle() {
    try {
      await api(`/api/projects/${project.id}/workspace`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ subtitle_style: style, phase: "voiceover" }) });
      await refresh(); notify("字幕样式已保存。");
    } catch (error) { fail(error instanceof Error ? error.message : "字幕样式保存失败"); }
  }
  return <div className="voice-layout"><section className="panel audio-workflow"><div className="panel-heading"><div><FileAudio size={18} /><h2>旁白音频</h2></div><button className="small-primary" disabled={!timeline || generatingVoice || Boolean(activeVoiceJob)} onClick={generateVoice}>{generatingVoice || activeVoiceJob ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}生成自动旁白</button></div>{activeVoiceJob && <div className="job-status"><LoaderCircle className="spin" size={16} /><span>{activeVoiceJob.progress?.total_segments ? `自动旁白正在生成：第 ${activeVoiceJob.progress.current_segment || 0}/${activeVoiceJob.progress.total_segments} 段，已完成 ${activeVoiceJob.progress.completed_segments || 0} 段，缓存命中 ${activeVoiceJob.progress.cache_hits || 0} 段。` : "自动旁白正在后台准备。可以切换页面或刷新；相同时间线不会重复提交。"}</span></div>}{failedVoiceJob && <p className="job-error">{failedVoiceJob.error_message}</p>}<p className="panel-note">自动旁白逐段对应剪辑时间线，并被拉伸或补齐到每个镜头的交付时长。</p><label className="upload-zone"><input type="file" accept="audio/mpeg,audio/wav,audio/mp4,audio/aac,audio/flac,audio/ogg" onChange={upload} /><FileAudio size={25} /><strong>{uploading ? "正在上传..." : "上传录制旁白或 TTS 音频"}</strong><span>支持 MP3、WAV、M4A、AAC、FLAC、OGG</span></label><div className="asset-list">{workspace.voiceovers.length ? workspace.voiceovers.map((voice) => <article key={voice.id}><FileAudio size={17} /><div><strong>{voice.original_filename}</strong><span>{voice.source === "t2a_auto" ? "自动生成 · " : "手动上传 · "}{voice.duration_seconds ? formatTime(voice.duration_seconds) : "时长待检测"}</span></div><button className="icon-button" onClick={() => window.open(`${API_URL}${voice.download_url}`, "_blank")} title="下载音频"><Download size={16} /></button></article>) : <p className="muted">还没有旁白。先生成时间线，再生成自动旁白或上传音频。</p>}</div></section>
    <section className="panel style-panel"><div className="panel-heading"><div><FileText size={18} /><h2>字幕样式</h2></div><button className="small-primary" onClick={saveStyle}><Save size={15} />保存</button></div><label className="switch-line"><input type="checkbox" checked={style.enabled} onChange={(event) => setStyle({ ...style, enabled: event.target.checked })} />烧录字幕</label><label>字号<input type="number" min="12" max="72" value={style.font_size} onChange={(event) => setStyle({ ...style, font_size: Number(event.target.value) })} /></label><div className="swatches"><label>文字<input type="color" value={`#${style.font_color}`} onChange={(event) => setStyle({ ...style, font_color: event.target.value.slice(1).toUpperCase() })} /></label><label>描边<input type="color" value={`#${style.outline_color}`} onChange={(event) => setStyle({ ...style, outline_color: event.target.value.slice(1).toUpperCase() })} /></label></div><label>描边宽度<input type="range" min="0" max="8" value={style.outline_width} onChange={(event) => setStyle({ ...style, outline_width: Number(event.target.value) })} /></label><label>底部边距<input type="range" min="0" max="200" value={style.bottom_margin} onChange={(event) => setStyle({ ...style, bottom_margin: Number(event.target.value) })} /></label><div className="subtitle-preview" style={{ color: `#${style.font_color}`, textShadow: `${style.outline_width}px ${style.outline_width}px 0 #${style.outline_color}` }}>这里是解说字幕预览</div></section>
    <section className="panel music-panel"><div className="panel-heading"><div><Music2 size={18} /><h2>背景配乐</h2></div><button className="small-primary" disabled={!timeline || generatingMusic} onClick={generateMusic}>{generatingMusic ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}生成配乐</button></div><label className="music-prompt">配乐提示词<input value={musicPrompt} onChange={(event) => setMusicPrompt(event.target.value)} /></label><div className="asset-list">{workspace.music_assets.length ? workspace.music_assets.map((music) => <article key={music.id}><Music2 size={17} /><div><strong>{music.original_filename}</strong><span>{music.duration_seconds ? `${formatTime(music.duration_seconds)} · ` : ""}music-2.6</span></div><button className="icon-button" onClick={() => window.open(`${API_URL}${music.download_url}`, "_blank")} title="下载配乐"><Download size={16} /></button></article>) : <p className="muted">生成的配乐会自动循环或裁切到最终成片时长。</p>}</div></section>
  </div>;
}

export function DeliveryPanel({ project, workspace, refresh, notify, fail }: PanelProps) {
  const [timeline, setTimeline] = useState(workspace.timelines[0]?.id || "");
  const [voice, setVoice] = useState(workspace.voiceovers.find((item) => item.source === "t2a_auto")?.id || "");
  const [music, setMusic] = useState(workspace.music_assets[0]?.id || "");
  const [musicVolume, setMusicVolume] = useState(0.16);
  const [subtitles, setSubtitles] = useState(true);
  const [maskSourceSubtitles, setMaskSourceSubtitles] = useState(true);
  const [ratio, setRatio] = useState(workspace.output_aspect_ratio);
  const [rendering, setRendering] = useState(false);
  useEffect(() => { setTimeline(workspace.timelines[0]?.id || ""); setVoice(workspace.voiceovers.find((item) => item.source === "t2a_auto")?.id || workspace.voiceovers[0]?.id || ""); setMusic(workspace.music_assets[0]?.id || ""); setRatio(workspace.output_aspect_ratio); }, [workspace]);
  async function render() {
    setRendering(true);
    try {
      await api(`/api/projects/${project.id}/workspace`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ output_aspect_ratio: ratio, phase: "delivery" }) });
      await api(`/api/projects/${project.id}/renders`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ timeline_version_id: timeline, voiceover_asset_id: voice || null, music_asset_id: music || null, music_volume: musicVolume, include_subtitles: subtitles, mask_source_subtitles: maskSourceSubtitles }) });
      await refresh(); notify("最终成片已渲染完成。");
    } catch (error) { fail(error instanceof Error ? error.message : "成片渲染失败"); } finally { setRendering(false); }
  }
  return <div className="delivery-layout"><section className="panel render-form"><div className="panel-heading"><div><Film size={18} /><h2>最终成片渲染</h2></div></div><label>时间线<select value={timeline} onChange={(event) => setTimeline(event.target.value)}>{workspace.timelines.map((item) => <option key={item.id} value={item.id}>V{item.version_number} · {item.timeline.title}</option>)}</select></label><label>旁白音频<select value={voice} onChange={(event) => setVoice(event.target.value)}><option value="">保留原片声音</option>{workspace.voiceovers.map((item) => <option key={item.id} value={item.id}>{item.source === "t2a_auto" ? "自动旁白 · " : "上传音频 · "}{item.original_filename}</option>)}</select></label><label>背景配乐<select value={music} onChange={(event) => setMusic(event.target.value)}><option value="">不添加配乐</option>{workspace.music_assets.map((item) => <option key={item.id} value={item.id}>{item.original_filename}</option>)}</select></label>{music && <label>配乐音量 <output>{Math.round(musicVolume * 100)}%</output><input type="range" min="0" max="0.5" step="0.01" value={musicVolume} onChange={(event) => setMusicVolume(Number(event.target.value))} /></label>}<label>画幅<select value={ratio} onChange={(event) => setRatio(event.target.value as "9:16" | "16:9" | "1:1")}><option value="9:16">9:16 竖版</option><option value="16:9">16:9 横版</option><option value="1:1">1:1 方形</option></select></label><label className="switch-line"><input type="checkbox" checked={subtitles} onChange={(event) => setSubtitles(event.target.checked)} />烧录解说字幕</label><label className="switch-line"><input type="checkbox" checked={maskSourceSubtitles} onChange={(event) => setMaskSourceSubtitles(event.target.checked)} />模糊处理原片底部字幕</label><button className="generate-button full" disabled={!project.has_video || !timeline || rendering} onClick={render}>{rendering ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />}渲染最终成片</button><p className="muted">自动旁白优先覆盖原片声音；配乐会与旁白混音。两者都按选择的时间线交付。</p></section>
    <section className="panel delivery-list"><div className="panel-heading"><div><Download size={18} /><h2>交付文件</h2></div></div>{workspace.renders.length ? workspace.renders.map((item) => <article key={item.id}><Film size={18} /><div><strong>{item.output_filename || "渲染任务"}</strong><span>{item.status === "completed" ? `${formatTime(item.duration_seconds)} · 已完成` : item.error_message || item.status}</span></div>{item.download_url && <div className="inline-actions"><button className="icon-button" onClick={() => window.open(`${API_URL}${item.download_url}`, "_blank")} title="下载 MP4"><Download size={16} /></button>{item.subtitle_download_url && <button className="text-button" onClick={() => window.open(`${API_URL}${item.subtitle_download_url}`, "_blank")}>SRT</button>}</div>}</article>) : <p className="muted">还没有成片。生成或选择旁白和配乐后开始渲染。</p>}</section>
  </div>;
}

export function ReviewPanel({ project, workspace, refresh, notify, fail }: PanelProps) {
  const [checks, setChecks] = useState(workspace.review);
  useEffect(() => setChecks(workspace.review), [workspace]);
  const labels: Record<string, string> = { facts_checked: "剧情事实与人物关系已核验", script_approved: "解说稿节奏与措辞已确认", timeline_checked: "镜头与旁白对应关系已检查", rights_confirmed: "已确认素材与发布权利", delivery_approved: "成片已试听、试看并可发布" };
  async function save() {
    try { await api(`/api/projects/${project.id}/workspace`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ review: checks, phase: "review" }) }); await refresh(); notify(Object.values(checks).every(Boolean) ? "审核已全部通过，可以发布。" : "审核状态已保存。"); }
    catch (error) { fail(error instanceof Error ? error.message : "审核保存失败"); }
  }
  return <div className="review-page"><section className="panel"><div className="panel-heading"><div><CheckCircle2 size={18} /><h2>人工审核与发布确认</h2></div><button className="small-primary" onClick={save}><Save size={15} />保存审核</button></div><div className="review-list">{Object.entries(labels).map(([key, label]) => <label key={key}><input type="checkbox" checked={Boolean(checks[key])} onChange={(event) => setChecks({ ...checks, [key]: event.target.checked })} /><span><Check size={16} />{label}</span></label>)}</div></section><section className="panel release-summary"><h3>发布状态</h3><strong>{Object.values(checks).every(Boolean) ? "可发布" : "等待审核"}</strong><p>平台规则、版权、事实准确性与最终画面均由创作者人工负责。系统保留脚本、时间线、旁白和成片的版本记录。</p></section></div>;
}

export function CreateModal({ close, created, fail }: { close: () => void; created: (id: string) => Promise<void>; fail: (text: string) => void }) {
  const [title, setTitle] = useState(""); const [video, setVideo] = useState<File | null>(null); const [videoUrl, setVideoUrl] = useState(""); const [subtitle, setSubtitle] = useState<File | null>(null); const [rights, setRights] = useState(false); const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) { event.preventDefault(); setBusy(true); try { const body = new FormData(); body.set("title", title); body.set("rights_confirmed", String(rights)); if (video) body.set("video", video); if (videoUrl.trim()) body.set("video_url", videoUrl.trim()); if (subtitle) body.set("subtitle_file", subtitle); const project = await api<ProjectDetail>("/api/projects", { method: "POST", body }); await created(project.id); } catch (error) { fail(error instanceof Error ? error.message : "创建项目失败"); } finally { setBusy(false); } }
  return <div className="modal-backdrop"><form className="modal" onSubmit={submit}><div className="modal-header"><div><h2>新建影视解说项目</h2><p>项目内会保存分析、脚本、时间线、旁白和成片的全部版本。</p></div><button type="button" className="icon-button" onClick={close}><X size={18} /></button></div><label>项目名称<input autoFocus required value={title} onChange={(event) => setTitle(event.target.value)} placeholder="例如：电影名 12 分钟解说" /></label><label className="upload-field"><span>本地视频 <em>可选</em></span><input type="file" accept="video/*" onChange={(event) => { setVideo(event.target.files?.[0] || null); if (event.target.files?.[0]) setVideoUrl(""); }} /><div><Upload size={18} />{video?.name || "选择视频文件"}</div></label><label className="url-field"><span>视频链接 <em>可选</em></span><input type="url" value={videoUrl} disabled={Boolean(video)} onChange={(event) => setVideoUrl(event.target.value)} placeholder="https://example.com/authorized-video.mp4" /><small>上传本地视频或填写可访问的 HTTP(S) 视频链接，二选一即可。</small></label><label className="upload-field"><span>SRT 字幕 <em>可选</em></span><input type="file" accept=".srt,text/plain" onChange={(event) => setSubtitle(event.target.files?.[0] || null)} /><div><FileText size={18} />{subtitle?.name || "选择字幕文件"}</div></label><label className="checkbox"><input type="checkbox" checked={rights} onChange={(event) => setRights(event.target.checked)} /><span>我确认拥有处理、分析和后续使用该视频所需的合法权利。</span></label><div className="modal-actions"><button type="button" className="text-button" onClick={close}>取消</button><button className="small-primary" disabled={!title || !rights || busy}>{busy ? <LoaderCircle className="spin" size={15} /> : <Plus size={15} />}创建项目</button></div></form></div>;
}

export function SettingsPanel({ notify, fail }: { notify: (text: string) => void; fail: (text: string) => void }) {
  const [settings, setSettings] = useState<{ llm_base_url: string; llm_model: string; api_key_configured: boolean; temperature: number } | null>(null); const [token, setToken] = useState(""); const [apiKey, setApiKey] = useState("");
  async function load(current = token) { try { setSettings(await api("/api/admin/settings", { headers: current ? { "X-Admin-Token": current } : {} })); } catch (error) { fail(error instanceof Error ? error.message : "无法读取模型设置"); } }
  useEffect(() => { const stored = localStorage.getItem("filmagent-admin-token") || ""; setToken(stored); load(stored); }, []);
  async function save(event: FormEvent) { event.preventDefault(); if (!settings) return; try { localStorage.setItem("filmagent-admin-token", token); const value = await api<typeof settings>("/api/admin/settings", { method: "PUT", headers: { "Content-Type": "application/json", ...(token ? { "X-Admin-Token": token } : {}) }, body: JSON.stringify({ ...settings, api_key: apiKey || undefined }) }); setSettings(value); setApiKey(""); notify("模型设置已保存。密钥仅在服务端加密保存。"); } catch (error) { fail(error instanceof Error ? error.message : "模型设置保存失败"); } }
  return <div className="settings-page"><header className="topbar"><div><div className="eyebrow">系统管理</div><h1>模型设置</h1></div></header>{settings && <form className="settings-form panel" onSubmit={save}><div className="settings-intro"><Bot size={21} /><div><h2>默认文本模型</h2><p>用于剧情分析、导演方案、脚本、镜头匹配、自动旁白和配乐。API Key 不会返回浏览器。</p></div></div><label>管理员令牌<input type="password" value={token} onChange={(event) => setToken(event.target.value)} onBlur={() => load(token)} /></label><label>OpenAI Base URL<input value={settings.llm_base_url} onChange={(event) => setSettings({ ...settings, llm_base_url: event.target.value })} /></label><label>默认模型<input value={settings.llm_model} onChange={(event) => setSettings({ ...settings, llm_model: event.target.value })} /></label><label>API Key<input type="password" value={apiKey} placeholder={settings.api_key_configured ? "已配置，留空保持不变" : "输入 API Key"} onChange={(event) => setApiKey(event.target.value)} /></label><label>生成温度 <output>{settings.temperature.toFixed(1)}</output><input type="range" min="0" max="2" step="0.1" value={settings.temperature} onChange={(event) => setSettings({ ...settings, temperature: Number(event.target.value) })} /></label><button className="small-primary"><Save size={15} />保存模型设置</button></form>}</div>;
}