import { useEffect, useState } from "react";
import axios from "axios";
import { Bell, Copy } from "lucide-react";
import { toast } from "sonner";
import { API } from "@/lib/api";

export const EconomySettings = ({ economy, onSave }) => (
  <div className="economy-settings">
    <div className="section-title">
      <div><span className="kicker">ECONOMIA DE ÁGUA</span><h3>Modo economia</h3><p className="muted">Com o solo acima do limite, a rega cai pela metade. Com 15 pontos acima, é dispensada.</p></div>
      <button className={`economy-toggle light ${economy.enabled ? "on" : ""}`} onClick={() => onSave({ enabled: !economy.enabled })} data-testid="economy-settings-toggle">{economy.enabled ? "Ligado" : "Desligado"}</button>
    </div>
    <label className="wide-label">Limite de umidade: <strong data-testid="economy-threshold-value">{economy.threshold}%</strong>
      <input type="range" min="10" max="95" defaultValue={economy.threshold} key={economy.threshold} onPointerUp={(e) => onSave({ threshold: Number(e.target.value) })} onKeyUp={(e) => onSave({ threshold: Number(e.target.value) })} data-testid="economy-threshold-input" />
    </label>
  </div>
);

export const ArduinoProtocol = () => {
  const [token, setToken] = useState("");
  useEffect(() => { axios.get(`${API}/device/token`).then(({ data }) => setToken(data.device_token)).catch(() => {}); }, []);
  const reportUrl = `${API}/device/report`;
  const copy = (text) => navigator.clipboard?.writeText(text).then(() => toast.success("Copiado"));
  const enableNotifications = async () => {
    if (!("Notification" in window)) return toast.error("Seu navegador não suporta notificações.");
    const result = await Notification.requestPermission();
    result === "granted" ? toast.success("Notificações ativadas.") : toast.error("Permissão negada pelo navegador.");
  };

  return (
    <>
      <div className="protocol-card" data-testid="arduino-protocol">
        <span className="kicker">PROTOCOLO ESPERADO DO ARDUINO</span>
        <p>Seu Arduino (ESP8266/ESP32 ou Ethernet Shield) precisa expor estes endpoints HTTP na rede local:</p>
        <ul>
          <li><code>GET /health</code><span>responde 200 para confirmar a conexão</span></li>
          <li><code>GET /sensors</code><span>retorna <code>{'{"humidity": 54, "temperature": 23}'}</code> — inclua <code>{'"problem": "..."'}</code> para relatar uma falha</span></li>
          <li><code>POST /valve</code><span>recebe <code>{'{"state": "on" | "off", "duration": 10}'}</code> e abre/fecha a válvula</span></li>
        </ul>
      </div>
      <div className="protocol-card report-card" data-testid="arduino-report-card">
        <span className="kicker">AVISOS ENVIADOS PELO ARDUINO</span>
        <p>Para o Arduino relatar um problema a qualquer momento (vazamento, bomba travada, sensor com defeito), ele envia:</p>
        <ul>
          <li><code>POST {reportUrl}</code><span>corpo <code>{'{"problem": "Vazamento no canteiro 2"}'}</code></span></li>
          <li>
            <code>X-Device-Token: {token ? `${token.slice(0, 6)}••••••` : "carregando…"}</code>
            <button className="text-button copy-token" onClick={() => copy(token)} disabled={!token} data-testid="copy-device-token-button"><Copy size={13} /> Copiar token</button>
          </li>
        </ul>
        <button className="secondary-button notify-button" onClick={enableNotifications} data-testid="enable-notifications-button"><Bell size={15} /> Ativar notificações do navegador</button>
      </div>
    </>
  );
};
