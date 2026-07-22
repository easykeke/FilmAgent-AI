"use client";

import { CheckCircle2, Clapperboard, Download, Film, LoaderCircle, Plus, Settings, Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";

import { api, API_URL } from "./lib";
import { CreateModal, DeliveryPanel, ReviewPanel, SettingsPanel, VoicePanel } from "./DeliveryPanels";
import { AnalysisPanel, ScriptPanel, SourcePanel } from "./ProductionPanels";
import { TimelinePanel } from "./ProductionPanels.anchor";
import type { Project, ProjectDetail } from "./types";

type TabName = "source" | "analysis" | "script" | "timeline" | "voice" | "delivery" | "review";
const labels: Record<string, string> = { draft: "草稿", waiting_for_subtitle: "等待字幕", ready: "可生成", processing: "处理中", completed: "已完成", failed: "失败" };

export default function Home() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selected, setSelected] = useState<ProjectDetail | null>(null);
  const [view, setView] = useState<"workbench" | "settings">("workbench");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [loading, setLoading] = useState(true);
  async function refresh(projectId?: string) {
    const list = await api<Project[]>("/api/projects");
    setProjects(list);
    const id = projectId || selected?.id || list[0]?.id;
    setSelected(id ? await api<ProjectDetail>(`/api/projects/${id}`) : null);
  }
  useEffect(() => { refresh().catch((error: Error) => setError(error.message)).finally(() => setLoading(false)); }, []);
  return <main className="app-shell">
    <aside className="sidebar"><div className="brand"><span className="brand-mark"><Film size={19} /></span><span>FilmAgent <b>AI</b></span></div><button className="primary-action" onClick={() => setShowCreate(true)}><Plus size={17} />新建项目</button><div className="sidebar-heading">项目</div><nav className="project-list">{loading && <div className="sidebar-empty">正在加载项目...</div>}{!loading && projects.length === 0 && <div className="sidebar-empty">还没有项目</div>}{projects.map((project) => <button key={project.id} className={`project-row ${selected?.id === project.id && view === "workbench" ? "active" : ""}`} onClick={() => { setView("workbench"); api<ProjectDetail>(`/api/projects/${project.id}`).then(setSelected).catch((error: Error) => setError(error.message)); }}><Clapperboard size={16} /><span>{project.title}</span><i className={`status-dot ${project.status}`} /></button>)}</nav><div className="sidebar-footer"><button className={`sidebar-link ${view === "settings" ? "active" : ""}`} onClick={() => setView("settings")}><Settings size={17} />模型设置</button><div className="local-mode">个人影视解说制作系统</div></div></aside>
    <section className="workspace">{notice && <Toast text={notice} kind="success" close={() => setNotice(null)} />}{error && <Toast text={error} kind="error" close={() => setError(null)} />}{view === "settings" ? <SettingsPanel notify={setNotice} fail={setError} /> : <ProjectWorkbench project={selected} refresh={refresh} notify={setNotice} fail={setError} />}</section>
    {showCreate && <CreateModal close={() => setShowCreate(false)} created={async (id) => { setShowCreate(false); await refresh(id); setNotice("项目已创建。上传或粘贴字幕后即可开始生产。"); }} fail={setError} />}
  </main>;
}

