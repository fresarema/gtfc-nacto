import React, { useState } from 'react';
import './DetalleObservacionCard.css';

export interface ObservacionDetalle {
  id: number;
  id_observacion: number;
  id_empresa?: number | null;
  empresa_nombre?: string | null;
  razon_social?: string | null;
  fiscalizador?: string | null;
  fecha_registro: string;
  hora_registro: string;
  descripcion: string;
  ubicacion_observacion: unknown;
  estado: string;
  fotografias: string[];
}

interface DetalleObservacionCardProps {
  observacion: ObservacionDetalle;
  prioridad: string;
  diasPlazo: string;
  apiBaseUrl?: string;
  rechazando?: boolean;
  errorRechazo?: string;
  onCancelar: () => void;
  onRevisarTicket: () => void;
  onRechazarObservacion: (motivo: string) => Promise<void> | void;
}

function extraerCoordenadas(ubicacion: unknown): { lat: number; lng: number } | null {
  if (!ubicacion) return null;

  if (typeof ubicacion === 'object' && ubicacion !== null) {
    const obj = ubicacion as { latitud?: unknown; longitud?: unknown };
    const lat = Number(obj.latitud);
    const lng = Number(obj.longitud);
    if (
      !Number.isNaN(lat) &&
      !Number.isNaN(lng) &&
      lat >= -90 &&
      lat <= 90 &&
      lng >= -180 &&
      lng <= 180
    ) {
      return { lat, lng };
    }
  }

  const texto = typeof ubicacion === 'string' ? ubicacion : JSON.stringify(ubicacion);
  const matches = texto.match(/-?\d+(?:[.,]\d+)?/g);
  if (matches && matches.length >= 2) {
    const lat = Number(matches[0].replace(',', '.'));
    const lng = Number(matches[1].replace(',', '.'));
    if (
      !Number.isNaN(lat) &&
      !Number.isNaN(lng) &&
      lat >= -90 &&
      lat <= 90 &&
      lng >= -180 &&
      lng <= 180
    ) {
      return { lat, lng };
    }
  }

  return null;
}

function formatearCoordenada(valor: unknown): string {
  if (valor === null || valor === undefined || valor === '') return '';
  const num = Number(valor);
  return Number.isNaN(num) ? String(valor) : num.toFixed(4);
}

function formatearUbicacion(ubicacion: unknown): string {
  if (!ubicacion) return 'N/A';
  if (typeof ubicacion === 'string') {
    const coords = extraerCoordenadas(ubicacion);
    if (coords) {
      return `Lat: ${coords.lat.toFixed(4)}, Long: ${coords.lng.toFixed(4)}`;
    }
    return ubicacion;
  }
  if (typeof ubicacion === 'object') {
    const obj = ubicacion as { direccion?: unknown; latitud?: unknown; longitud?: unknown };
    if (obj.direccion) return String(obj.direccion);
    if (
      obj.latitud !== undefined &&
      obj.latitud !== null &&
      obj.longitud !== undefined &&
      obj.longitud !== null
    ) {
      const lat = formatearCoordenada(obj.latitud);
      const lng = formatearCoordenada(obj.longitud);
      return `Lat: ${lat}, Long: ${lng}`;
    }
    return JSON.stringify(ubicacion);
  }
  return String(ubicacion);
}

