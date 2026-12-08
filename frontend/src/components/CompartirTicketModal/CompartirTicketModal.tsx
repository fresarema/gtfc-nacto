import React, { useEffect, useState } from 'react';
import api from '../../services/api';
import './CompartirTicketModal.css';

export interface InfoEnlaceGenerado {
  cod_consulta_externa: string;
  fecha_expiracion: string;
  vigente: boolean;
}

interface CompartirTicketModalProps {
  isOpen: boolean;
  idTicket: number;
  codigoTicket?: string;
  codigoConsultaInicial?: string | null;
  fechaExpiracionInicial?: string | null;
  onClose: () => void;
  onEnlaceGenerado?: (info: InfoEnlaceGenerado) => Promise<void> | void;
}

type UnidadDuracion = 'horas' | 'dias';

export default function CompartirTicketModal({
  isOpen,
  idTicket,
  codigoTicket,
  codigoConsultaInicial,
  fechaExpiracionInicial,
  onClose,
  onEnlaceGenerado,
}: CompartirTicketModalProps) {
  const [unidad, setUnidad] = useState<UnidadDuracion>('dias');
  const [duracion, setDuracion] = useState<number>(3);
  const [codigoConsulta, setCodigoConsulta] = useState<string>(codigoConsultaInicial || '');
  const [fechaExpiracion, setFechaExpiracion] = useState<string>(fechaExpiracionInicial || '');
  const [generando, setGenerando] = useState<boolean>(false);
  const [copiado, setCopiado] = useState<boolean>(false);
  const [error, setError] = useState<string>('');
  const [mensajeExito, setMensajeExito] = useState<string>('');

  useEffect(() => {
    if (isOpen) {
      setCodigoConsulta(codigoConsultaInicial || '');
      setFechaExpiracion(fechaExpiracionInicial || '');
      setError('');
      setMensajeExito('');
      setCopiado(false);
    }
  }, [isOpen, codigoConsultaInicial, fechaExpiracionInicial]);

  if (!isOpen) return null;

  const enlaceConsulta = codigoConsulta
    ? `${window.location.origin}/consulta-externa/${codigoConsulta}`
    : '';

  const handleGenerar = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setMensajeExito('');
    setCopiado(false);

    const cantidad = Number(duracion);
    const maxPermitido = unidad === 'horas' ? 720 : 30;
    if (!Number.isInteger(cantidad) || cantidad < 1 || cantidad > maxPermitido) {
      setError(
        `Ingresa un valor entero entre 1 y ${maxPermitido} ${unidad}.`
      );
      return;
    }

    try {
      setGenerando(true);
      const token = localStorage.getItem('access_token');
      const headers = token ? { Authorization: `Bearer ${token}` } : undefined;

      const payload =
        unidad === 'horas' ? { horas: cantidad } : { dias: cantidad };

      const response = await api.post(
        `/tickets/${idTicket}/enlace-externo/`,
        payload,
        { headers }
      );

      const codigoGenerado = response.data?.cod_consulta_externa || codigoConsulta || '';
      const expGenerada = response.data?.fecha_expiracion || '';
      const estaVigente = Boolean(response.data?.vigente ?? true);

      setCodigoConsulta(codigoGenerado);
      setFechaExpiracion(expGenerada);
      setMensajeExito(
        response.data?.mensaje || 'Enlace temporal generado correctamente.'
      );

      await onEnlaceGenerado?.({
        cod_consulta_externa: codigoGenerado,
        fecha_expiracion: expGenerada,
        vigente: estaVigente,
      });
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { error?: string } } })?.response?.data?.error ||
        'No fue posible generar el enlace de consulta externa.';
      setError(msg);
    } finally {
      setGenerando(false);
    }
  };

  const handleCopiarEnlace = async () => {
    if (!enlaceConsulta) return;
    try {
      await navigator.clipboard.writeText(enlaceConsulta);
      setCopiado(true);
      setTimeout(() => setCopiado(false), 2500);
    } catch {
      setError('No se pudo copiar el enlace automáticamente.');
    }
  };

  return (
    <div
      className="share-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="share-modal-title"
      onClick={onClose}
    >
      <div className="share-modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="share-modal-header">
          <div>
            <span className="share-modal-badge">
              {codigoTicket ? `#${codigoTicket}` : `Ticket #${idTicket}`}
            </span>
            <h3 id="share-modal-title" className="share-modal-title">
              Compartir Consulta Externa
            </h3>
            <p className="share-modal-subtitle">
              Define cuánto tiempo permanecerá activo el acceso de solo lectura.
            </p>
          </div>
          <button
            type="button"
            className="share-modal-close"
            onClick={onClose}
            aria-label="Cerrar modal"
          >
            ✕
          </button>
        </div>

        <form className="share-modal-form" onSubmit={handleGenerar}>
          <div className="share-modal-row">
            <div className="share-modal-field">
              <label htmlFor="share-duracion-valor">Tiempo de duración</label>
              <input
                id="share-duracion-valor"
                type="number"
                min={1}
                max={unidad === 'horas' ? 720 : 30}
                value={duracion}
                onChange={(e) => setDuracion(Number(e.target.value))}
                disabled={generando}
                required
              />
            </div>

            <div className="share-modal-field">
              <label htmlFor="share-duracion-unidad">Unidad</label>
              <select
                id="share-duracion-unidad"
                value={unidad}
                onChange={(e) => {
                  const nuevaUnidad = e.target.value as UnidadDuracion;
                  setUnidad(nuevaUnidad);
                  if (nuevaUnidad === 'horas' && duracion === 3) {
                    setDuracion(24);
                  } else if (nuevaUnidad === 'dias' && duracion === 24) {
                    setDuracion(3);
                  }
                }}
                disabled={generando}
              >
                <option value="horas">Horas</option>
                <option value="dias">Días</option>
              </select>
            </div>
          </div>

          {error && (
            <div className="share-modal-alert share-modal-alert--error" role="alert">
              {error}
            </div>
          )}

          {mensajeExito && !error && (
            <div className="share-modal-alert share-modal-alert--ok">
              {mensajeExito}
            </div>
          )}

          {enlaceConsulta && (
            <div className="share-modal-link-box">
              <label htmlFor="share-generated-url">Enlace generado</label>
              <div className="share-modal-link-group">
                <input
                  id="share-generated-url"
                  type="text"
                  readOnly
                  value={enlaceConsulta}
                />
                <button
                  type="button"
                  className="share-btn-copy"
                  onClick={handleCopiarEnlace}
                >
                  {copiado ? 'Copiado ✓' : 'Copiar'}
                </button>
              </div>
              {fechaExpiracion && (
                <span className="share-modal-expiry">
                  Expira el: <strong>{fechaExpiracion}</strong>
                </span>
              )}
            </div>
          )}

          <div className="share-modal-footer">
            <button
              type="button"
              className="share-btn-secondary"
              onClick={onClose}
              disabled={generando}
            >
              Cerrar
            </button>
            <button
              type="submit"
              className="share-btn-primary"
              disabled={generando}
            >
              {generando
                ? 'Generando...'
                : enlaceConsulta
                ? 'Actualizar Duración'
                : 'Generar Link'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}