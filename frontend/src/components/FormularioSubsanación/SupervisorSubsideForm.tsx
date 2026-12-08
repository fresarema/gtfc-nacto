import React, { useEffect, useRef, useState } from 'react';
import './SupervisorSubsideForm.css';

interface SupervisorSubsideFormProps {
  ticketId: number | string;
  onSuccess: () => void;
  onCancel: () => void;
  apiService: any;
}

export default function SupervisorSubsideForm({
  ticketId,
  onSuccess,
  onCancel,
  apiService,
}: SupervisorSubsideFormProps) {
  const [comentario, setComentario] = useState<string>('');
  const [fotoEvidencia, setFotoEvidencia] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [successMessage, setSuccessMessage] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string>('');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!fotoEvidencia) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(fotoEvidencia);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [fotoEvidencia]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setErrorMsg('');
    const archivo = e.target.files?.[0] || null;
    if (!archivo) {
      setFotoEvidencia(null);
      return;
    }
    if (!archivo.type.startsWith('image/')) {
      setErrorMsg('Debe seleccionar un archivo de imagen válido (JPG, PNG o WEBP).');
      setFotoEvidencia(null);
      return;
    }
    setFotoEvidencia(archivo);
  };

  const handleRemoveFile = () => {
    setFotoEvidencia(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');

    if (!comentario.trim() && !fotoEvidencia) {
      setErrorMsg('Debe ingresar un comentario de la solución o adjuntar evidencia fotográfica.');
      return;
    }

    try {
      setSubmitting(true);
      setSuccessMessage(false);

      const formData = new FormData();
      formData.append('descripcion_solucion', comentario.trim());
      if (fotoEvidencia) {
        formData.append('foto_evidencia', fotoEvidencia);
      }

      await Promise.all([
        apiService.post(`/tickets/${ticketId}/subsanar/`, formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
        }),
        new Promise((resolve) => setTimeout(resolve, 1200)),
      ]);

      setSubmitting(false);
      setSuccessMessage(true);

      setTimeout(() => {
        setSuccessMessage(false);
        onSuccess();
      }, 1400);
    } catch (err: any) {
      console.error('Error al enviar subsanación:', err);
      setSubmitting(false);
      setErrorMsg(
        err?.response?.data?.error ||
          err?.response?.data?.detail ||
          'Ocurrió un error al enviar la subsanación.'
      );
    }
  };

  return (
    <>
      <section
        className="supervisor-subsanar-section"
        aria-label="Módulo de Subsanación y Carga de Evidencia"
      >
        <div className="subsanar-header">
          <span className="subsanar-badge">Subsanación de Ticket</span>
          <h3>Módulo de Subsanación y Carga de Evidencia</h3>
          <p className="subsanar-subtitle">
            Detalle las acciones ejecutadas en terreno y adjunte la fotografía de respaldo.
          </p>
        </div>

        {errorMsg && (
          <div className="subsanar-error" role="alert">
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit} className="subsanar-form">
          <div className="form-group">
            <label htmlFor="subsanar-comentario">
              Descripción de la Solución / Acciones Realizadas{' '}
              <span className="required-star">*</span>
            </label>
            <textarea
              id="subsanar-comentario"
              rows={4}
              value={comentario}
              onChange={(e) => setComentario(e.target.value)}
              placeholder="Detalle las acciones adoptadas para corregir la observación en terreno..."
              disabled={submitting || successMessage}
              required
            />
          </div>

          <div className="form-group">
            <label htmlFor="subsanar-foto">
              Fotografía de Evidencia Subsanada <span className="required-star">*</span>
            </label>

            <input
              ref={fileInputRef}
              id="subsanar-foto"
              type="file"
              accept="image/*"
              onChange={handleFileChange}
              className="subsanar-file-input"
              disabled={submitting || successMessage}
              required={!fotoEvidencia}
            />

            {!fotoEvidencia ? (
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="subsanar-dropzone"
                disabled={submitting || successMessage}
              >
                <span className="subsanar-dropzone-title">
                  Seleccionar fotografía de evidencia
                </span>
                <span className="subsanar-dropzone-hint">JPG, PNG o WEBP</span>
              </button>
            ) : (
              <div className="subsanar-preview">
                {previewUrl && (
                  <img
                    src={previewUrl}
                    alt="Vista previa de evidencia subsanada"
                    className="subsanar-preview-img"
                  />
                )}
                <div className="subsanar-preview-info">
                  <span className="subsanar-file-name">{fotoEvidencia.name}</span>
                  <span className="subsanar-file-meta">
                    {(fotoEvidencia.size / 1024).toFixed(0)} KB
                  </span>
                  <div className="subsanar-file-actions">
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="subsanar-link-btn"
                      disabled={submitting || successMessage}
                    >
                      Cambiar archivo
                    </button>
                    <button
                      type="button"
                      onClick={handleRemoveFile}
                      className="subsanar-link-btn is-danger"
                      disabled={submitting || successMessage}
                    >
                      Quitar
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="subsanar-actions">
            <button
              type="button"
              onClick={onCancel}
              className="btn-cancel"
              disabled={submitting || successMessage}
            >
              Volver al Panel
            </button>
            <button
              type="submit"
              disabled={submitting || successMessage}
              className="btn-submit-subsanacion"
            >
              {submitting ? 'Enviando...' : 'Enviar Evidencia de Subsanación'}
            </button>
          </div>
        </form>
      </section>

      {submitting && (
        <div
          className="subsanar-overlay"
          role="status"
          aria-live="polite"
          aria-label="Enviando subsanación"
        >
          <div className="subsanar-alert-card">
            <div className="subsanar-spinner" />
            <h3>Enviando subsanación...</h3>
            <p>
              Por favor espere mientras se sube la evidencia y se registra la subsanación en el
              ticket.
            </p>
          </div>
        </div>
      )}

      {successMessage && (
        <div
          className="subsanar-overlay"
          role="status"
          aria-live="polite"
          aria-label="Subsanación enviada"
        >
          <div className="subsanar-alert-card success-card">
            <div className="subsanar-success-icon">✓</div>
            <h3>¡Subsanación Enviada!</h3>
            <p>
              La evidencia de subsanación se registró correctamente. Actualizando vista del
              ticket...
            </p>
          </div>
        </div>
      )}
    </>
  );
}