import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { AlertTriangle, Bell, BellRing } from "lucide-react";
import { API } from "@/lib/api";

const notifyBrowser = (message) => {
  if ("Notification" in window && Notification.permission === "granted") new Notification("AquaSense", { body: message });
};

export const AlertsBell = () => {
  const [state, setState] = useState({ items: [], unread: 0 });
  const [open, setOpen] = useState(false);
  const seen = useRef(null);

  const load = useCallback(async () => {
    try {
      const { data } = await axios.get(`${API}/alerts`);
      if (seen.current) {
        data.items.filter((a) => !a.read && !seen.current.has(a.id)).forEach((a) => {
          toast.error(a.message, { icon: <AlertTriangle size={16} /> });
          notifyBrowser(a.message);
        });
      }
      seen.current = new Set(data.items.map((a) => a.id));
      setState(data);
    } catch { /* sessão expirada é tratada globalmente */ }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 20000);
    window.addEventListener("aquasense:refresh-alerts", load);
    return () => { clearInterval(timer); window.removeEventListener("aquasense:refresh-alerts", load); };
  }, [load]);

  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && state.unread) {
      await axios.post(`${API}/alerts/read-all`);
      setState((s) => ({ ...s, unread: 0 }));
    }
  };

  return (
    <div className="alerts-wrap">
      <button className={`icon-button ${state.unread ? "has-alerts" : ""}`} onClick={toggle} data-testid="alerts-bell-button" title="Avisos">
        {state.unread ? <BellRing size={18} /> : <Bell size={18} />}
        {state.unread > 0 && <span className="alerts-count" data-testid="alerts-unread-count">{state.unread}</span>}
      </button>
      {open && (
        <div className="alerts-panel" data-testid="alerts-panel">
          <div className="alerts-head"><span className="kicker">AVISOS DO SISTEMA</span></div>
          {state.items.length ? state.items.map((a) => (
            <div key={a.id} className={`alert-item ${a.level}`} data-testid={`alert-item-${a.id}`}>
              <AlertTriangle size={15} />
              <div><p>{a.message}</p><small>{a.source} · {new Date(a.created_at).toLocaleString("pt-BR")}</small></div>
            </div>
          )) : <p className="empty-small alerts-empty" data-testid="alerts-empty">Nenhum problema relatado. Tudo funcionando.</p>}
        </div>
      )}
    </div>
  );
};