function ProjectWorkbench({ project, refresh, notify, fail }: { project: ProjectDetail | null; refresh: (id?: string) => Promise<void>; notify: (text: string) => void; fail: (text: string) => void }) {
  const [tab, setTab] = useState<TabName>("source");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!project || project.latest_run?.status !== "running") return;
    const timer = window.setInterval(() => { refresh(project.id).catch((error: Error) => fail(error.message)); }, 3000);
    return () => window.clearInterval(timer);
  }, [project?.id, project?.latest_run?.status, refresh, fail]);
  if (!project) return <div className="empty-workbench"><div className="empty-icon"><Clapperboard size={30} /></div><h1>从一部影片开始</h1><p>创建项目后，按字幕、分析、脚本、时间线、旁白、成片和审核的流程完成交付。</p></div>;
  const projectId = project.id;
  const workspace = project.workspace;
  async function generate() { setBusy(true); try { await api(`/api/projects/${projectId}/generate`, { method: "POST" }); await refresh(projectId); notify("资源生成已在后台开始，完成后会自动更新。"); } catch (error) { fail(error instanceof Error ? error.message : "生成失败"); } finally { setBusy(false); } }
  async function roughCut() { setBusy(true); try { await api(`/api/projects/${projectId}/rough-cuts`, { method: "POST" }); await refresh(projectId); notify("自动粗剪已生成。"); } catch (error) { fail(error instanceof Error ? error.message : "自动粗剪失败"); } finally { setBusy(false); } }
  return <><header className="topbar"><div><div className="eyebrow">影视解说生产工作台</div><h1>{project.title}</h1></div><div className="header-actions"><span className={`status-chip ${project.status}`}>{labels[project.status] || project.status}</span><button className="outline-button" disabled={!project.production_package} onClick={() => window.open(`${API_URL}/api/projects/${project.id}/export`, "_blank")}><Download size={16} />生产包</button><button className="generate-button" disabled={!project.subtitle?.length || busy} onClick={generate}>{busy ? <LoaderCircle className="spin" size={16} /> : <Sparkles size={16} />}生成资产</button></div></header>
    <div className="project-facts"><span><Film size={15} />{project.original_filename || "仅字幕项目"}</span><span>{project.subtitle?.length || 0} 段字幕</span><span>{workspace?.scripts.length || 0} 个脚本版本</span><span>{workspace?.timelines.length || 0} 条时间线</span><span>{workspace?.renders.length || 0} 个交付版本</span></div>
    <div className="production-tabs"><NavTab active={tab === "source"} set={() => setTab("source")} label="素材与字幕" /><NavTab active={tab === "analysis"} set={() => setTab("analysis")} label="剧情分析" disabled={!project.production_package} /><NavTab active={tab === "script"} set={() => setTab("script")} label="解说脚本" disabled={!workspace?.scripts.length} /><NavTab active={tab === "timeline"} set={() => setTab("timeline")} label="剪辑时间线" disabled={!workspace?.timelines.length} /><NavTab active={tab === "voice"} set={() => setTab("voice")} label="旁白与字幕" disabled={!workspace?.scripts.length} /><NavTab active={tab === "delivery"} set={() => setTab("delivery")} label="成片交付" disabled={!workspace?.timelines.length} /><NavTab active={tab === "review"} set={() => setTab("review")} label="审核发布" disabled={!workspace} /></div>
    {tab === "source" && <SourcePanel project={project} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}{tab === "analysis" && project.production_package && <AnalysisPanel project={project} data={project.production_package} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}{tab === "script" && workspace && <ScriptPanel project={project} scripts={workspace.scripts} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}{tab === "timeline" && workspace && <TimelinePanel project={project} timelines={workspace.timelines} scripts={workspace.scripts} roughCut={project.latest_rough_cut} generateRoughCut={roughCut} busy={busy} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}{tab === "voice" && workspace && <VoicePanel project={project} workspace={workspace} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}{tab === "delivery" && workspace && <DeliveryPanel project={project} workspace={workspace} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}{tab === "review" && workspace && <ReviewPanel project={project} workspace={workspace} refresh={() => refresh(project.id)} notify={notify} fail={fail} />}
  </>;
}
function NavTab({ active, set, label, disabled }: { active: boolean; set: () => void; label: string; disabled?: boolean }) { return <button className={active ? "selected" : ""} disabled={disabled} onClick={set}>{label}</button>; }
function Toast({ text, kind, close }: { text: string; kind: "success" | "error"; close: () => void }) { return <div className={`toast ${kind}`}><CheckCircle2 size={17} />{text}<button onClick={close}><X size={16} /></button></div>; }
