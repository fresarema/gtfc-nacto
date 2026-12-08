import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import api from '../../services/api';
import Navbar from '../../components/Navbar';
import SupervisorSubsideForm from '../../components/FormularioSubsanación/SupervisorSubsideForm';
import BitacoraTicket, {
  type EventoBitacora,
} from '../../components/BitacoraTicket/BitacoraTicket';
import MapaZonasImpacto, {
  type ComandoVistaMapa,
  type ZonaImpactoItem,
} from '../../components/MapaZonasImpacto/MapaZonasImpacto';
import CompartirTicketModal from '../../components/CompartirTicketModal/CompartirTicketModal';
import DetalleTicketCard from '../../components/DetalleTicketCard/DetalleTicketCard';

import fondo from '../../assets/whiteBG.png';
import './TicketDetailPage.css';

export default function TicketDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const [showAuditModal, setShowAuditModal] = useState<boolean>(false);
  const [auditDecision, setAuditDecision] = useState<string>('Cerrado');
  const [auditComentario, setAuditComentario] = useState<string>('');
  const [auditError, setAuditError] = useState<string>('');
  const [submittingAudit, setSubmittingAudit] = useState<boolean>(false);
  const [feedbackBanner, setFeedbackBanner] = useState<{
    tipo: 'success' | 'error';
    mensaje: string;
  } | null>(null);

  const [showSubsideModal, setShowSubsideModal] = useState<boolean>(false);
  const [showMapModal, setShowMapModal] = useState<boolean>(false);
  const [comandoMapa, setComandoMapa] = useState<ComandoVistaMapa | null>(null);
  const [modalCompartirAbierto, setModalCompartirAbierto] = useState<boolean>(false);

  const [ticket, setTicket] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>('');

  const [eventosBitacora, setEventosBitacora] = useState<EventoBitacora[]>([]);
  const [ordenBitacora, setOrdenBitacora] = useState<'asc' | 'desc'>('asc');
  const [cargandoBitacora, setCargandoBitacora] = useState<boolean>(false);

  const userDataString = localStorage.getItem('user_data');
  const usuario = userDataString ? JSON.parse(userDataString) : null;
  const rol = usuario?.rol?.toLowerCase() || '';

  const esMunicipalOrAdmin = ['administrador', 'admin', 'usuario municipal', 'municipal'].includes(rol);
  const esSupervisor = ['supervisor de empresa externa', 'supervisor'].includes(rol);

  const fetchBitacora = useCallback(
    async (ordenActual: 'asc' | 'desc') => {
      if (!id) return;
      setCargandoBitacora(true);
      try {
        const res = await api.get(`/tickets/${id}/historial/`, {
          params: { orden: ordenActual },
        });
        if (Array.isArray(res.data?.historial)) {
          setEventosBitacora(res.data.historial);
        } else if (Array.isArray(ticket?.historial)) {
          setEventosBitacora(ticket.historial);
        } else {
          setEventosBitacora([]);
        }
      } catch (err) {
        console.error('Error al obtener bitácora del ticket:', err);
        if (Array.isArray(ticket?.historial)) {
          setEventosBitacora(ticket.historial);
        }
      } finally {
        setCargandoBitacora(false);
      }
    },
    [id, ticket?.historial]
  );

  const fetchTicketDetail = useCallback(async () => {
    try {
      setLoading(true);
      const response = await api.get(`/tickets/${id}/`);
      setTicket(response.data);
      if (Array.isArray(response.data?.historial)) {
        setEventosBitacora(response.data.historial);
      }
    } catch (err: any) {
      console.error('Error al obtener detalle del ticket:', err);
      setError('No se pudo cargar la información del ticket.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    fetchTicketDetail();
  }, [fetchTicketDetail]);

  useEffect(() => {
    if (!id) return;
    fetchBitacora(ordenBitacora);
  }, [id, ordenBitacora, fetchBitacora]);

  const parsearNumeroCoordenada = (valor: unknown): number | null => {
    if (typeof valor === 'number' && Number.isFinite(valor)) {
      return valor;
    }
    if (typeof valor === 'string') {
      const normalizado = valor.trim().replace(',', '.');
      const num = Number(normalizado);
      if (normalizado !== '' && Number.isFinite(num)) {
        return num;
      }
    }
    return null;
  };

  const extraerCoordenadasUbicacion = useCallback((ubicacion: any): { lat: number; lng: number } | null => {
    if (!ubicacion) return null;

    if (typeof ubicacion === 'object') {
      const lat = parsearNumeroCoordenada(ubicacion.latitud ?? ubicacion.lat);
      const lng = parsearNumeroCoordenada(ubicacion.longitud ?? ubicacion.lng ?? ubicacion.lon);
      if (lat !== null && lng !== null && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180) {
        return { lat, lng };
      }
      return null;
    }

    if (typeof ubicacion === 'string') {
      const matches = ubicacion.match(/-?\d+(?:[.,]\d+)?/g);
      if (matches && matches.length >= 2) {
        const lat = parsearNumeroCoordenada(matches[0]);
        const lng = parsearNumeroCoordenada(matches[1]);
        if (lat !== null && lng !== null && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180) {
          return { lat, lng };
        }
      }
    }

    return null;
  }, []);

  const formatearCoordenada = (valor: unknown): string | null => {
    const num = parsearNumeroCoordenada(valor);
    return num !== null ? num.toFixed(4) : null;
  };

  const formatearUbicacion = (ubicacion: any) => {
    if (!ubicacion) return 'N/A';

    if (typeof ubicacion === 'object') {
      const latFmt = formatearCoordenada(ubicacion.latitud ?? ubicacion.lat);
      const lngFmt = formatearCoordenada(ubicacion.longitud ?? ubicacion.lng ?? ubicacion.lon);
      if (latFmt && lngFmt) {
        return `Lat: ${latFmt}, Long: ${lngFmt}`;
      }
      if (ubicacion.direccion) return String(ubicacion.direccion);
      return JSON.stringify(ubicacion);
    }

    if (typeof ubicacion === 'string') {
      const matches = ubicacion.match(/-?\d+(?:[.,]\d+)?/g);
      if (matches && matches.length >= 2) {
        const latFmt = formatearCoordenada(matches[0]);
        const lngFmt = formatearCoordenada(matches[1]);
        if (latFmt && lngFmt) {
          return `Lat: ${latFmt}, Long: ${lngFmt}`;
        }
      }
      return ubicacion;
    }

    return String(ubicacion);
  };

  const coordenadasTicket = useMemo(
    () => extraerCoordenadasUbicacion(ticket?.ubicacion_observacion),
    [extraerCoordenadasUbicacion, ticket?.ubicacion_observacion]
  );

  const zonasMapaTicket = useMemo<ZonaImpactoItem[]>(() => {
    if (!coordenadasTicket || !ticket) return [];
    const codigo = String(ticket.cod_consulta_externa || ticket.id_ticket || id || '');
    const empresa = String(
      ticket.empresa_asignada || ticket.empresa_nombre || ticket.razon_social || 'Sin empresa'
    );

    return [
      {
        idZona: `ticket-${codigo}`,
        lat: coordenadasTicket.lat,
        lng: coordenadasTicket.lng,
        cantidad: 1,
        nivel: 'bajo',
        tickets: [
          {
            idClave: String(ticket.id_ticket || ticket.id || id || '0'),
            codigo,
            lat: coordenadasTicket.lat,
            lng: coordenadasTicket.lng,
            estado: String(ticket.estado || 'Abierto'),
            empresa,
          },
        ],
      },
    ];
  }, [coordenadasTicket, ticket, id]);

  const handleAbrirMapa = () => {
    if (!coordenadasTicket) return;
    setShowMapModal(true);
    setComandoMapa({
      tipo: 'flyTo',
      coords: [coordenadasTicket.lat, coordenadasTicket.lng],
      zoom: 16,
      nonce: Date.now(),
    });
  };

  const handleVerEnGoogleMaps = () => {
    if (!coordenadasTicket) return;
    const url = `https://www.google.com/maps/search/?api=1&query=${coordenadasTicket.lat},${coordenadasTicket.lng}`;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  const handleOpenAuditModal = (decision: string) => {
    setAuditDecision(decision);
    setAuditComentario('');
    setAuditError('');
    setShowAuditModal(true);
  };

  const handleConfirmAuditoria = async () => {
    if (!auditComentario.trim()) {
      setAuditError('Debe ingresar un comentario u observación para la auditoría.');
      return;
    }

    try {
      setSubmittingAudit(true);
      setAuditError('');
      await api.post(`/tickets/auditar/${id}/`, {
        estado: auditDecision,
        comentario: auditComentario.trim(),
      });
      setShowAuditModal(false);
      setAuditComentario('');
      setFeedbackBanner({
        tipo: 'success',
        mensaje: `Ticket actualizado a ${auditDecision} exitosamente.`,
      });
      await fetchTicketDetail();
      await fetchBitacora(ordenBitacora);
    } catch (err: any) {
      console.error('Error al auditar ticket:', err);
      const mensajeError =
        err?.response?.data?.error ||
        err?.response?.data?.detail ||
        'Error al procesar la auditoría.';
      setAuditError(mensajeError);
      setFeedbackBanner({
        tipo: 'error',
        mensaje: mensajeError,
      });
    } finally {
      setSubmittingAudit(false);
    }
  };

  const handleSubsanacionExitosa = async () => {
    setShowSubsideModal(false);
    await fetchTicketDetail();
    await fetchBitacora(ordenBitacora);
    navigate('/supervisor/tickets');
  };

  const handleEnlaceGenerado = async (info: {
    cod_consulta_externa: string;
    fecha_expiracion: string;
    vigente: boolean;
  }) => {
    setTicket((prev: any) =>
      prev
        ? {
            ...prev,
            cod_consulta_externa: info.cod_consulta_externa || prev.cod_consulta_externa,
            fecha_expiracion_consulta: info.fecha_expiracion,
          }
        : prev
    );
    await fetchBitacora(ordenBitacora);
  };

  if (loading) return <div className="dashboard-loading-state">Cargando detalle del ticket...</div>;
  if (error || !ticket) return <div className="dashboard-error-banner">{error || 'Ticket no encontrado.'}</div>;

  const estadoTicket = ticket.estado?.toLowerCase() || '';
  const estaEnRevision = estadoTicket === 'en revisión' || estadoTicket === 'en_revision';
  const esCerrado = estadoTicket === 'cerrado';
  const puedeSubsanarSupervisor = esSupervisor && !esCerrado && !estaEnRevision;
  const idNumericoTicket = Number(ticket.id_ticket ?? ticket.id ?? id);

  return (
    <div
      className="dashboard-app-layout ticket-detail-bg"
      style={{
        backgroundImage: `url(${fondo})`,
      }}
    >
      <Navbar />

      <main className="dashboard-main-content">
        <div className="ticket-detail-split-layout">
          <div>
            {feedbackBanner && (
              <div
                className={`ticket-inline-alert ${
                  feedbackBanner.tipo === 'success'
                    ? 'ticket-inline-alert--success'
                    : 'ticket-inline-alert--error'
                }`}
                role="alert"
              >
                <span>{feedbackBanner.mensaje}</span>
                <button
                  type="button"
                  onClick={() => setFeedbackBanner(null)}
                  className="ticket-inline-alert-close"
                  aria-label="Cerrar aviso"
                >
                  ✕
                </button>
              </div>
            )}

            <DetalleTicketCard
              ticket={ticket}
              coordenadasTicket={coordenadasTicket}
              esMunicipalOrAdmin={esMunicipalOrAdmin && Number.isFinite(idNumericoTicket)}
              esSupervisor={esSupervisor}
              puedeSubsanarSupervisor={puedeSubsanarSupervisor}
              estaEnRevision={estaEnRevision}
              esCerrado={esCerrado}
              formatearUbicacion={formatearUbicacion}
              onAbrirCompartir={() => setModalCompartirAbierto(true)}
              onAbrirSubsanacion={() => setShowSubsideModal(true)}
              onAbrirMapa={handleAbrirMapa}
              onAbrirAuditoria={handleOpenAuditModal}
            />
          </div>

          <aside className="ticket-bitacora-panel" aria-label="Bitácora del ticket">
            <div className="ticket-bitacora-header">
              <div>
                <h3 className="ticket-bitacora-title">Bitácora del Ticket</h3>
                <p className="ticket-bitacora-subtitle">Historial de acciones registradas</p>
              </div>
              <span className="ticket-bitacora-count">{eventosBitacora.length}</span>
            </div>

            <div className="ticket-bitacora-sticky-wrapper">
              <BitacoraTicket
                eventos={eventosBitacora}
                orden={ordenBitacora}
                onCambiarOrden={setOrdenBitacora}
                cargando={cargandoBitacora}
              />
            </div>
          </aside>
        </div>
      </main>

      {Number.isFinite(idNumericoTicket) && (
        <CompartirTicketModal
          isOpen={modalCompartirAbierto}
          idTicket={idNumericoTicket}
          codigoTicket={ticket.codigo || ticket.cod_consulta_externa}
          codigoConsultaInicial={ticket.cod_consulta_externa}
          fechaExpiracionInicial={ticket.fecha_expiracion_consulta}
          onClose={() => setModalCompartirAbierto(false)}
          onEnlaceGenerado={handleEnlaceGenerado}
        />
      )}

      {showMapModal && coordenadasTicket && (
        <div
          className="ticket-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Ubicación del ticket en el mapa"
          onClick={() => setShowMapModal(false)}
        >
          <div className="ticket-map-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="ticket-map-modal-header">
              <div>
                <h3>Ubicación en el Mapa</h3>
                <p className="ticket-map-modal-coords">
                  Lat: {coordenadasTicket.lat.toFixed(4)}, Long: {coordenadasTicket.lng.toFixed(4)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowMapModal(false)}
                className="ticket-subside-modal-close"
                aria-label="Cerrar mapa"
              >
                ✕
              </button>
            </div>

            <div className="ticket-map-canvas-wrap">
              <MapaZonasImpacto
                zonas={zonasMapaTicket}
                centro={[coordenadasTicket.lat, coordenadasTicket.lng]}
                zoomInicial={16}
                comandoVista={comandoMapa}
              />
            </div>

            <div className="ticket-modal-actions">
              <button
                type="button"
                onClick={() => setShowMapModal(false)}
                className="ticket-btn-modal-back"
              >
                Cerrar
              </button>
              <button
                type="button"
                onClick={handleVerEnGoogleMaps}
                className="ticket-btn-modal-confirm"
              >
                Ver en Maps
              </button>
            </div>
          </div>
        </div>
      )}

      {showSubsideModal && puedeSubsanarSupervisor && (
        <div
          className="ticket-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Subsanación y carga de evidencia"
        >
          <div className="ticket-subside-modal-card">
            <div className="ticket-subside-modal-top">
              <button
                type="button"
                onClick={() => setShowSubsideModal(false)}
                className="ticket-subside-modal-close"
                aria-label="Cerrar ventana de subsanación"
              >
                ✕
              </button>
            </div>
            <SupervisorSubsideForm
              ticketId={id!}
              onSuccess={handleSubsanacionExitosa}
              onCancel={() => setShowSubsideModal(false)}
              apiService={api}
            />
          </div>
        </div>
      )}

      {showAuditModal && (
        <div className="ticket-modal-backdrop">
          <div className="ticket-modal-card">
            <h3>
              Auditoría de Ticket: <span className="text-highlight">{auditDecision}</span>
            </h3>
            <p className="ticket-modal-subtitle">
              Ingrese el motivo o comentario formal que quedará registrado en el historial del ticket.
            </p>

            {auditError && (
              <div className="ticket-modal-alert-error" role="alert">
                {auditError}
              </div>
            )}

            <div className="ticket-modal-content">
              <div className="ticket-form-group">
                <label>
                  Comentario u Observación <span className="required-star">*</span>
                </label>
                <textarea
                  rows={4}
                  value={auditComentario}
                  onChange={(e) => {
                    setAuditComentario(e.target.value);
                    if (auditError) setAuditError('');
                  }}
                  placeholder="Describa el motivo de la decisión..."
                  required
                />
              </div>
            </div>

            <div className="ticket-modal-actions">
              <button
                type="button"
                onClick={() => {
                  setShowAuditModal(false);
                  setAuditError('');
                }}
                disabled={submittingAudit}
                className="ticket-btn-modal-back"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={handleConfirmAuditoria}
                disabled={submittingAudit}
                className="ticket-btn-modal-confirm"
              >
                {submittingAudit ? 'Guardando...' : 'Confirmar Decisión'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}