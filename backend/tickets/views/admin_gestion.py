from django.contrib.auth.hashers import make_password
from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from ..models import Usuario, Empresa
from .helpers import (
    ROLES_ADMIN,
    ROLES_EMPRESA_EXTERNA,
    ROLES_VALIDOS_SISTEMA,
    obtener_usuario_autenticado,
    serializar_empresa,
    serializar_usuario,
)


# --- USUARIOS ---

@api_view(['POST'])
def registrar_usuario(request):
    creador, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if creador.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Acceso denegado. Solo un Administrador puede registrar usuarios."},
            status=status.HTTP_403_FORBIDDEN
        )

    nombre = request.data.get('nombre')
    apellido = request.data.get('apellido')
    email = request.data.get('email')
    password = request.data.get('password')
    rol = request.data.get('rol')
    id_empresa = request.data.get('id_empresa')

    if not all([nombre, apellido, email, password, rol]):
        return Response(
            {"error": "Faltan datos obligatorios (nombre, apellido, email, password, rol)."},
            status=status.HTTP_400_BAD_REQUEST
        )

    if rol not in ROLES_VALIDOS_SISTEMA:
        return Response(
            {"error": f"Rol inválido. Debe ser uno de: {ROLES_VALIDOS_SISTEMA}"},
            status=status.HTTP_400_BAD_REQUEST
        )

    if Usuario.objects.filter(email=email).exists():
        return Response({"error": "Ya existe un usuario con este correo electrónico."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        empresa_vinculada = None
        if rol in ['Supervisor de Empresa Externa', 'Operario de Empresa Externa']:
            if not id_empresa:
                return Response(
                    {"error": f"Debes especificar el id_empresa para el rol {rol}."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            empresa_vinculada = Empresa.objects.get(id_empresa=id_empresa)

        nuevo_usuario = Usuario.objects.create(
            nombre=nombre,
            apellido=apellido,
            email=email,
            password=make_password(password),
            rol=rol,
            id_empresa=empresa_vinculada
        )

        return Response({
            "mensaje": "Usuario creado exitosamente.",
            "id_usuario": nuevo_usuario.id_usuario,
            "email": nuevo_usuario.email,
            "rol": nuevo_usuario.rol,
            "id_empresa": empresa_vinculada.id_empresa if empresa_vinculada else None
        }, status=status.HTTP_201_CREATED)

    except Empresa.DoesNotExist:
        return Response({"error": "La empresa especificada no existe en la base de datos."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def listar_usuarios(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Acceso denegado. Solo un Administrador puede listar usuarios."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        usuarios = Usuario.objects.select_related('id_empresa').all().order_by('id_usuario')

        rol_filtro = request.query_params.get('rol')
        empresa_filtro = request.query_params.get('id_empresa')
        if rol_filtro:
            usuarios = usuarios.filter(rol__iexact=rol_filtro)
        if empresa_filtro:
            usuarios = usuarios.filter(id_empresa_id=empresa_filtro)

        data = [serializar_usuario(u) for u in usuarios]
        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
def detalle_editar_usuario(request, id_usuario):
    admin, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if admin.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Acceso denegado. Solo un Administrador puede ver, editar o eliminar usuarios."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        usuario_obj = Usuario.objects.select_related('id_empresa').get(id_usuario=id_usuario)
    except Usuario.DoesNotExist:
        return Response({"error": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(serializar_usuario(usuario_obj), status=status.HTTP_200_OK)

    if request.method == 'DELETE':
        if admin.id_usuario == usuario_obj.id_usuario:
            return Response(
                {"error": "No puedes eliminar tu propio usuario mientras tienes sesión activa."},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            id_eliminado = usuario_obj.id_usuario
            usuario_obj.delete()
            return Response(
                {"mensaje": "Usuario eliminado exitosamente.", "id_usuario": id_eliminado},
                status=status.HTTP_200_OK
            )
        except ProtectedError:
            return Response(
                {"error": "No se puede eliminar el usuario porque tiene registros asociados en el sistema."},
                status=status.HTTP_409_CONFLICT
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # PUT o PATCH
    nombre = request.data.get('nombre', usuario_obj.nombre)
    apellido = request.data.get('apellido', usuario_obj.apellido)
    email = request.data.get('email', usuario_obj.email)
    rol = request.data.get('rol', usuario_obj.rol)
    password = request.data.get('password')

    if not all([
        str(nombre or '').strip(),
        str(apellido or '').strip(),
        str(email or '').strip(),
        str(rol or '').strip(),
    ]):
        return Response(
            {"error": "Nombre, apellido, email y rol no pueden quedar vacíos."},
            status=status.HTTP_400_BAD_REQUEST
        )

    if rol not in ROLES_VALIDOS_SISTEMA:
        return Response(
            {"error": f"Rol inválido. Debe ser uno de: {ROLES_VALIDOS_SISTEMA}"},
            status=status.HTTP_400_BAD_REQUEST
        )

    if Usuario.objects.filter(email=email).exclude(id_usuario=usuario_obj.id_usuario).exists():
        return Response(
            {"error": "Ya existe otro usuario registrado con este correo electrónico."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        if rol in ['Supervisor de Empresa Externa', 'Operario de Empresa Externa']:
            if 'id_empresa' in request.data:
                id_empresa = request.data.get('id_empresa')
                if not id_empresa:
                    return Response(
                        {"error": f"Debes especificar el id_empresa para el rol {rol}."},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                empresa_vinculada = Empresa.objects.get(id_empresa=id_empresa)
            else:
                if not usuario_obj.id_empresa:
                    return Response(
                        {"error": f"Debes especificar el id_empresa para asignar el rol {rol}."},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                empresa_vinculada = usuario_obj.id_empresa
        else:
            empresa_vinculada = None

        usuario_obj.nombre = nombre.strip()
        usuario_obj.apellido = apellido.strip()
        usuario_obj.email = email.strip()
        usuario_obj.rol = rol
        usuario_obj.id_empresa = empresa_vinculada

        if password is not None and str(password).strip() != '':
            usuario_obj.password = make_password(password)

        usuario_obj.save()

        return Response({
            "mensaje": "Usuario actualizado exitosamente.",
            "usuario": serializar_usuario(usuario_obj)
        }, status=status.HTTP_200_OK)

    except Empresa.DoesNotExist:
        return Response({"error": "La empresa especificada no existe."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# --- EMPRESAS ---

@api_view(['POST'])
def crear_empresa(request):
    creador, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if creador.rol.lower() not in ROLES_ADMIN:
        return Response({"error": "Solo un Administrador puede crear empresas."}, status=status.HTTP_403_FORBIDDEN)

    if not request.data.get('razon_social') or not request.data.get('rut_empresa'):
        return Response(
            {"error": "La razón social y el RUT de la empresa son obligatorios."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        nueva_empresa = Empresa.objects.create(
            razon_social=request.data.get('razon_social'),
            rut_empresa=request.data.get('rut_empresa'),
            direccion_comercial=request.data.get('direccion_comercial'),
            direccion_base_nacimiento=request.data.get('direccion_base_nacimiento'),
            nombre_admin_contrato=request.data.get('nombre_admin_contrato'),
            email_admin_contrato=request.data.get('email_admin_contrato'),
            telefono_admin_contrato=request.data.get('telefono_admin_contrato'),
            nombre_supervisor=request.data.get('nombre_supervisor'),
            email_supervisor=request.data.get('email_supervisor'),
            telefono_supervisor=request.data.get('telefono_supervisor')
        )
        return Response({"mensaje": "Empresa creada", "id_empresa": nueva_empresa.id_empresa}, status=status.HTTP_201_CREATED)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def listar_empresas(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    try:
        if usuario.rol.lower() in ROLES_EMPRESA_EXTERNA:
            if not usuario.id_empresa:
                return Response([], status=status.HTTP_200_OK)
            empresas = Empresa.objects.filter(id_empresa=usuario.id_empresa_id)
        else:
            empresas = Empresa.objects.all().order_by('razon_social')

        data = [serializar_empresa(emp) for emp in empresas]
        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
def detalle_editar_empresa(request, id_empresa):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    try:
        empresa = Empresa.objects.get(id_empresa=id_empresa)
    except Empresa.DoesNotExist:
        return Response({"error": "Empresa no encontrada."}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        if usuario.rol.lower() in ROLES_EMPRESA_EXTERNA:
            if not usuario.id_empresa or usuario.id_empresa_id != empresa.id_empresa:
                return Response(
                    {"error": "No tienes permisos para consultar datos de otra empresa."},
                    status=status.HTTP_403_FORBIDDEN
                )
        return Response(serializar_empresa(empresa), status=status.HTTP_200_OK)

    if usuario.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Solo un Administrador puede modificar o eliminar empresas."},
            status=status.HTTP_403_FORBIDDEN
        )

    if request.method == 'DELETE':
        try:
            id_eliminado = empresa.id_empresa
            empresa.delete()
            return Response(
                {"mensaje": "Empresa eliminada exitosamente.", "id_empresa": id_eliminado},
                status=status.HTTP_200_OK
            )
        except ProtectedError:
            return Response(
                {"error": "No se puede eliminar la empresa porque tiene registros asociados (tickets, usuarios u observaciones)."},
                status=status.HTTP_409_CONFLICT
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    campos_obligatorios = ['razon_social', 'rut_empresa']
    for campo in campos_obligatorios:
        if campo in request.data and not str(request.data.get(campo) or '').strip():
            return Response(
                {"error": f"El campo '{campo}' no puede quedar vacío."},
                status=status.HTTP_400_BAD_REQUEST
            )

    campos_editables = [
        'razon_social',
        'rut_empresa',
        'direccion_comercial',
        'direccion_base_nacimiento',
        'nombre_admin_contrato',
        'email_admin_contrato',
        'telefono_admin_contrato',
        'nombre_supervisor',
        'email_supervisor',
        'telefono_supervisor',
    ]

    try:
        for campo in campos_editables:
            if campo in request.data:
                valor = request.data.get(campo)
                if campo not in campos_obligatorios and valor == '':
                    valor = None
                setattr(empresa, campo, valor)

        empresa.save()
        return Response({
            "mensaje": "Empresa actualizada exitosamente.",
            "empresa": serializar_empresa(empresa)
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)