import React, { useCallback, useEffect, useMemo, useState } from 'react';
import api from '../../services/api';
import Navbar from '../../components/Navbar';
import './EmpresaUsuariosPage.css';
import fondo from '../../assets/whiteBG.png';

interface UsuarioAsociado {
  id_usuario?: number;
  id?: number;
  nombre?: string;
  apellido?: string;
  email?: string;
  rol?: string;
  id_empresa?: number | null;
  empresa_id?: number | null;
  empresa?:
    | {
        id_empresa?: number;
        id?: number;
        razon_social?: string;
      }
    | number
    | null;
  empresa_nombre?: string | null;
  razon_social?: string | null;
}

function getUsuarioId(usr: UsuarioAsociado): number | undefined {
  return usr.id_usuario ?? usr.id;
}

function obtenerIdEmpresa(usr: UsuarioAsociado | null | undefined): number | null {
  if (!usr) return null;
  if (typeof usr.id_empresa === 'number') return usr.id_empresa;
  if (typeof usr.empresa_id === 'number') return usr.empresa_id;
  if (typeof usr.empresa === 'number') return usr.empresa;
  if (usr.empresa && typeof usr.empresa === 'object') {
    if (typeof usr.empresa.id_empresa === 'number') return usr.empresa.id_empresa;
    if (typeof usr.empresa.id === 'number') return usr.empresa.id;
  }
  return null;
}

function obtenerNombreEmpresa(usr: UsuarioAsociado | null | undefined): string {
  if (!usr) return '';
  if (usr.empresa_nombre) return usr.empresa_nombre;
  if (usr.razon_social) return usr.razon_social;
  if (usr.empresa && typeof usr.empresa === 'object' && usr.empresa.razon_social) {
    return usr.empresa.razon_social;
  }
  return '';
}