export default function DetalleObservacionCard({
  observacion,
  prioridad,
  diasPlazo,
  apiBaseUrl = 'http://localhost:8000',
  rechazando = false,
  errorRechazo = '',
  onCancelar,
  onRevisarTicket,
  onRechazarObservacion,
}: DetalleObservacionCardProps) {
  const [mostrarModalRechazo, setMostrarModalRechazo] = useState(false);
  const [motivoRechazo, setMotivoRechazo] = useState('');
  const [validacionLocal, setValidacionLocal] = useState('');

  const coords = extraerCoordenadas(observacion.ubicacion_observacion);
  const empresaTexto = observacion.empresa_nombre || observacion.razon_social || 'No asignada';
  const fechaHoraTexto = [observacion.fecha_registro, observacion.hora_registro]
    .filter(Boolean)
    .join(' ');
  const primeraFoto = observacion.fotografias?.[0];
  const urlFotoCompleta = primeraFoto ? `${apiBaseUrl}${primeraFoto}` : null;

  const abrirRechazo = () => {
    setValidacionLocal('');
    setMotivoRechazo('');
    setMostrarModalRechazo(true);
  };

  const cerrarRechazo = () => {
    if (rechazando) return;
    setMostrarModalRechazo(false);
    setValidacionLocal('');
  };

  const handleConfirmarRechazo = async (e: React.FormEvent) => {
    e.preventDefault();
    const limpio = motivoRechazo.trim();
    if (!limpio) {
      setValidacionLocal('Ingresa un motivo para rechazar la observación.');
      return;
    }
    setValidacionLocal('');
    await onRechazarObservacion(limpio);
  };

  return (
    <div className="obs-detail-container-card">
      <div className="obs-detail-topbar">
        <div>
          <span className="obs-badge-id">#OBS-{observacion.id_observacion}</span>
          <h2 className="obs-detail-heading">Detalle de Observación</h2>
        </div>
        <span
          className={`badge-estado ${observacion.estado?.toLowerCase().replace(/\s+/g, '_')}`}
        >
          {observacion.estado}
        </span>
      </div>

      <div className="obs-summary-card">
        <div className="obs-summary-col">
          <div className="obs-summary-row">
            <span className="obs-summary-label">Empresa</span>
            <span className="obs-summary-value">{empresaTexto}</span>
          </div>
          <div className="obs-summary-row">
            <span className="obs-summary-label">Prioridad</span>
            <span className="obs-summary-value">{prioridad}</span>
          </div>
          <div className="obs-summary-row">
            <span className="obs-summary-label">Creación</span>
            <span className="obs-summary-value">{fechaHoraTexto || '—'}</span>
          </div>
        </div>

        <div className="obs-summary-col">
          <div className="obs-summary-row">
            <span className="obs-summary-label">Plazo estimado</span>
            <span className="obs-summary-value">{diasPlazo} días hábiles</span>
          </div>
          <div className="obs-summary-row">
            <span className="obs-summary-label">Ubicación</span>
            <div className="obs-ubicacion-stack">
              <span className="obs-summary-value">
                {formatearUbicacion(observacion.ubicacion_observacion)}
              </span>
              {coords && (
                <a
                  href={`https://www.google.com/maps?q=${coords.lat},${coords.lng}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="obs-map-pill-link"
                >
                  Ver en el mapa
                </a>
              )}
            </div>
          </div>
          {observacion.fiscalizador && (
            <div className="obs-summary-row">
              <span className="obs-summary-label">Fiscalizador</span>
              <span className="obs-summary-value">{observacion.fiscalizador}</span>
            </div>
          )}
        </div>
      </div>

      <div className="obs-description-section">
        <span className="obs-info-label">Descripción Detallada de la Observación</span>
        <div className="obs-desc-text-box">{observacion.descripcion}</div>
      </div>

      <div className="obs-description-section">
        <span className="obs-info-label">Evidencia Fotográfica Adjunta</span>
        {urlFotoCompleta ? (
          <div className="obs-photo-preview-wrapper">
            <div className="obs-img-frame">
              <img
                src={urlFotoCompleta}
                alt="Evidencia"
                onError={(e) => {
                  (e.currentTarget as HTMLImageElement).style.display = 'none';
                }}
              />
            </div>
            <a
              href={urlFotoCompleta}
              target="_blank"
              rel="noopener noreferrer"
              className="obs-external-link"
            >
              Abrir imagen en alta resolución (pestaña nueva)
            </a>
          </div>
        ) : (
          <p className="text-muted">No se adjuntó fotografía en este registro.</p>
        )}
      </div>

      <div className="obs-footer-actions">
        <button
          type="button"
          onClick={onCancelar}
          disabled={rechazando}
          className="btn-cancelar-obs"
        >
          Cancelar
        </button>
        <button
          type="button"
          onClick={abrirRechazo}
          disabled={rechazando}
          className="btn-rechazar-obs"
        >
          Rechazar Observación
        </button>
        <button
          type="button"
          onClick={onRevisarTicket}
          disabled={rechazando}
          className="btn-submit-obs"
        >
          Revisar y Enviar a Ticket
        </button>
      </div>

      {mostrarModalRechazo && (
        <div
          className="obs-reject-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="titulo-rechazo-obs"
          onClick={cerrarRechazo}
        >
          <form
            className="obs-reject-card"
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleConfirmarRechazo}
          >
            <h3 id="titulo-rechazo-obs">Rechazar Observación #{observacion.id_observacion}</h3>
            <p className="obs-reject-subtitle">
              Indica el motivo por el cual se rechaza este registro de terreno.
            </p>

            <label htmlFor="motivo-rechazo-obs" className="obs-reject-label">
              Motivo del rechazo *
            </label>
            <textarea
              id="motivo-rechazo-obs"
              rows={4}
              className="obs-reject-textarea"
              placeholder="Ej. Fotografía borrosa, ubicación fuera del sector o duplicado..."
              value={motivoRechazo}
              onChange={(e) => {
                setMotivoRechazo(e.target.value);
                if (validacionLocal) setValidacionLocal('');
              }}
              disabled={rechazando}
              required
            />

            {(validacionLocal || errorRechazo) && (
              <div className="obs-reject-error" role="alert">
                {validacionLocal || errorRechazo}
              </div>
            )}

            <div className="obs-reject-actions">
              <button
                type="button"
                onClick={cerrarRechazo}
                disabled={rechazando}
                className="btn-cancelar-obs"
              >
                Volver
              </button>
              <button
                type="submit"
                disabled={rechazando}
                className="btn-rechazar-confirm"
              >
                {rechazando ? 'Rechazando...' : 'Confirmar Rechazo'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}