import React from 'react';
import './FormularioCreacionObservacion.css';

export interface EmpresaObservacionItem {
  id_empresa: number | string;
  razon_social: string;
  rut_empresa: string;
}

interface FormularioCreacionObservacionProps {
  empresas: EmpresaObservacionItem[];
  idEmpresa: string;
  onChangeIdEmpresa: (value: string) => void;
  prioridad: string;
  onChangePrioridad: (value: string) => void;
  plazo: string;
  onChangePlazo: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onKeyDownPlazo: (e: React.KeyboardEvent<HTMLInputElement>) => void;
  descripcion: string;
  onChangeDescripcion: (value: string) => void;
  esManual: boolean;
  onCambiarModoUbicacion: (nuevoModo: 'automatica' | 'manual') => void;
  latitudVisible: string;
  longitudVisible: string;
  tieneUbicacionManual: boolean;
  tieneUbicacionActiva: boolean;
  onAbrirModalUbicacionManual: () => void;
  onAbrirMapaExterno: () => void;
  fotosAdjuntas: string[];
  onChangeImages: (e: React.ChangeEvent<HTMLInputElement>) => void;
  onRemoveImageAt: (indexToRemove: number) => void;
  onClearImages: () => void;
  onVolver: () => void;
  onSubmit: (e: React.FormEvent) => void;
}

