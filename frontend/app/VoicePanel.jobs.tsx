"use client";

import { Download, FileAudio, LoaderCircle, Sparkles, Upload } from "lucide-react";
import { ChangeEvent, useEffect, useState } from "react";

import { api, API_URL, formatTime } from "./lib";
import type { ProjectDetail, Workspace } from "./types";

type Job = { id: string; timeline_version_id: string; status: "queued" | "processing" | "completed" | "failed"; voiceover_asset_id?: string | null; error_message?: string | null };
type Props = { project: ProjectDetail; workspace: Workspace; refresh: () => Promise<void>; notify: (text: string) => void; fail: (text: string) => void };

export function VoicePanelJobs({ project, workspace, refresh, notify, fail }: Props) {
  const [uploading, setUploading] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const timeline = workspace.timelines[0]?.id || "";
  const activeJob = jobs.find((job) => job.timeline_version_id === timeline && (job.status === "queued" || job.status === "processing"));
  async function loadJobs() {
    try { setJobs(await api<Job[]>(`/api/projects/${project.id}/voiceover-jobs`)); } catch { setJobs([]); }
  }
  useEffect(() => { loadJobs(); }, [project.id]);
  useEffect(() => {
    if (!activeJob) return;
    const interval = window.setInterval(async () => {
      const updated = await api<Job[]>(`/api/projects/${project.id}/voiceover-jobs`).catch(() => jobs);
      setJobs(updated);
      const current = updated.find((job) => job.id === activeJob.id);
      if (current?.status === "completed") { await refresh(); notify("自动旁白已生成。"); }
      if (current?.status === "failed") { fail(current.error_message || "自动旁白生成失败"); }
    }, 3000);
    return () => window.clearInterval(interval);
  }, [activeJob?.id, project.id]);
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const audio = event.target.files?.[0]; if (!audio) return;
    setUploading(true);
    try { const body = new FormData(); body.set("audio", audio); if (workspace.scripts[0]) body.set("script_version_id", workspace.scripts[0].id); await api(`/api/projects/${project.id}/voiceovers`, { method: "POST", body }); await refresh(); notify("旁白音频已上传。"); }
    catch (error) { fail(error instanceof Error ? error.message : "旁白上传失败"); } finally { setUploading(false); }
  }
  async function generateVoice() {
    if (!timeline) return;
    try {
      const job = await api<Job>(`/api/projects/${project.id}/voiceovers/generate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ timeline_version_id: timeline }) });
      setJobs((current) => [job, ...current.filter((item) => item.id !== job.id)]);
      notify(job.status === "completed" ? "自动旁白已可用。" : "自动旁白任务已开始，可切换页面，系统会继续生成。");
    } catch (error) { fail(error instanceof Error ? error.message : "自动旁白生成失败"); }
  }
  return <div className="voice-layout"><section className="panel audio-workflow"><div className="panel-heading"><div><FileAudio size={18} /><h2>旁白音频</h2></div><button className="small-primary" disabled={!timeline || Boolean(activeJob)} onClick={generateVoice}>{activeJob ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}{activeJob ? "正在生成" : "生成自动旁白"}</button></div>{activeJob && <div className="job-status"><LoaderCircle className="spin" size={16} /><span>正在生成自动旁白。可以切换页面或刷新，任务会在后台继续；相同时间线不会重复提交。</span></div>}<label className="upload-zone"><input type="file" accept="audio/mpeg,audio/wav,audio/mp4,audio/aac,audio/flac,audio/ogg" onChange={upload} /><FileAudio size={25} /><strong>{uploading ? "正在上传..." : "上传录制旁白或 TTS 音频"}</strong><span>支持 MP3、WAV、M4A、AAC、FLAC、OGG</span></label><div className="asset-list">{workspace.voiceovers.length ? workspace.voiceovers.map((voice) => <article key={voice.id}><FileAudio size={17} /><div><strong>{voice.original_filename}</strong><span>{voice.source === "t2a_auto" ? "自动生成 · " : "手动上传 · "}{voice.duration_seconds ? formatTime(voice.duration_seconds) : "时长待检测"}</span></div><button className="icon-button" onClick={() => window.open(`${API_URL}${voice.download_url}`, "_blank")} title="下载音频"><Download size={16} /></button></article>) : <p className="muted">还没有旁白。生成时间线后即可生成自动旁白或上传音频。</p>}</div></section></div>;
}
