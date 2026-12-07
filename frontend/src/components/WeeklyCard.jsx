import { X } from "lucide-react";

export const WeeklyCard = ({ weekly, onClose }) => {
  const max = Math.max(1, ...weekly.days.map((d) => d.liters));
  return (
    <section className="panel weekly-card" data-testid="weekly-card">
      <div className="section-title">
        <div><span className="kicker">{weekly.is_sunday ? "PANORAMA DE DOMINGO" : "RESUMO SEMANAL"}</span><h3>Sua semana no jardim</h3></div>
        {onClose && <button className="icon-button" onClick={onClose} data-testid="close-weekly-button"><X size={15} /></button>}
      </div>
      <div className="weekly-body">
        <div className="weekly-total"><strong data-testid="weekly-total-liters">{weekly.total_liters} L</strong><small>nos últimos 7 dias · {weekly.total_minutes} min</small></div>
        <div className="weekly-bars">
          {weekly.days.map((d) => (
            <div key={d.date} className="bar-col" title={`${d.liters} L`}>
              <div className="bar"><i style={{ height: `${(d.liters / max) * 100}%` }}></i></div>
              <span>{d.label}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="summary-upcoming">
        <span className="kicker">PRÓXIMA SEMANA · {weekly.planned_liters} L PREVISTOS</span>
        {weekly.upcoming.length ? (
          <ul data-testid="weekly-upcoming">{weekly.upcoming.map((u, i) => <li key={i}><strong>{u.label} {u.time}</strong><span>{u.duration} min</span></li>)}</ul>
        ) : <p className="empty-small">Nenhuma rega programada para os próximos dias.</p>}
      </div>
    </section>
  );
};
