import React, { useCallback, useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import api from '../../services/api';
import BitacoraTicket, {
  type EventoBitacora,
} from '../../components/BitacoraTicket/BitacoraTicket';
import './ConsultaExternaTicketPage.css';
import fondo from '../../assets/whiteBG.png';

interface TicketConsultaExterna {
  id?: number | string;
  id_ticket?: number | string;
  codigo?: string;
  cod_consulta_externa?: string;
  estado?: string;
  prioridad?: string;
  fecha_registro?: string;
  fecha_vencimiento?: string;
  fecha_expiracion_consulta?: string;
  descripcion?: string;
  empresa_asignada?: string;
  empresa_nombre?: string;
  razon_social?: string;
  ubicacion_observacion?: unknown;
  fotografias?: string[];
  historial?: EventoBitacora[];
  bitacora?: EventoBitacora[];
}

export default function ConsultaExternaTicketPage() {
  const { codigo } = useParams<{ codigo: string }>();

  const [ticket, setTicket] = useState<TicketConsultaExterna | null>(null);
  const [eventos, setEventos] = useState<EventoBitacora[]>([]);
  const [ordenBitacora, setOrdenBitacora] = useState<'asc' | 'desc'>('asc');
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>('');
  const [expirado, setExpirado] = useState<boolean>(false);

  const apiBaseUrl = 'http://localhost:8000';

  const cargarConsultaExterna = useCallback(async () => {
    if (!codigo) {
      setError('No se indicó un código de consulta válido.');
      setLoading(false);
      return;
    }

    try {
      setLoading(true);
      setError('');
      setExpirado(false);

      const response = await api.get(`/tickets/consulta/${encodeURIComponent(codigo)}/`);
      const data = response.data?.ticket ?? response.data;

      setTicket(data || null);

      const listaHistorial =
        (Array.isArray(data?.historial) && data.historial) ||
        (Array.isArray(data?.bitacora) && data.bitacora) ||
        (Array.isArray(response.data?.historial) && response.data.historial) ||
        (Array.isArray(response.data?.bitacora) && response.data.bitacora) ||
        [];

      setEventos(listaHistorial);
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      const dataError = (err as { response?: { data?: { error?: string; detail?: string } } })
        ?.response?.data;
      const mensajeBackend = dataError?.error || dataError?.detail;

      if (status === 410) {
        setExpirado(true);
        setError(
          mensajeBackend ||
            'Este enlace de consulta externa ha expirado. Solicita uno nuevo al área municipal.'
        );
      } else if (status === 404) {
        setError(mensajeBackend || 'No se encontró ningún ticket asociado a este enlace.');
      } else {
        setError(mensajeBackend || 'No fue posible consultar la información del ticket.');
      }
    } finally {
      setLoading(false);
    }
  }, [codigo]);

  useEffect(() => {
    cargarConsultaExterna();
  }, [cargarConsultaExterna]);

  const formatearUbicacion = (ubicacion: unknown): string => {
    if (!ubicacion) return 'N/A';

    if (typeof ubicacion === 'object') {
      const obj = ubicacion as {
        latitud?: number | string;
        lat?: number | string;
        longitud?: number | string;
        lng?: number | string;
        lon?: number | string;
        direccion?: string;
      };
      const latNum = Number(String(obj.latitud ?? obj.lat ?? '').replace(',', '.'));
      const lngNum = Number(String(obj.longitud ?? obj.lng ?? obj.lon ?? '').replace(',', '.'));
      if (Number.isFinite(latNum) && Number.isFinite(lngNum) && obj.latitud !== undefined) {
        return `Lat: ${latNum.toFixed(4)}, Long: ${lngNum.toFixed(4)}`;
      }
      if (obj.direccion) return String(obj.direccion);
      return JSON.stringify(ubicacion);
    }

    if (typeof ubicacion === 'string') {
      const matches = ubicacion.match(/-?\d+(?:[.,]\d+)?/g);
      if (matches && matches.length >= 2) {
        const latNum = Number(matches[0].replace(',', '.'));
        const lngNum = Number(matches[1].replace(',', '.'));
        if (Number.isFinite(latNum) && Number.isFinite(lngNum)) {
          return `Lat: ${latNum.toFixed(4)}, Long: ${lngNum.toFixed(4)}`;
        }
      }
      return ubicacion;
    }

    return String(ubicacion);
  };

  if (loading) {
    return (
      <div
        className="consulta-externa-bg"
        style={{ backgroundImage: `url(${fondo})` }}
      >
        <main className="consulta-externa-container">
          <div className="consulta-externa-estado-box">
            Cargando información del ticket...
          </div>
        </main>
      </div>
    );
  }

  if (error || !ticket) {
    return (
      <div
        className="consulta-externa-bg"
        style={{ backgroundImage: `url(${fondo})` }}
      >
        <main className="consulta-externa-container">
          <div
            className={`consulta-externa-estado-box ${
              expirado
                ? 'consulta-externa-estado-box--expirado'
                : 'consulta-externa-estado-box--error'
            }`}
            role="alert"
          >
            <h2>{expirado ? 'Enlace Expirado' : 'Consulta No Disponible'}</h2>
            <p>{error || 'No se pudo cargar la consulta externa.'}</p>
          </div>
        </main>
      </div>
    );
  }

  const estadoRaw = ticket.estado || 'Sin estado';
  const claseEstado = estadoRaw.toLowerCase().replace(/\s+/g, '_');
  const codigoVisible =
    ticket.cod_consulta_externa || ticket.codigo || codigo || ticket.id_ticket || '';
  const empresaVisible =
    ticket.empresa_asignada ||
    ticket.empresa_nombre ||
    ticket.razon_social ||
    'No asignada';
  const primeraFoto = ticket.fotografias?.[0];
  const urlFotoCompleta = primeraFoto ? `${apiBaseUrl}${primeraFoto}` : null;

  return (
    <div
      className="consulta-externa-bg"
      style={{ backgroundImage: `url(${fondo})` }}
    >
      <main className="consulta-externa-container">
        <div className="consulta-externa-topbar">
          <span className="consulta-externa-pill">Consulta Externa · Solo Lectura</span>
          {ticket.fecha_expiracion_consulta && (
            <span className="consulta-externa-vigencia">
              Válido hasta: <strong>{ticket.fecha_expiracion_consulta}</strong>
            </span>
          )}
        </div>

        <div className="consulta-externa-grid">
          <section className="consulta-externa-card">
            <header className="consulta-externa-header">
              <div>
                <span className="consulta-externa-codigo">#{codigoVisible}</span>
                <h1 className="consulta-externa-titulo">Detalle del Ticket</h1>
              </div>
              <span className={`badge-estado ${claseEstado}`}>{estadoRaw}</span>
            </header>

            <div className="consulta-externa-datos-box">
              <div className="consulta-externa-columnas">
                <dl className="consulta-externa-lista">
                  <div className="consulta-externa-fila">
                    <dt>Empresa</dt>
                    <dd>{empresaVisible}</dd>
                  </div>
                  <div className="consulta-externa-fila">
                    <dt>Prioridad</dt>
                    <dd>{ticket.prioridad || 'N/A'}</dd>
                  </div>
                  <div className="consulta-externa-fila">
                    <dt>Creación</dt>
                    <dd>{ticket.fecha_registro || 'N/A'}</dd>
                  </div>
                </dl>

                <dl className="consulta-externa-lista">
                  <div className="consulta-externa-fila">
                    <dt>Vencimiento</dt>
                    <dd>{ticket.fecha_vencimiento || 'N/A'}</dd>
                  </div>
                  <div className="consulta-externa-fila">
                    <dt>Ubicación</dt>
                    <dd>{formatearUbicacion(ticket.ubicacion_observacion)}</dd>
                  </div>
                </dl>
              </div>
            </div>

            <div className="consulta-externa-seccion">
              <h3>Descripción Inicial de la Observación</h3>
              <p className="consulta-externa-descripcion">
                {ticket.descripcion || 'Sin descripción registrada.'}
              </p>
            </div>

            <div className="consulta-externa-seccion">
              <h3>Evidencia Fotográfica</h3>
              {urlFotoCompleta ? (
                <div className="consulta-externa-foto-box">
                  <div className="consulta-externa-img-wrap">
                    <img
                      src={urlFotoCompleta}
                      alt="Evidencia fotográfica del ticket"
                      onError={(e) => {
                        (e.currentTarget as HTMLImageElement).style.display = 'none';
                      }}
                    />
                  </div>
                  <a
                    href={urlFotoCompleta}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="consulta-externa-link"
                  >
                    Abrir imagen en alta resolución (pestaña nueva)
                  </a>
                </div>
              ) : (
                <p className="consulta-externa-vacio">
                  No hay fotografías adjuntas para este ticket.
                </p>
              )}
            </div>
          </section>

          <aside className="consulta-externa-bitacora-panel" aria-label="Bitácora del ticket">
            <div className="consulta-externa-bitacora-header">
              <div>
                <h2>Bitácora del Ticket</h2>
                <p>Historial de acciones registradas</p>
              </div>
              <span className="consulta-externa-bitacora-count">{eventos.length}</span>
            </div>

            <BitacoraTicket
              eventos={eventos}
              orden={ordenBitacora}
              onCambiarOrden={(nuevoOrden) => setOrdenBitacora(nuevoOrden)}
              cargando={loading}
            />
          </aside>
        </div>
      </main>
    </div>
  );
}