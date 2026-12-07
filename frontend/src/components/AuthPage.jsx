import { useState } from "react";
import axios from "axios";
import { Droplets, LogIn, UserPlus } from "lucide-react";
import { API, formatApiError } from "@/lib/api";

export default function AuthPage({ onAuth }) {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const isLogin = mode === "login";

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const payload = isLogin ? { email: form.email, password: form.password } : form;
      const { data } = await axios.post(`${API}/auth/${isLogin ? "login" : "register"}`, payload);
      onAuth(data);
    } catch (err) {
      setError(formatApiError(err.response?.data?.detail));
    } finally {
      setBusy(false);
    }
  };

  const field = (key, label, type = "text", extra = {}) => (
    <label className="auth-label">{label}
      <input type={type} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })} required data-testid={`auth-${key}-input`} {...extra} />
    </label>
  );

  return (
    <div className="auth-shell" data-testid="auth-page">
      <section className="auth-hero">
        <div className="auth-brand"><span className="auth-drop"><Droplets size={22} /></span><span><strong>Aqua</strong><small>SENSE</small></span></div>
        <h1>Água na medida.<br /><em>Jardim sempre vivo.</em></h1>
        <p>Controle a irrigação da sua casa, acompanhe os sensores e receba avisos do seu Arduino em um só lugar.</p>
      </section>
      <section className="auth-panel">
        <form className="auth-card" onSubmit={submit} data-testid="auth-form">
          <span className="kicker">{isLogin ? "BEM-VINDO DE VOLTA" : "NOVA CONTA"}</span>
          <h2>{isLogin ? "Entrar na sua casa" : "Criar sua conta"}</h2>
          {!isLogin && field("name", "Nome", "text", { minLength: 2, autoComplete: "name" })}
          {field("email", "Email", "email", { autoComplete: "email" })}
          {field("password", "Senha", "password", { minLength: 6, autoComplete: isLogin ? "current-password" : "new-password" })}
          {error && <div className="auth-error" data-testid="auth-error">{error}</div>}
          <button className="primary-button auth-submit" type="submit" disabled={busy} data-testid="auth-submit-button">
            {isLogin ? <LogIn size={16} /> : <UserPlus size={16} />}{busy ? "Aguarde…" : isLogin ? "Entrar" : "Criar conta"}
          </button>
          <button type="button" className="text-button auth-switch" onClick={() => { setMode(isLogin ? "register" : "login"); setError(""); }} data-testid="auth-switch-mode">
            {isLogin ? "Não tem conta? Criar conta" : "Já tem conta? Entrar"}
          </button>
        </form>
      </section>
    </div>
  );
}