export default function EmpresaUsuariosPage() {
  const userDataString = localStorage.getItem('user_data');
  const usuarioActual: UsuarioAsociado | null = userDataString
    ? JSON.parse(userDataString)
    : null;

  const [usuarios, setUsuarios] = useState<UsuarioAsociado[]>([]);
  const [busqueda, setBusqueda] = useState<string>('');
  const [filtroRol, setFiltroRol] = useState<string>('');
  const [cargando, setCargando] = useState<boolean>(true);
  const [error, setError] = useState<string>('');

  const getAuthHeaders = () => {
    const token = localStorage.getItem('access_token');
    return token ? { Authorization: `Bearer ${token}` } : undefined;
  };

  const cargarDatos = useCallback(async (signal?: { cancelled: boolean }) => {
    setCargando(true);
    setError('');
    try {
      const resUsuarios = await api.get('/usuarios/', {
        headers: getAuthHeaders(),
      });

      if (signal?.cancelled) return;

      const listaUsuarios: UsuarioAsociado[] = Array.isArray(resUsuarios.data)
        ? resUsuarios.data
        : Array.isArray(resUsuarios.data?.results)
          ? resUsuarios.data.results
          : [];

      setUsuarios(listaUsuarios);
    } catch (err) {
      if (signal?.cancelled) return;
      console.error('Error al cargar equipo de la empresa externa:', err);
      setError('No se pudieron cargar los usuarios asociados a su empresa.');
    } finally {
      if (!signal?.cancelled) setCargando(false);
    }
  }, []);

  useEffect(() => {
    const state = { cancelled: false };
    cargarDatos(state);
    return () => {
      state.cancelled = true;
    };
  }, [cargarDatos]);

  // Resuelve la empresa del supervisor actual (desde localStorage o cruzando con su registro en /usuarios/)
  const empresaSupervisor = useMemo(() => {
    const idDirecto = obtenerIdEmpresa(usuarioActual);
    const nombreDirecto = obtenerNombreEmpresa(usuarioActual);

    if (idDirecto !== null || nombreDirecto) {
      return { id: idDirecto, nombre: nombreDirecto };
    }

    const idActual = usuarioActual ? getUsuarioId(usuarioActual) : undefined;
    const emailActual = (usuarioActual?.email || '').toLowerCase();

    const coincidencia = usuarios.find((u) => {
      if (idActual && getUsuarioId(u) === idActual) return true;
      if (emailActual && (u.email || '').toLowerCase() === emailActual) return true;
      return false;
    });

    return {
      id: obtenerIdEmpresa(coincidencia),
      nombre: obtenerNombreEmpresa(coincidencia),
    };
  }, [usuarioActual, usuarios]);

  // Solo usuarios que pertenecen a la misma empresa externa que el supervisor
  const usuariosDeMiEmpresa = useMemo(() => {
    return usuarios.filter((u) => {
      const empIdUsuario = obtenerIdEmpresa(u);
      const empNombreUsuario = obtenerNombreEmpresa(u).trim().toLowerCase();

      if (empresaSupervisor.id !== null && empIdUsuario !== null) {
        return empIdUsuario === empresaSupervisor.id;
      }

      if (empresaSupervisor.nombre && empNombreUsuario) {
        return empNombreUsuario === empresaSupervisor.nombre.trim().toLowerCase();
      }

      return false;
    });
  }, [usuarios, empresaSupervisor]);

  const nombreEmpresaVisible = useMemo(() => {
    if (empresaSupervisor.nombre) return empresaSupervisor.nombre;
    const primeroConNombre = usuariosDeMiEmpresa.find((u) => obtenerNombreEmpresa(u));
    return primeroConNombre ? obtenerNombreEmpresa(primeroConNombre) : 'Empresa Externa';
  }, [empresaSupervisor.nombre, usuariosDeMiEmpresa]);

  const rolesDisponibles = useMemo(() => {
    const setRoles = new Set<string>();
    usuariosDeMiEmpresa.forEach((u) => {
      if (u.rol) setRoles.add(u.rol);
    });
    return Array.from(setRoles);
  }, [usuariosDeMiEmpresa]);

  const usuariosFiltrados = useMemo(() => {
    const termino = busqueda.trim().toLowerCase();

    return usuariosDeMiEmpresa.filter((usr) => {
      if (filtroRol && (usr.rol || '').toLowerCase() !== filtroRol.toLowerCase()) {
        return false;
      }

      if (!termino) return true;

      const nombreCompleto = `${usr.nombre || ''} ${usr.apellido || ''}`.toLowerCase();
      const correo = (usr.email || '').toLowerCase();
      const rolTxt = (usr.rol || '').toLowerCase();

      return (
        nombreCompleto.includes(termino) ||
        correo.includes(termino) ||
        rolTxt.includes(termino)
      );
    });
  }, [usuariosDeMiEmpresa, busqueda, filtroRol]);

  const idUsuarioLogueado = usuarioActual ? getUsuarioId(usuarioActual) : undefined;
  const emailUsuarioLogueado = (usuarioActual?.email || '').toLowerCase();

  return (
    <div
      className="dashboard-app-layout empresa-usuarios-bg"
      style={{ backgroundImage: `url(${fondo})` }}
    >
      <Navbar />

      <main className="dashboard-main-content">
        <div className="empresa-usuarios-card">
          <header className="empresa-usuarios-header">
            <div>
              <h2>Equipo de {nombreEmpresaVisible}</h2>
              <p>Usuarios asociados a su empresa externa.</p>
            </div>
            <span className="empresa-usuarios-count-badge">
              {usuariosDeMiEmpresa.length}{' '}
              {usuariosDeMiEmpresa.length === 1 ? 'integrante' : 'integrantes'}
            </span>
          </header>

          <div className="empresa-usuarios-filter-bar">
            <div className="empresa-usuarios-filter-field empresa-usuarios-filter-field--grow">
              <label htmlFor="filtro-equipo-empresa">Buscar integrante</label>
              <input
                id="filtro-equipo-empresa"
                type="text"
                placeholder="Filtrar por nombre, apellido o correo..."
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
              />
            </div>

            <div className="empresa-usuarios-filter-field">
              <label htmlFor="filtro-rol-equipo">Rol</label>
              <select
                id="filtro-rol-equipo"
                value={filtroRol}
                onChange={(e) => setFiltroRol(e.target.value)}
              >
                <option value="">Todos los roles</option>
                {rolesDisponibles.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>

            {(busqueda || filtroRol) && (
              <button
                type="button"
                onClick={() => {
                  setBusqueda('');
                  setFiltroRol('');
                }}
                className="empresa-usuarios-btn-clear"
              >
                Limpiar filtros
              </button>
            )}
          </div>

          {error && <div className="empresa-usuarios-error-banner">{error}</div>}

          {cargando ? (
            <div className="empresa-usuarios-empty-state">Cargando usuarios de la empresa...</div>
          ) : usuariosFiltrados.length === 0 ? (
            <div className="empresa-usuarios-empty-state">
              {busqueda || filtroRol
                ? 'No se encontraron integrantes que coincidan con los filtros.'
                : 'No hay usuarios asociados a su empresa externa.'}
            </div>
          ) : (
            <div className="empresa-usuarios-table-wrapper">
              <table className="empresa-usuarios-data-table">
                <thead>
                  <tr>
                    <th>Nombre</th>
                    <th>Correo Electrónico</th>
                    <th>Rol</th>
                  </tr>
                </thead>
                <tbody>
                  {usuariosFiltrados.map((usr, index) => {
                    const id = getUsuarioId(usr);
                    const nombreCompleto =
                      [usr.nombre, usr.apellido].filter(Boolean).join(' ') || 'Sin nombre';
                    const esCuentaPropia =
                      (idUsuarioLogueado !== undefined && id === idUsuarioLogueado) ||
                      (Boolean(emailUsuarioLogueado) &&
                        (usr.email || '').toLowerCase() === emailUsuarioLogueado);

                    return (
                      <tr key={id ?? index}>
                        <td className="empresa-usuarios-cell-strong">
                          <span>{nombreCompleto}</span>
                          {esCuentaPropia && (
                            <span className="empresa-usuarios-self-tag">Tú</span>
                          )}
                        </td>
                        <td>{usr.email || '—'}</td>
                        <td>
                          <span className="empresa-usuarios-role-pill">
                            {usr.rol || 'Sin rol'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}