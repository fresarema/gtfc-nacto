import React from 'react';
import './DetalleTicketCard.css';

export interface TicketDetalleData {
  id?: number | string;
  id_ticket?: number | string;
  codigo?: string;
  cod_consulta_externa?: string;
  estado?: string;
  prioridad?: string;
  fecha_registro?: string;
  fecha_vencimiento?: string;
  descripcion?: string;
  empresa_asignada?: string;
  empresa_nombre?: string;
  razon_social?: string;
  ubicacion_observacion?: unknown;
  fotografias?: string[];
}

interface DetalleTicketCardProps {
  ticket: TicketDetalleData;
  coordenadasTicket: { lat: number; lng: number } | null;
  esMunicipalOrAdmin: boolean;
  esSupervisor: boolean;
  puedeSubsanarSupervisor: boolean;
  estaEnRevision: boolean;
  esCerrado: boolean;
  apiBaseUrl?: string;
  formatearUbicacion: (ubicacion: unknown) => string;
  onAbrirCompartir: () => void;
  onAbrirSubsanacion: () => void;
  onAbrirMapa: () => void;
  onAbrirAuditoria: (decision: 'Cerrado' | 'Rechazado') => void;
}

export default function DetalleTicketCard({
  ticket,
  coordenadasTicket,
  esMunicipalOrAdmin,
  esSupervisor,
  puedeSubsanarSupervisor,
  estaEnRevision,
  esCerrado,
  apiBaseUrl = 'http://localhost:8000',
  formatearUbicacion,
  onAbrirCompartir,
  onAbrirSubsanacion,
  onAbrirMapa,
  onAbrirAuditoria,
}: DetalleTicketCardProps) {
  const estadoRaw = ticket.estado || '';
  const estadoNormalizado = estadoRaw.toLowerCase();
  const claseEstado = estadoNormalizado.replace(/\s+/g, '_');
  const codigoVisible = ticket.cod_consulta_externa || ticket.id_ticket || ticket.id || '';
  const empresaVisible =
    ticket.empresa_asignada ||
    ticket.empresa_nombre ||
    ticket.razon_social ||
    'No asignada';
  const primeraFoto = ticket.fotografias?.[0];
  const urlFotoCompleta = primeraFoto ? `${apiBaseUrl}${primeraFoto}` : null;

  return (
    <div className="ticket-detail-card">
      <header className="ticket-header">
        <div>
          <span className="ticket-code">#{codigoVisible}</span>
          <h2 className="ticket-title">Fiscalización de Tickets</h2>
        </div>

        <div className="ticket-header-status-col">
          <span className={`badge-estado ${claseEstado}`}>{estadoRaw}</span>
          {esMunicipalOrAdmin && (
            <button
              type="button"
              className="btn-compartir-ticket"
              onClick={onAbrirCompartir}
              aria-label="Compartir enlace de consulta externa"
              title="Compartir enlace de consulta externa"
            >
              <svg
                className="btn-compartir-icon"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <circle cx="18" cy="5" r="3" />
                <circle cx="6" cy="12" r="3" />
                <circle cx="18" cy="19" r="3" />
                <line x1="8.59" y1="13.51" x2="15.42" y2="17.49" />
                <line x1="15.41" y1="6.51" x2="8.59" y2="10.49" />
              </svg>
            </button>
          )}
        </div>
      </header>

      {puedeSubsanarSupervisor && (
        <div
          className="ticket-quick-subsanar-bar"
          role="region"
          aria-label="Subsanación de ticket"
        >
          <div className="ticket-quick-subsanar-copy">
            <strong>Subsanación disponible</strong>
            <span>
              Abra el formulario de carga de evidencia directamente sin desplazarse por la ficha.
            </span>
          </div>
          <button
            type="button"
            onClick={onAbrirSubsanacion}
            className="ticket-quick-subsanar-btn"
          >
            Cargar Evidencia
          </button>
        </div>
      )}

      <div className="ticket-details-box">
        <div className="ticket-details-columns">
          <dl className="ticket-detail-list">
            <div className="ticket-detail-row">
              <dt>Empresa</dt>
              <dd>{empresaVisible}</dd>
            </div>
            <div className="ticket-detail-row">
              <dt>Prioridad</dt>
              <dd>{ticket.prioridad || 'N/A'}</dd>
            </div>
            <div className="ticket-detail-row">
              <dt>Creación</dt>
              <dd>{ticket.fecha_registro || 'N/A'}</dd>
            </div>
          </dl>

          <dl className="ticket-detail-list">
            <div className="ticket-detail-row">
              <dt>Vencimiento</dt>
              <dd>{ticket.fecha_vencimiento || 'N/A'}</dd>
            </div>
            <div className="ticket-detail-row">
              <dt>Ubicación</dt>
              <dd>
                <div className="ticket-ubicacion-valor">
                  <span>{formatearUbicacion(ticket.ubicacion_observacion)}</span>
                  {coordenadasTicket && (
                    <button
                      type="button"
                      onClick={onAbrirMapa}
                      className="ticket-ver-mapa-btn"
                    >
                      Ver en el mapa
                    </button>
                  )}
                </div>
              </dd>
            </div>
          </dl>
        </div>
      </div>

      <div className="ticket-section ticket-section--spaced">
        <h3>Descripción Inicial de la Observación</h3>
        <p className="ticket-description-box">{ticket.descripcion}</p>
      </div>

      <div className="ticket-section ticket-section--spaced">
        <h3>Evidencia Fotográfica</h3>
        {urlFotoCompleta ? (
          <div className="ticket-photo-container">
            <div className="ticket-img-wrapper">
              <img
                src={urlFotoCompleta}
                alt="Evidencia fotográfica"
                onError={(e) => {
                  (e.currentTarget as HTMLImageElement).style.display = 'none';
                }}
              />
            </div>
            <a
              href={urlFotoCompleta}
              target="_blank"
              rel="noopener noreferrer"
              className="ticket-photo-link"
            >
              Abrir imagen en alta resolución (pestaña nueva)
            </a>
          </div>
        ) : (
          <p className="text-muted">No hay fotografías adjuntas para este ticket.</p>
        )}
      </div>

      {esMunicipalOrAdmin && (
        <div className="municipal-actions-section">
          <h3>Acciones de Auditoría Municipal</h3>

          {esCerrado ? (
            <div className="ticket-restricted-banner">
              <div className="ticket-restricted-text">
                <strong>Ticket cerrado:</strong> Este ticket ya se encuentra{' '}
                <strong className="ticket-restricted-state">Cerrado</strong>. No es posible
                realizar nuevas acciones de auditoría ni modificaciones sobre este registro.
              </div>
            </div>
          ) : estaEnRevision ? (
            <div className="action-buttons-group">
              <button
                type="button"
                onClick={() => onAbrirAuditoria('Cerrado')}
                className="ticket-btn-action btn-conformidad"
              >
                ✓ Dar Conformidad (Cerrar)
              </button>
              <button
                type="button"
                onClick={() => onAbrirAuditoria('Rechazado')}
                className="ticket-btn-action btn-solicitar-subsanacion"
              >
                ↻ Solicitar Nueva Subsanación
              </button>
            </div>
          ) : (
            <div className="ticket-restricted-banner">
              <div className="ticket-restricted-text">
                <strong>En espera:</strong> A la espera de respuesta de subsanación por parte de
                la empresa externa.
              </div>
            </div>
          )}
        </div>
      )}

      {esSupervisor && (esCerrado || estaEnRevision) && (
        <div className="ticket-section ticket-section--spaced">
          <div className="ticket-restricted-banner">
            <div className="ticket-restricted-text">
              <strong>Acción restringida:</strong> Este ticket se encuentra en estado{' '}
              <strong className="ticket-restricted-state">{estadoRaw}</strong>. No es posible
              adjuntar nueva evidencia ni realizar modificaciones en este momento.
            </div>
          </div>
        </div>
      )}
    </div>
  );
}