export default function FormularioCreacionObservacion({
  empresas,
  idEmpresa,
  onChangeIdEmpresa,
  prioridad,
  onChangePrioridad,
  plazo,
  onChangePlazo,
  onKeyDownPlazo,
  descripcion,
  onChangeDescripcion,
  esManual,
  onCambiarModoUbicacion,
  latitudVisible,
  longitudVisible,
  tieneUbicacionManual,
  tieneUbicacionActiva,
  onAbrirModalUbicacionManual,
  onAbrirMapaExterno,
  fotosAdjuntas,
  onChangeImages,
  onRemoveImageAt,
  onClearImages,
  onVolver,
  onSubmit,
}: FormularioCreacionObservacionProps) {
  return (
    <form onSubmit={onSubmit} className="create-obs-form">
      <div className="form-group">
        <label>
          Empresa Fiscalizadora <span className="required-star">*</span>
        </label>
        <select
          value={idEmpresa}
          onChange={(e) => onChangeIdEmpresa(e.target.value)}
          required
        >
          <option value="">Seleccione una empresa...</option>
          {empresas.map((emp) => (
            <option key={emp.id_empresa} value={emp.id_empresa}>
              {emp.razon_social} ({emp.rut_empresa})
            </option>
          ))}
        </select>
      </div>

      <div className="form-row">
        <div className="form-group">
          <label>Prioridad</label>
          <select value={prioridad} onChange={(e) => onChangePrioridad(e.target.value)}>
            <option>Urgente</option>
            <option>Muy alta</option>
            <option>Alta</option>
            <option>Normal</option>
            <option>Baja</option>
          </select>
        </div>

        <div className="form-group">
          <label>
            Plazo (Días hábiles) <span className="required-star">*</span>
          </label>
          <input
            type="number"
            min={1}
            step={1}
            value={plazo}
            onChange={onChangePlazo}
            onKeyDown={onKeyDownPlazo}
            required
          />
        </div>
      </div>

      <div className="form-group">
        <label>
          Descripción de la Observación <span className="required-star">*</span>
        </label>
        <textarea
          rows={4}
          placeholder="Detalle la observación encontrada en terreno..."
          value={descripcion}
          onChange={(e) => onChangeDescripcion(e.target.value)}
          required
        />
      </div>

      {/* INTERRUPTOR DE TIPO DE UBICACIÓN */}
      <div className="form-group">
        <label>
          Ubicación de Creación del Ticket <span className="required-star">*</span>
        </label>
        <div className="ubicacion-switch" role="tablist" aria-label="Tipo de ubicación">
          <button
            type="button"
            role="tab"
            aria-selected={!esManual}
            className={`ubicacion-switch-btn ${!esManual ? 'is-active' : ''}`}
            onClick={() => onCambiarModoUbicacion('automatica')}
          >
            Ubicación automática
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={esManual}
            className={`ubicacion-switch-btn ${esManual ? 'is-active' : ''}`}
            onClick={() => onCambiarModoUbicacion('manual')}
          >
            Ubicación manual
          </button>
        </div>
      </div>

      {/* COORDENADAS FIJAS EN EL MISMO LUGAR */}
      <div className="form-row">
        <div className="form-group">
          <label>Latitud</label>
          <input
            type="text"
            value={latitudVisible}
            readOnly
            className="input-readonly"
            placeholder={
              esManual ? 'Seleccione un punto en el mapa...' : 'Obteniendo latitud...'
            }
          />
        </div>
        <div className="form-group">
          <label>Longitud</label>
          <input
            type="text"
            value={longitudVisible}
            readOnly
            className="input-readonly"
            placeholder={
              esManual ? 'Seleccione un punto en el mapa...' : 'Obteniendo longitud...'
            }
          />
        </div>
      </div>

      {/* FILA DE ACCIONES CON POSICIÓN FIJA */}
      <div className="location-actions-grid">
        <div className="location-actions-left">
          {esManual && (
            <button
              type="button"
              onClick={onAbrirModalUbicacionManual}
              className="btn-ubicacion-toggle active"
            >
              {tieneUbicacionManual ? 'Cambiar punto en el mapa' : 'Seleccionar en el mapa'}
            </button>
          )}
        </div>

        <div className="location-actions-right">
          {tieneUbicacionActiva && (
            <button
              type="button"
              onClick={onAbrirMapaExterno}
              className="btn-ubicacion-externa"
            >
              Abrir ubicación exacta en el mapa
            </button>
          )}
        </div>
      </div>

      {/* SECCIÓN FOTOGRAFÍAS (MÚLTIPLES) */}
      <div className="form-group">
        <label>
          Fotografías de Evidencia (Obligatoria al menos una){' '}
          <span className="required-star">*</span>
        </label>

        <div className="media-picker-container">
          <label htmlFor="camera-input" className="media-btn-option camera-option">
            <span>Tomar Foto con Cámara</span>
          </label>
          <input
            id="camera-input"
            type="file"
            accept="image/*"
            capture="environment"
            onChange={onChangeImages}
            style={{ display: 'none' }}
          />

          <label htmlFor="gallery-input" className="media-btn-option gallery-option">
            <span>Seleccionar Archivos</span>
          </label>
          <input
            id="gallery-input"
            type="file"
            accept="image/*"
            multiple
            onChange={onChangeImages}
            style={{ display: 'none' }}
          />
        </div>

        {fotosAdjuntas.length > 0 && (
          <div className="media-gallery-list">
            <div className="media-gallery-header">
              <span className="success-text">
                {fotosAdjuntas.length}{' '}
                {fotosAdjuntas.length === 1
                  ? 'fotografía cargada'
                  : 'fotografías cargadas'}
              </span>
              <button
                type="button"
                onClick={onClearImages}
                className="btn-remove-image"
              >
                Quitar todas
              </button>
            </div>

            {fotosAdjuntas.map((imgSrc, idx) => (
              <div key={idx} className="media-preview-box">
                <img
                  src={imgSrc}
                  alt={`Vista previa ${idx + 1}`}
                  className="media-thumb"
                />
                <div className="media-info-text">
                  <span className="media-item-title">Evidencia #{idx + 1}</span>
                  <button
                    type="button"
                    onClick={() => onRemoveImageAt(idx)}
                    className="btn-remove-image"
                  >
                    Quitar
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="form-actions">
        <button
          type="button"
          onClick={onVolver}
          className="btn-cancelar"
        >
          Volver
        </button>
        <button
          type="submit"
          className="btn-submit"
        >
          Revisar y Enviar
        </button>
      </div>
    </form>
  );
}