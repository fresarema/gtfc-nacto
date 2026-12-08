import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useGeolocation } from '../../Hooks/useGeolocation';
import { useObservationForm } from '../../Hooks/useObservationForm';
import FormularioCreacionObservacion from '../../components/FormularioCreacionObservacion/FormularioCreacionObservacion';
import MapaZonasImpacto from '../../components/MapaZonasImpacto/MapaZonasImpacto';
import './CreateObservationPage.css';
import fondo from '../../assets/whiteBG.png';

export default function CreateObservationPage() {
  const navigate = useNavigate();

  const userDataString = localStorage.getItem('user_data');
  const usuario = userDataString ? JSON.parse(userDataString) : null;
  const rol = usuario?.rol?.toLowerCase() || '';

  const handleVolver = () => {
    if (rol.includes('fiscalizador')) {
      navigate('/fiscalizadorHome');
    } else {
      navigate('/dashboard');
    }
  };

  // Hook GPS automático
  const { latitud: gpsLat, longitud: gpsLng } = useGeolocation();

  // Interruptor principal: 'automatica' | 'manual'
  const [modoUbicacion, setModoUbicacion] = useState<'automatica' | 'manual'>('automatica');
  const [modalMapaAbierto, setModalMapaAbierto] = useState<boolean>(false);
  const [latManual, setLatManual] = useState<string>('');
  const [lngManual, setLngManual] = useState<string>('');
  const [coordsTempMapa, setCoordsTempMapa] = useState<{ lat: number; lng: number } | null>(
    null
  );

  const esManual = modoUbicacion === 'manual';
  const latitudActiva = esManual ? latManual : gpsLat;
  const longitudActiva = esManual ? lngManual : gpsLng;

  const {
    empresas,
    idEmpresa,
    setIdEmpresa,
    prioridad,
    setPrioridad,
    plazo,
    setPlazo,
    descripcion,
    setDescripcion,
    fotografiaB64,
    setFotografiaB64,
    empresaSeleccionada,
  } = useObservationForm();

  // Arreglo de fotografías adjuntas (base64)
  const [fotografiasB64, setFotografiasB64] = useState<string[]>(() =>
    fotografiaB64 ? [fotografiaB64] : []
  );

  // Estados para control de envío, alertas en pantalla y mensajes del overlay
  const [submitting, setSubmitting] = useState(false);
  const [successMessage, setSuccessMessage] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [alertModal, setAlertModal] = useState<{
    title: string;
    message: string;
  } | null>(null);
  const [showPreview, setShowPreview] = useState(false);

  const handleCambiarModoUbicacion = (nuevoModo: 'automatica' | 'manual') => {
    setModoUbicacion(nuevoModo);
    if (nuevoModo === 'automatica') {
      setModalMapaAbierto(false);
      setCoordsTempMapa(null);
    }
  };

  const mostrarAlerta = (message: string, title = 'Aviso de Validación') => {
    setErrorMessage(message);
    setAlertModal({ title, message });
  };

  const leerArchivoComoBase64 = (file: File): Promise<string> =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === 'string') {
          resolve(reader.result);
        } else {
          reject(new Error('No se pudo leer la imagen.'));
        }
      };
      reader.onerror = () => reject(reader.error || new Error('Error al leer archivo.'));
      reader.readAsDataURL(file);
    });

  const handleMultipleImagesChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const archivos = Array.from(e.target.files || []);
    e.target.value = '';
    if (archivos.length === 0) return;

    const validos = archivos.filter((file) => file.type.startsWith('image/'));
    if (validos.length !== archivos.length) {
      mostrarAlerta('Solo se permiten archivos de imagen válidos.', 'Formato no válido');
    }
    if (validos.length === 0) return;

    try {
      const nuevasImagenes = await Promise.all(validos.map(leerArchivoComoBase64));
      setFotografiasB64((prev) => {
        const combinadas = [...prev, ...nuevasImagenes];
        setFotografiaB64(combinadas[0] || '');
        return combinadas;
      });
    } catch (err) {
      console.error('Error al procesar imágenes:', err);
      mostrarAlerta('Ocurrió un error al cargar una o más fotografías.', 'Error de carga');
    }
  };

  const handleRemoveImageAt = (indexToRemove: number) => {
    setFotografiasB64((prev) => {
      const restantes = prev.filter((_, idx) => idx !== indexToRemove);
      setFotografiaB64(restantes[0] || '');
      return restantes;
    });
  };

  const handleClearImages = () => {
    setFotografiasB64([]);
    setFotografiaB64('');
  };

  // Función auxiliar para limitar a 5 decimales de forma segura
  const formatearCoordenada = (val: string | number | null) => {
    if (val === null || val === undefined || val === '') return '';
    const num = Number(val);
    return isNaN(num) ? String(val) : num.toFixed(5);
  };

  // Función para abrir la URL web de mapas en cualquier dispositivo
  const abrirMapaPredeterminado = (lat: string | number, lng: string | number) => {
    if (!lat || !lng) return;
    const webUrl = `https://www.google.com/maps/search/?api=1&query=${lat},${lng}`;
    window.open(webUrl, '_blank');
  };

  const handleAbrirModalUbicacionManual = () => {
    const latNum = Number(latManual);
    const lngNum = Number(lngManual);
    if (
      latManual !== '' &&
      lngManual !== '' &&
      Number.isFinite(latNum) &&
      Number.isFinite(lngNum)
    ) {
      setCoordsTempMapa({ lat: latNum, lng: lngNum });
    } else {
      setCoordsTempMapa(null);
    }
    setModalMapaAbierto(true);
  };

  const handleConfirmarUbicacionManual = () => {
    if (!coordsTempMapa) return;
    setLatManual(String(coordsTempMapa.lat));
    setLngManual(String(coordsTempMapa.lng));
    setCoordsTempMapa(null);
    setModalMapaAbierto(false);
  };

  // Restricción de números negativos y caracteres no válidos en Plazo
  const handlePlazoChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const valor = e.target.value;
    if (valor === '') {
      setPlazo('');
      return;
    }
    const numero = Number(valor);
    if (!Number.isNaN(numero) && numero >= 0) {
      setPlazo(valor);
    }
  };

  const handlePlazoKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === '-' || e.key === 'e' || e.key === 'E' || e.key === '+') {
      e.preventDefault();
    }
  };

  const fotosAdjuntas =
    fotografiasB64.length > 0 ? fotografiasB64 : fotografiaB64 ? [fotografiaB64] : [];

  const handleOpenPreview = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage('');

    if (!idEmpresa) {
      mostrarAlerta('Debe seleccionar una empresa fiscalizada.');
      return;
    }
    const plazoNum = Number(plazo);
    if (!plazo || Number.isNaN(plazoNum) || plazoNum <= 0) {
      mostrarAlerta(
        'Debe ingresar un plazo válido mayor a 0 en días hábiles (no se permiten números negativos).'
      );
      return;
    }
    if (!descripcion.trim()) {
      mostrarAlerta('La descripción de la observación es obligatoria.');
      return;
    }
    if (!latitudActiva || !longitudActiva) {
      mostrarAlerta(
        esManual
          ? 'Debe seleccionar una ubicación en el mapa manual antes de continuar.'
          : 'No se ha podido capturar la ubicación GPS automáticamente. Cambie a Ubicación manual o permita el acceso al GPS.',
        'Ubicación no disponible'
      );
      return;
    }
    if (fotosAdjuntas.length === 0) {
      mostrarAlerta(
        'Debe adjuntar o capturar al menos una fotografía de evidencia obligatoriamente.'
      );
      return;
    }

    setShowPreview(true);
  };

  const handleConfirmSubmit = async () => {
    try {
      setShowPreview(false);
      setSubmitting(true);
      setErrorMessage('');

      await new Promise((r) => setTimeout(r, 50));

      const token = localStorage.getItem('access_token');

      const payload = {
        id_empresa: idEmpresa,
        prioridad: prioridad,
        dias_plazo: plazo,
        descripcion: descripcion,
        ubicacion_observacion: {
          latitud: Number(latitudActiva),
          longitud: Number(longitudActiva),
        },
        origen_ubicacion: esManual ? 'manual' : 'automatica',
        fotografia_b64: fotosAdjuntas[0],
        fotografias_b64: fotosAdjuntas,
      };

      await Promise.all([
        api.post('/observaciones/', payload, {
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
        }),
        new Promise((resolve) => setTimeout(resolve, 3000)),
      ]);

      setSubmitting(false);
      setSuccessMessage(true);

      setTimeout(() => {
        navigate('/dashboard');
      }, 1500);
    } catch (err: any) {
      console.error('Error al registrar observación:', err);
      setSubmitting(false);
      setErrorMessage(
        err.response?.data?.error || 'Ocurrió un error al guardar la observación.'
      );
    }
  };

  const latCentroMapa = Number(latManual);
  const lngCentroMapa = Number(lngManual);
  const centroMapa: [number, number] =
    latManual !== '' &&
    lngManual !== '' &&
    Number.isFinite(latCentroMapa) &&
    Number.isFinite(lngCentroMapa)
      ? [latCentroMapa, lngCentroMapa]
      : [-37.4689, -72.3527];

  return (
    <div
      className="create-obs-container"
      style={{ backgroundImage: `url(${fondo})` }}
    >
      <div className="create-obs-card">
        <div className="create-obs-topbar">
          <div className="create-obs-header">
            <h2>Registrar Observación en Terreno</h2>
            <p>Ingrese los detalles y la evidencia recopilada durante la fiscalización.</p>
            <span className="geo-status-indicator">
              {esManual
                ? latManual && lngManual
                  ? 'Ubicación manual seleccionada'
                  : 'Modo ubicación manual activo (sin punto fijado)'
                : gpsLat && gpsLng
                  ? 'Ubicación GPS detectada automáticamente'
                  : 'Obteniendo ubicación GPS automática...'}
            </span>
          </div>
        </div>

        {errorMessage && <div className="dashboard-error-banner">{errorMessage}</div>}

        <FormularioCreacionObservacion
          empresas={empresas}
          idEmpresa={idEmpresa}
          onChangeIdEmpresa={setIdEmpresa}
          prioridad={prioridad}
          onChangePrioridad={setPrioridad}
          plazo={plazo}
          onChangePlazo={handlePlazoChange}
          onKeyDownPlazo={handlePlazoKeyDown}
          descripcion={descripcion}
          onChangeDescripcion={setDescripcion}
          esManual={esManual}
          onCambiarModoUbicacion={handleCambiarModoUbicacion}
          latitudVisible={formatearCoordenada(latitudActiva)}
          longitudVisible={formatearCoordenada(longitudActiva)}
          tieneUbicacionManual={Boolean(latManual && lngManual)}
          tieneUbicacionActiva={Boolean(latitudActiva && longitudActiva)}
          onAbrirModalUbicacionManual={handleAbrirModalUbicacionManual}
          onAbrirMapaExterno={() => abrirMapaPredeterminado(latitudActiva, longitudActiva)}
          fotosAdjuntas={fotosAdjuntas}
          onChangeImages={handleMultipleImagesChange}
          onRemoveImageAt={handleRemoveImageAt}
          onClearImages={handleClearImages}
          onVolver={handleVolver}
          onSubmit={handleOpenPreview}
        />
      </div>

      {/* MODAL DE UBICACIÓN MANUAL REUTILIZANDO MapaZonasImpacto */}
      {esManual && modalMapaAbierto && (
        <div
          className="obs-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Seleccionar ubicación manual en el mapa"
          onClick={() => {
            setCoordsTempMapa(null);
            setModalMapaAbierto(false);
          }}
        >
          <div className="obs-modal-card" onClick={(e) => e.stopPropagation()}>
            <h3>Seleccionar Ubicación Manual</h3>
            <p className="obs-modal-subtitle">
              Haz clic en el mapa para fijar la ubicación de creación del ticket.
            </p>

            <MapaZonasImpacto
              centro={centroMapa}
              zoomInicial={15}
              alturaMapa={340}
              permitirSeleccionManual
              ubicacionSeleccionada={coordsTempMapa}
              onSeleccionarUbicacion={(lat, lng) => setCoordsTempMapa({ lat, lng })}
            />

            <div className="obs-preview-content" style={{ marginTop: '1rem' }}>
              <div className="form-row">
                <div className="obs-preview-item">
                  <strong>Latitud:</strong>{' '}
                  {coordsTempMapa ? coordsTempMapa.lat.toFixed(5) : 'Haz clic en el mapa'}
                </div>
                <div className="obs-preview-item">
                  <strong>Longitud:</strong>{' '}
                  {coordsTempMapa ? coordsTempMapa.lng.toFixed(5) : 'Haz clic en el mapa'}
                </div>
              </div>
            </div>

            <div className="obs-modal-actions">
              <button
                type="button"
                className="btn-modal-back"
                onClick={() => {
                  setCoordsTempMapa(null);
                  setModalMapaAbierto(false);
                }}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="btn-modal-confirm"
                disabled={!coordsTempMapa}
                onClick={handleConfirmarUbicacionManual}
              >
                Usar esta ubicación
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ALERTA EN PANTALLA */}
      {alertModal && (
        <div
          className="submitting-overlay"
          role="dialog"
          aria-modal="true"
          aria-label={alertModal.title}
          onClick={() => setAlertModal(null)}
        >
          <div className="submitting-alert-card" onClick={(e) => e.stopPropagation()}>
            <h3>{alertModal.title}</h3>
            <p>{alertModal.message}</p>
            <button
              type="button"
              onClick={() => setAlertModal(null)}
              className="btn-modal-confirm"
              style={{ width: '100%', marginTop: '0.5rem' }}
            >
              Aceptar
            </button>
          </div>
        </div>
      )}

      {/* MODAL DE PREVISUALIZACIÓN */}
      {showPreview && (
        <div className="obs-modal-backdrop">
          <div className="obs-modal-card">
            <h3>Previsualización de la Observación</h3>
            <p className="obs-modal-subtitle">
              Verifique que los datos ingresados sean correctos antes de registrar formalmente la observación en terreno.
            </p>

            <div className="obs-preview-content">
              <div className="obs-preview-item highlight">
                <strong>Empresa Fiscalizada:</strong>{' '}
                <span className="text-empresa">{empresaSeleccionada?.razon_social}</span> ({empresaSeleccionada?.rut_empresa})
              </div>

              <div className="form-row">
                <div className="obs-preview-item">
                  <strong>Prioridad:</strong> {prioridad}
                </div>
                <div className="obs-preview-item">
                  <strong>Plazo:</strong> {plazo} días hábiles
                </div>
              </div>

              <div className="obs-preview-item">
                <strong>Descripción:</strong>
                <p className="obs-preview-desc">{descripcion}</p>
              </div>

              <div className="form-row">
                <div className="obs-preview-item">
                  <strong>Latitud ({esManual ? 'Manual' : 'Automática'}):</strong>{' '}
                  {formatearCoordenada(latitudActiva) || 'No disponible'}
                </div>
                <div className="obs-preview-item">
                  <strong>Longitud ({esManual ? 'Manual' : 'Automática'}):</strong>{' '}
                  {formatearCoordenada(longitudActiva) || 'No disponible'}
                </div>
              </div>

              {latitudActiva && longitudActiva && (
                <div className="obs-preview-item" style={{ marginTop: '-0.5rem' }}>
                  <button
                    type="button"
                    onClick={() => abrirMapaPredeterminado(latitudActiva, longitudActiva)}
                    style={{
                      background: '#f1f5f9',
                      border: '1px solid #cbd5e1',
                      color: '#334155',
                      padding: '0.4rem 0.8rem',
                      borderRadius: '0.375rem',
                      cursor: 'pointer',
                      fontSize: '0.85rem',
                      fontWeight: 500,
                      width: '100%',
                    }}
                  >
                    Abrir ubicación en la aplicación de mapas
                  </button>
                </div>
              )}

              {fotosAdjuntas.length > 0 && (
                <div className="obs-preview-item">
                  <strong>Fotografías de Evidencia Adjuntas ({fotosAdjuntas.length}):</strong>
                  <div className="obs-preview-grid">
                    {fotosAdjuntas.map((imgSrc, idx) => (
                      <div key={idx} className="obs-preview-img-container">
                        <img src={imgSrc} alt={`Evidencia ${idx + 1}`} className="obs-preview-img" />
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="obs-modal-actions">
              <button
                type="button"
                onClick={() => setShowPreview(false)}
                disabled={submitting}
                className="btn-modal-back"
              >
                Volver a Editar
              </button>
              <button
                type="button"
                onClick={handleConfirmSubmit}
                disabled={submitting}
                className="btn-modal-confirm"
              >
                Confirmar y Enviar
              </button>
            </div>
          </div>
        </div>
      )}

      {submitting && (
        <div className="submitting-overlay">
          <div className="submitting-alert-card">
            <div className="spinner-loader"></div>
            <h3>Registrando observación...</h3>
            <p>Por favor espere mientras se transmite la evidencia y se confirma el registro en el servidor.</p>
          </div>
        </div>
      )}

      {successMessage && (
        <div className="submitting-overlay">
          <div className="submitting-alert-card success-card">
            <div className="success-icon-badge">✓</div>
            <h3>¡Registro Exitoso!</h3>
            <p>La observación en terreno ha sido guardada correctamente. Redirigiendo al panel...</p>
          </div>
        </div>
      )}
    </div>
  );
}