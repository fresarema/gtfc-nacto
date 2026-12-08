import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import Navbar from '../../components/Navbar';
import './CrearEmpresaPage.css';
import fondo from '../../assets/whiteBG.png';

const sanitizarRutEmpresa = (valor: string): string => {
  return valor.replace(/[^0-9kK-]/g, '').toUpperCase();
};

export default function CrearEmpresaPage() {
  const navigate = useNavigate();
  const [formData, setFormData] = useState({
    razon_social: '',
    rut_empresa: '',
    direccion_comercial: '',
    direccion_base_nacimiento: '',
    nombre_admin_contrato: '',
    email_admin_contrato: '',
    telefono_admin_contrato: '',
    nombre_supervisor: '',
    email_supervisor: '',
    telefono_supervisor: ''
  });
  const [submitting, setSubmitting] = useState(false);
  const [feedbackBanner, setFeedbackBanner] = useState<{
    tipo: 'success' | 'error';
    mensaje: string;
  } | null>(null);
  const [alertModal, setAlertModal] = useState<{
    tipo: 'success' | 'error';
    titulo: string;
    mensaje: string;
  } | null>(null);

  const userDataString = localStorage.getItem('user_data');
  const usuario = userDataString ? JSON.parse(userDataString) : null;
  const rol = usuario?.rol?.toLowerCase() || '';
  const esAdmin = ['administrador', 'admin'].includes(rol);

  if (!esAdmin) {
    return (
      <div className="dashboard-app-layout">
        <Navbar />
        <main className="dashboard-main-content">
          <div className="dashboard-error-banner">
            Acceso denegado. Sección exclusiva para Administradores.
          </div>
        </main>
      </div>
    );
  }

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    const valorFinal = name === 'rut_empresa' ? sanitizarRutEmpresa(value) : value;
    setFormData((prev) => ({ ...prev, [name]: valorFinal }));
  };

  const handleRutKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    const teclasPermitidas = [
      'Backspace',
      'Delete',
      'Tab',
      'Escape',
      'Enter',
      'ArrowLeft',
      'ArrowRight',
      'ArrowUp',
      'ArrowDown',
      'Home',
      'End',
    ];
    if (teclasPermitidas.includes(e.key)) return;

    if (!/^[0-9kK-]$/.test(e.key)) {
      e.preventDefault();
    }
  };

  const handleCloseAlert = () => {
    const esExito = alertModal?.tipo === 'success';
    setAlertModal(null);
    if (esExito) {
      navigate('/dashboard');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const rutLimpio = sanitizarRutEmpresa(formData.rut_empresa);

    if (!/[0-9K]/.test(rutLimpio)) {
      const mensajeError = 'El RUT de la empresa debe contener números, la letra K o guion (-).';
      setFeedbackBanner({ tipo: 'error', mensaje: mensajeError });
      setAlertModal({
        tipo: 'error',
        titulo: 'RUT no válido',
        mensaje: mensajeError,
      });
      return;
    }

    try {
      setSubmitting(true);
      setFeedbackBanner(null);
      const token = localStorage.getItem('access_token');

      await api.post(
        '/empresas/crear/',
        { ...formData, rut_empresa: rutLimpio },
        {
          headers: { Authorization: `Bearer ${token}` }
        }
      );

      const mensajeExito = '¡Empresa creada exitosamente!';
      setFeedbackBanner({ tipo: 'success', mensaje: mensajeExito });
      setAlertModal({
        tipo: 'success',
        titulo: 'Registro Completado',
        mensaje: mensajeExito,
      });
    } catch (err: any) {
      console.error('Error al registrar empresa:', err);
      const mensajeError =
        err.response?.data?.error ||
        err.response?.data?.detail ||
        'Ocurrió un error al guardar la empresa.';
      setFeedbackBanner({ tipo: 'error', mensaje: mensajeError });
      setAlertModal({
        tipo: 'error',
        titulo: 'Error al Guardar',
        mensaje: mensajeError,
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="dashboard-app-layout"
      style={{
        backgroundImage: `url(${fondo})`,
        backgroundSize: 'cover',
        backgroundPosition: 'center',
        minHeight: '100vh'
      }}
    >
      <Navbar />

      <main className="dashboard-main-content">
        <div className="admin-form-card">
          <div className="admin-form-header">
            <h2>Registrar Nueva Empresa Externa</h2>
            <p>Información corporativa y de contactos requerida.</p>
          </div>

          {feedbackBanner && (
            <div
              className={`empresa-inline-alert ${
                feedbackBanner.tipo === 'success'
                  ? 'empresa-inline-alert--success'
                  : 'empresa-inline-alert--error'
              }`}
              role="alert"
            >
              <span>{feedbackBanner.mensaje}</span>
              <button
                type="button"
                onClick={() => setFeedbackBanner(null)}
                className="empresa-inline-alert-close"
                aria-label="Cerrar aviso"
              >
                ✕
              </button>
            </div>
          )}

          <form onSubmit={handleSubmit} className="admin-form">
            <div className="form-row">
              <div className="form-group">
                <label>Razón Social <span style={{ color: '#e11d48' }}>*</span></label>
                <input
                  type="text"
                  name="razon_social"
                  placeholder="Ej. Constructora del Sur SPA"
                  value={formData.razon_social}
                  onChange={handleChange}
                  required
                />
              </div>
              <div className="form-group">
                <label>RUT Empresa <span style={{ color: '#e11d48' }}>*</span></label>
                <input
                  type="text"
                  name="rut_empresa"
                  placeholder="Ej. 76543210-K"
                  value={formData.rut_empresa}
                  onChange={handleChange}
                  onKeyDown={handleRutKeyDown}
                  inputMode="text"
                  autoComplete="off"
                  required
                />
              </div>
            </div>

            <div className="form-row">
              <div className="form-group">
                <label>Dirección Comercial</label>
                <input
                  type="text"
                  name="direccion_comercial"
                  placeholder="Ej. Av. Alemania 123"
                  value={formData.direccion_comercial}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group">
                <label>Dirección Base Nacimiento</label>
                <input
                  type="text"
                  name="direccion_base_nacimiento"
                  placeholder="Ej. Ruta Q-34 km 4"
                  value={formData.direccion_base_nacimiento}
                  onChange={handleChange}
                />
              </div>
            </div>

            <h3 className="form-section-title">Administrador de Contrato / Jefe Zonal</h3>
            <div className="form-row-three">
              <div className="form-group">
                <label>Nombre Administrador / Jefe Zonal</label>
                <input
                  type="text"
                  name="nombre_admin_contrato"
                  placeholder="Nombre completo"
                  value={formData.nombre_admin_contrato}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group">
                <label>Correo Electrónico Admin</label>
                <input
                  type="email"
                  name="email_admin_contrato"
                  placeholder="admin@empresa.cl"
                  value={formData.email_admin_contrato}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group">
                <label>Teléfono Admin</label>
                <input
                  type="text"
                  name="telefono_admin_contrato"
                  placeholder="+569..."
                  value={formData.telefono_admin_contrato}
                  onChange={handleChange}
                />
              </div>
            </div>

            <h3 className="form-section-title">Supervisor</h3>
            <div className="form-row-three">
              <div className="form-group">
                <label>Nombre Supervisor</label>
                <input
                  type="text"
                  name="nombre_supervisor"
                  placeholder="Nombre supervisor"
                  value={formData.nombre_supervisor}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group">
                <label>Correo Electrónico Supervisor</label>
                <input
                  type="email"
                  name="email_supervisor"
                  placeholder="supervisor@empresa.cl"
                  value={formData.email_supervisor}
                  onChange={handleChange}
                />
              </div>
              <div className="form-group">
                <label>Teléfono Supervisor</label>
                <input
                  type="text"
                  name="telefono_supervisor"
                  placeholder="+569..."
                  value={formData.telefono_supervisor}
                  onChange={handleChange}
                />
              </div>
            </div>

            <div className="form-actions">
              <button type="button" onClick={() => navigate('/dashboard')} className="btn-cancelar">
                Cancelar
              </button>
              <button type="submit" disabled={submitting} className="btn-submit">
                {submitting ? 'Guardando...' : 'Guardar Empresa'}
              </button>
            </div>
          </form>
        </div>
      </main>

      {alertModal && (
        <div
          className="empresa-alert-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={alertModal.titulo}
          onClick={handleCloseAlert}
        >
          <div
            className={`empresa-alert-card ${
              alertModal.tipo === 'success'
                ? 'empresa-alert-card--success'
                : 'empresa-alert-card--error'
            }`}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              className={`empresa-alert-badge ${
                alertModal.tipo === 'success'
                  ? 'empresa-alert-badge--success'
                  : 'empresa-alert-badge--error'
              }`}
            >
              {alertModal.tipo === 'success' ? '✓' : '!'}
            </div>
            <h3>{alertModal.titulo}</h3>
            <p>{alertModal.mensaje}</p>
            <button
              type="button"
              onClick={handleCloseAlert}
              className="btn-submit empresa-alert-btn"
            >
              Aceptar
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
