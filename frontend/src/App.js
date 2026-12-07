import { useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import { Activity, AlertTriangle, BarChart3, Bot, CalendarDays, Check, ChevronRight, CloudRain, Droplets, Gauge, Leaf, Link2, LogOut, Pause, Play, Power, RefreshCw, Settings, Square, Trash2, Wifi, X } from "lucide-react";
import "@/App.css";
import { API } from "@/lib/api";
import { Toaster } from "@/components/ui/sonner";
import AuthPage from "@/components/AuthPage";
import { WeeklyCard } from "@/components/WeeklyCard";
import { AlertsBell } from "@/components/AlertsBell";
import { EconomySettings, ArduinoProtocol } from "@/components/ArduinoExtras";

const weekdays = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];
const emptyForm = { days: ["Seg", "Qua", "Sex"], time: "07:00", duration: 10, enabled: true };

function StatusPill({ children, tone = "blue", testId }) {
  return <span className={`pill ${tone}`} data-testid={testId || "status-pill"}>{children}</span>;
}
function Card({ children, className = "" }) { return <section className={`panel ${className}`}>{children}</section>; }

function Logo() {
  return (
    <div className="brand" data-testid="brand-logo">
      <svg viewBox="0 0 44 44" width="36" height="36" aria-hidden="true"><circle cx="22" cy="22" r="22" fill="#1a3cc9" /><path d="M22 10c6 7 9 11 9 16a9 9 0 1 1-18 0c0-5 3-9 9-16z" fill="#dfe8ff"/></svg>
      <span className="brand-name"><strong>Aqua</strong><small>SENSE</small></span>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState(null);

  useEffect(() => {
    axios.get(`${API}/auth/me`).then(({ data }) => setUser(data)).catch(() => setUser(false));
    const onLogout = () => setUser(false);
    window.addEventListener("aquasense:logout", onLogout);
    return () => window.removeEventListener("aquasense:logout", onLogout);
  }, []);

  const logout = async () => {
    try { await axios.post(`${API}/auth/logout`); } finally { setUser(false); }
  };

  return (
    <>
      <Toaster position="top-right" richColors />
      {user === null && <div className="auth-loading" data-testid="auth-loading"><Droplets size={28} /></div>}
      {user === false && <AuthPage onAuth={setUser} />}
      {user && <Dashboard user={user} onLogout={logout} />}
    </>
  );
}

function Dashboard({ user, onLogout }) {
  const [tab, setTab] = useState("visão geral");
  const [data, setData] = useState({ schedules: [], arduino: {}, sensors: { available: false }, irrigation: null });
  const [weather, setWeather] = useState(null);
  const [summary, setSummary] = useState(null);
  const [weekly, setWeekly] = useState(null);
  const [showWeekly, setShowWeekly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [chat, setChat] = useState([{ role: "assistant", text: "Olá! Sou a assistente AquaSense. Posso ajudar com sensores, programação ou clima." }]);
  const [question, setQuestion] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState(null);
  const [arduinoAddress, setArduinoAddress] = useState("");
  const [seconds, setSeconds] = useState(0);
  const chatRef = useRef(null);

  const refresh = async () => {
    try {
      const [dash, meteo, sum, week] = await Promise.all([axios.get(`${API}/dashboard`), axios.get(`${API}/weather`), axios.get(`${API}/summary`), axios.get(`${API}/summary/weekly`)]);
      setWeekly(week.data);
      window.dispatchEvent(new Event("aquasense:refresh-alerts"));
      setData(dash.data);
      setArduinoAddress(dash.data.arduino?.address || "");
      setWeather(meteo.data);
      setSummary(sum.data);
    } catch {
      setMessage("Não foi possível carregar os dados agora.");
    } finally { setLoading(false); }
  };

  useEffect(() => { refresh(); }, []);
  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const { data: dashboard } = await axios.get(`${API}/dashboard`);
        setData(dashboard);
      } catch (error) {
        console.error("Erro ao atualizar sensores:", error);
      }
    }, 3000);

    return () => clearInterval(interval);
  }, []);

  const irrigation = data.irrigation;
  const totalSeconds = (irrigation?.duration || 0) * 60;

  const computeRemaining = () => {
    if (!irrigation) return 0;
    let elapsed = irrigation.elapsed || 0;
    if (irrigation.status === "running" && irrigation.resumed_at) {
      elapsed += (Date.now() - new Date(irrigation.resumed_at).getTime()) / 1000;
    }
    return Math.max(0, Math.round(totalSeconds - elapsed));
  };

  useEffect(() => {
    if (!irrigation || irrigation.status === "finished") { setSeconds(0); return; }
    setSeconds(computeRemaining());
    if (irrigation.status !== "running") return;
    const tick = setInterval(() => {
      const remaining = computeRemaining();
      setSeconds(remaining);
      if (remaining <= 0) { clearInterval(tick); refresh(); }
    }, 1000);
    return () => clearInterval(tick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [irrigation?.id, irrigation?.status, irrigation?.resumed_at]);

  const active = irrigation?.status === "running" || irrigation?.status === "paused";
  const nextSchedule = useMemo(() => data.schedules.find(s => s.enabled), [data.schedules]);

  const request = async (fn, success) => {
    try { await fn(); setMessage(success); await refresh(); }
    catch (e) { setMessage(e.response?.data?.detail || "Não foi possível concluir esta ação."); }
  };

  const start = async () => {
    try {
      const { data: res } = await axios.post(`${API}/irrigation/start`, { duration: 10 });
      setMessage(res.skipped ? res.message : [res.economy_note || "Irrigação iniciada.", res.valve && !res.valve.sent ? `(${res.valve.message})` : ""].join(" ").trim());
      await refresh();
    } catch (e) { setMessage(e.response?.data?.detail || "Não foi possível iniciar a irrigação."); }
  };
  const economy = data.economy || { enabled: false, threshold: 60 };
  const saveEconomy = (patch) => request(() => axios.put(`${API}/economy`, { ...economy, ...patch }), patch.enabled === undefined ? "Limite de economia salvo." : (patch.enabled ? "Modo economia ativado." : "Modo economia desativado."));
  const startWithRainCheck = () => {
    if (weather?.rain_alert && !window.confirm(`Chuva prevista nas próximas horas (${weather.next_rain_probability}% de probabilidade). Deseja irrigar mesmo assim?`)) return;
    start();
  };
  const action = (name) => request(() => axios.post(`${API}/irrigation/${name}`), name === "stop" ? "Irrigação encerrada." : "Estado atualizado.");
  const saveSchedule = () => request(() => editing ? axios.put(`${API}/schedules/${editing}`, form) : axios.post(`${API}/schedules`, form), editing ? "Programação atualizada." : "Programação criada.");

  const ask = async (e) => {
    e.preventDefault();
    if (!question.trim()) return;
    const q = question;
    setQuestion("");
    setChat(c => [...c, { role: "user", text: q }]);
    setChatLoading(true);
    try {
      const res = await fetch(`${API}/assistant`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: q, context: { irrigation, schedules: data.schedules, arduino: data.arduino, weather, history: chat.slice(-6) } }),
      });
      const text = await res.text();
      setChat(c => [...c, { role: "assistant", text: text || "Resposta indisponível no momento." }]);
    } catch {
      setChat(c => [...c, { role: "assistant", text: "Não consegui consultar a assistente agora." }]);
    } finally {
      setChatLoading(false);
      setTimeout(() => chatRef.current?.scrollTo({ top: 9e9, behavior: "smooth" }), 50);
    }
  };

  const testArduino = async () => {
    try {
      const { data: res } = await axios.post(`${API}/arduino/test`, { address: arduinoAddress });
      setMessage(res.message);
      await refresh();
    } catch (e) { setMessage(e.response?.data?.detail || "Não foi possível testar a conexão."); }
  };

  const tabs = [["visão geral", Gauge], ["programação", CalendarDays], ["assistente", Bot], ["configurações", Settings]];
  const mm = String(Math.floor(seconds / 60)).padStart(2, "0");
  const ss = String(seconds % 60).padStart(2, "0");

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Logo />
        <div className="house-chip">
          <div className="avatar" data-testid="user-avatar">{(user.name || user.email).slice(0, 2).toUpperCase()}</div>
          <div><strong data-testid="user-name">{user.name || "Minha casa"}</strong><small>{user.email}</small></div>
          <button className="icon-button logout-button" onClick={onLogout} data-testid="logout-button" title="Sair"><LogOut size={15} /></button>
        </div>
        <nav>
          {tabs.map(([name, Icon]) => (
            <button key={name} className={tab === name ? "active" : ""} onClick={() => setTab(name)} data-testid={`nav-${name.replace(" ", "-")}`}>
              <Icon size={18} />{name}<ChevronRight size={15} className="nav-arrow" />
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className={`connection-dot ${data.arduino?.connected ? "online" : ""}`}></div>
          <div><small>Arduino</small><strong>{data.arduino?.connected ? "Conectado" : "Desconectado"}</strong></div>
          <Wifi size={17} />
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <p className="eyebrow">AQUASENSE · IRRIGAÇÃO INTELIGENTE</p>
            <h1>{tab === "visão geral" ? "Painel de controle" : tab[0].toUpperCase() + tab.slice(1)}</h1>
          </div>
          <div className="topbar-actions">
            <AlertsBell />
            <button className="icon-button" onClick={refresh} data-testid="refresh-dashboard" title="Atualizar"><RefreshCw size={18} /></button>
          </div>
        </header>

        {message && (
          <div className="notice" data-testid="feedback-message">
            <Check size={16} />{message}
            <button onClick={() => setMessage("")} data-testid="dismiss-message"><X size={15} /></button>
          </div>
        )}

        {tab === "visão geral" && (
          <>
            <div className="hero-row">
              <div className="hero-copy">
                <span className="kicker">CONTROLE AQUASENSE</span>
                <h2>Água na medida.<br /><em>Jardim sempre vivo.</em></h2>
                <p>Tudo que o seu sistema de irrigação precisa, pensado para o seu dia a dia.</p>
                <div className="hero-actions">
                  <button className="primary-button" onClick={active ? () => action(irrigation.status === "running" ? "pause" : "resume") : startWithRainCheck} data-testid="manual-irrigation-button">
                    {active ? (irrigation.status === "running" ? <><Pause size={17} /> Pausar irrigação</> : <><Play size={17} /> Retomar irrigação</>) : <><Play size={17} /> Irrigar agora</>}
                  </button>
                  {active && <button className="secondary-button danger" onClick={() => action("stop")} data-testid="stop-irrigation-button"><Square size={15} /> Encerrar</button>}
                  <button className={`economy-toggle ${economy.enabled ? "on" : ""}`} onClick={() => saveEconomy({ enabled: !economy.enabled })} data-testid="economy-toggle-button"><Leaf size={15} /> Modo economia {economy.enabled ? "ligado" : "desligado"}</button>
                </div>
              </div>
              <div className="hero-visual" aria-hidden="true">
                <div className="water-orb"><Droplets size={46} /></div>
                <span className="ring r1"></span>
                <span className="ring r2"></span>
                <span className="ring r3"></span>
              </div>
            </div>

            {weather?.rain_alert && (
              <div className="rain-alert" data-testid="rain-alert">
                <AlertTriangle size={18} />
                <div>
                  <strong>Chuva prevista nas próximas horas</strong>
                  <p>Probabilidade de {weather.next_rain_probability}% nas próximas horas. Considere adiar a rega para economizar água.</p>
                </div>
              </div>
            )}

            <div className="metric-grid">
              <Card>
                <div className="card-head"><span>UMIDADE DO SOLO</span><Droplets size={17} /></div>
                <div className="metric-value" data-testid="metric-humidity">{data.sensors?.available ? `${data.sensors.humidity}%` : (loading ? "—" : "Sem leitura")}</div>
                <div className="progress"><i style={{ width: data.sensors?.available ? `${data.sensors.humidity}%` : "0%" }}></i></div>
                <small className="muted">{data.sensors?.available ? "Leitura ao vivo do Arduino" : (data.arduino?.connected ? "Aguardando sensor" : "Conecte o Arduino para ler sensores")}</small>
              </Card>
              <Card>
                <div className="card-head"><span>TEMPO AGORA</span><CloudRain size={17} /></div>
                <div className="metric-value" data-testid="metric-weather">{weather?.available ? `${weather.temperature}°` : "—"}</div>
                <div className="weather-line">{weather?.available ? weather.condition : "Sem dados"} <span>{weather?.available ? `${weather.humidity}% umidade` : ""}</span></div>
              </Card>
              <Card>
                <div className="card-head"><span>PRÓXIMA REGA</span><CalendarDays size={17} /></div>
                <div className="metric-value" data-testid="metric-next-schedule">{nextSchedule?.time || "—"}</div>
                <small className="muted">{nextSchedule ? nextSchedule.days.join(" · ") : "Nenhuma programada"}</small>
              </Card>
            </div>

            <div className="content-grid">
              <Card className="irrigation-card">
                <div className="section-title">
                  <div><span className="kicker">CONTROLE MANUAL</span><h3>{active ? "Irrigação em andamento" : "Tudo sob controle"}</h3></div>
                  {active && <StatusPill tone={irrigation.status === "paused" ? "amber" : "blue"} testId="irrigation-status-pill">{irrigation.status === "paused" ? "Pausada" : "Irrigando"}</StatusPill>}
                </div>
                {active ? (
                  <div className="timer">
                    <strong data-testid="irrigation-timer">{mm}:{ss}</strong>
                    <span>tempo restante</span>
                    <div className="timer-ring"><Activity size={24} /></div>
                  </div>
                ) : (
                  <div className="empty-state" data-testid="irrigation-empty">
                    <Power size={24} />
                    <p>Nenhuma irrigação manual ativa</p>
                    <small>Acione quando quiser dar um cuidado extra ao jardim.</small>
                  </div>
                )}
              </Card>

              <Card className="schedule-card">
                <div className="section-title">
                  <div><span className="kicker">AGENDA</span><h3>Próximas regas</h3></div>
                  <button className="text-button" onClick={() => setTab("programação")} data-testid="view-schedules-button">Ver tudo <ChevronRight size={15} /></button>
                </div>
                {data.schedules.slice(0, 3).map(s => (
                  <div className="schedule-line" key={s.id}>
                    <div className="schedule-time">{s.time}<small>{s.days.join(" · ")}</small></div>
                    <span>{s.duration} min</span>
                    <StatusPill tone={s.enabled ? "blue" : "gray"} testId={`schedule-pill-${s.id}`}>{s.enabled ? "Ativa" : "Pausada"}</StatusPill>
                  </div>
                ))}
                {!data.schedules.length && <div className="empty-small">Crie sua primeira programação.</div>}
              </Card>
            </div>

            {weekly && (weekly.is_sunday || showWeekly) && <WeeklyCard weekly={weekly} onClose={weekly.is_sunday ? null : () => setShowWeekly(false)} />}
            {weekly && !weekly.is_sunday && !showWeekly && (
              <button className="text-button weekly-open" onClick={() => setShowWeekly(true)} data-testid="open-weekly-button"><BarChart3 size={15} /> Ver resumo semanal</button>
            )}

            {summary && (
              <Card className="summary-card">
                <div className="section-title">
                  <div><span className="kicker">RESUMO DO DIA</span><h3>O jardim hoje</h3></div>
                  <StatusPill tone="blue" testId="summary-pill">{summary.date}</StatusPill>
                </div>
                <div className="summary-grid">
                  <div><strong data-testid="summary-liters">{summary.liters} L</strong><small>água usada hoje</small></div>
                  <div><strong data-testid="summary-minutes">{summary.minutes} min</strong><small>tempo de irrigação</small></div>
                  <div><strong data-testid="summary-runs">{summary.runs}</strong><small>regas registradas</small></div>
                </div>
                <div className="summary-upcoming">
                  <span className="kicker">AMANHÃ CEDO</span>
                  {summary.upcoming.length ? (
                    <ul>{summary.upcoming.map(s => <li key={s.id}><strong>{s.time}</strong><span>{s.days.join(" · ")} · {s.duration} min</span></li>)}</ul>
                  ) : <p className="empty-small">Sem programações ativas para o próximo turno.</p>}
                </div>
              </Card>
            )}
          </>
        )}

        {tab === "programação" && (
          <Card className="page-card">
            <div className="section-title">
              <div><span className="kicker">ROTINA DO JARDIM</span><h3>Programação de irrigação</h3></div>
              <button className="primary-button compact" onClick={() => { setEditing(null); setForm(emptyForm); }} data-testid="new-schedule-button"><CalendarDays size={16} /> Nova programação</button>
            </div>
            <div className="schedule-editor">
              <div>
                <label>Dias da semana</label>
                <div className="day-picker">
                  {weekdays.map(day => (
                    <button key={day} className={form.days.includes(day) ? "selected" : ""} onClick={() => setForm(f => ({ ...f, days: f.days.includes(day) ? f.days.filter(d => d !== day) : [...f.days, day] }))} data-testid={`day-${day}`}>{day}</button>
                  ))}
                </div>
              </div>
              <div className="form-row">
                <label>Horário<input type="time" value={form.time} onChange={e => setForm({ ...form, time: e.target.value })} data-testid="schedule-time-input" /></label>
                <label>Duração (min)<input type="number" min="1" max="60" value={form.duration} onChange={e => setForm({ ...form, duration: Number(e.target.value) })} data-testid="schedule-duration-input" /></label>
                <label className="toggle-label">Ativa<input type="checkbox" checked={form.enabled} onChange={e => setForm({ ...form, enabled: e.target.checked })} data-testid="schedule-enabled-input" /></label>
              </div>
              <button className="primary-button" onClick={saveSchedule} data-testid="save-schedule-button"><Check size={16} /> {editing ? "Atualizar programação" : "Salvar programação"}</button>
            </div>
            {data.schedules.map(s => (
              <div className="schedule-row" key={s.id}>
                <div><strong>{s.time}</strong><span>{s.days.join(" · ")} · {s.duration} minutos</span></div>
                <StatusPill tone={s.enabled ? "blue" : "gray"} testId={`row-pill-${s.id}`}>{s.enabled ? "Ativa" : "Pausada"}</StatusPill>
                <button className="icon-button" onClick={() => { setEditing(s.id); setForm({ days: s.days, time: s.time, duration: s.duration, enabled: s.enabled }); }} data-testid={`edit-schedule-${s.id}`}><Settings size={16} /></button>
                <button className="icon-button danger-icon" onClick={() => request(() => axios.delete(`${API}/schedules/${s.id}`), "Programação removida.")} data-testid={`delete-schedule-${s.id}`}><Trash2 size={16} /></button>
              </div>
            ))}
            {!data.schedules.length && <div className="empty-small" data-testid="schedule-empty">Nenhuma programação ainda.</div>}
          </Card>
        )}

        {tab === "assistente" && (
          <Card className="page-card assistant-page">
            <div className="assistant-heading">
              <span className="bot-icon"><Bot size={24} /></span>
              <div>
                <span className="kicker">AQUASENSE AI</span>
                <h3>Assistente do seu jardim</h3>
                <p>Respostas baseadas no estado atual da irrigação, clima e programação.</p>
              </div>
            </div>
            <div className="chat-box" ref={chatRef}>
              {chat.map((m, i) => <div className={`bubble ${m.role}`} key={i} data-testid={`chat-message-${i}`}>{m.text}</div>)}
              {chatLoading && <div className="bubble assistant" data-testid="chat-typing">Consultando seus dados…</div>}
            </div>
            <form className="chat-form" onSubmit={ask}>
              <input value={question} onChange={e => setQuestion(e.target.value)} placeholder="Ex.: devo regar hoje?" data-testid="assistant-input" />
              <button className="primary-button" type="submit" data-testid="assistant-submit-button"><ChevronRight size={18} /></button>
            </form>
          </Card>
        )}

        {tab === "configurações" && (
          <Card className="page-card settings-page">
            <div className="section-title">
              <div><span className="kicker">HARDWARE</span><h3>Conectar Arduino</h3><p className="muted">Informe o endereço do Arduino na sua rede local.</p></div>
              <span className={`connection-badge ${data.arduino?.connected ? "online" : "offline"}`} data-testid="arduino-connection-badge">
                <span></span>{data.arduino?.connected ? "Conectado" : "Desconectado"}
              </span>
            </div>
            <label className="wide-label">Endereço do dispositivo
              <input value={arduinoAddress} onChange={e => setArduinoAddress(e.target.value)} placeholder="http://192.168.0.120" data-testid="arduino-address-input" />
            </label>
            <div className="setting-actions">
              <button className="secondary-button" onClick={testArduino} data-testid="test-arduino-button"><Link2 size={17} /> Testar comunicação</button>
              <small>O teste consulta o endpoint /health do Arduino.</small>
            </div>
            <EconomySettings economy={economy} onSave={saveEconomy} />
            <ArduinoProtocol />
            <div className="setting-note">
              <Wifi size={18} />
              <div>
                <strong>Conexão pela rede local</strong>
                <p>O Arduino precisa estar ligado e acessível na mesma rede. A adaptação para USB/serial depende do protocolo do dispositivo.</p>
              </div>
            </div>
          </Card>
        )}
      </main>
    </div>
  );
}
