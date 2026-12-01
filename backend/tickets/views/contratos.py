from datetime import date
from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from ..models import Empresa, Contrato
from .helpers import (
    ROLES_ADMIN,
    ROLES_EMPRESA_EXTERNA,
    obtener_usuario_autenticado,
    parsear_decimal_opcional,
    parsear_fecha_opcional,
    guardar_ordenes_compra,
    serializar_contrato,
)


@api_view(['POST'])
def crear_contrato(request):
    creador, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if creador.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Solo un Administrador puede registrar contratos."},
            status=status.HTTP_403_FORBIDDEN
        )

    id_empresa = request.data.get('id_empresa')
    nombre_contrato = str(request.data.get('nombre_contrato') or '').strip()
    fecha_inicio = parsear_fecha_opcional(request.data.get('fecha_inicio'))
    fecha_termino = parsear_fecha_opcional(request.data.get('fecha_termino'))

    if not all([id_empresa, nombre_contrato, fecha_inicio, fecha_termino]):
        return Response(
            {"error": "Los campos id_empresa, nombre_contrato, fecha_inicio y fecha_termino son obligatorios."},
            status=status.HTTP_400_BAD_REQUEST
        )

    if fecha_termino < fecha_inicio:
        return Response(
            {"error": "La fecha de término no puede ser anterior a la fecha de inicio."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        dias_respuesta = int(request.data.get('dias_respuesta_ticket') or 5)
        if dias_respuesta < 1:
            dias_respuesta = 5
    except (ValueError, TypeError):
        dias_respuesta = 5

    try:
        empresa = Empresa.objects.get(id_empresa=id_empresa)

        contrato = Contrato.objects.create(
            id_empresa=empresa,
            nombre_contrato=nombre_contrato,
            id_licitacion=request.data.get('id_licitacion') or None,
            vigencia_contrato=request.data.get('vigencia_contrato') or None,
            fecha_inicio=fecha_inicio,
            fecha_termino=fecha_termino,
            monto_contrato_actualizado=parsear_decimal_opcional(request.data.get('monto_contrato_actualizado')),
            dias_respuesta_ticket=dias_respuesta,
        )

        guardar_ordenes_compra(contrato, request.data.get('ordenes_compra'), reemplazar=False)

        contrato = Contrato.objects.select_related('id_empresa').prefetch_related('ordenes_compra').get(
            id_contrato=contrato.id_contrato
        )

        return Response({
            "mensaje": "Contrato registrado exitosamente.",
            "contrato": serializar_contrato(contrato)
        }, status=status.HTTP_201_CREATED)

    except Empresa.DoesNotExist:
        return Response({"error": "La empresa especificada no existe."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def listar_contratos(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    try:
        contratos = (
            Contrato.objects
            .select_related('id_empresa')
            .prefetch_related('ordenes_compra')
            .all()
            .order_by('-fecha_inicio', '-id_contrato')
        )

        if usuario.rol.lower() in ROLES_EMPRESA_EXTERNA:
            if not usuario.id_empresa:
                return Response([], status=status.HTTP_200_OK)
            contratos = contratos.filter(id_empresa=usuario.id_empresa)
        else:
            id_empresa_filtro = request.query_params.get('id_empresa')
            if id_empresa_filtro:
                contratos = contratos.filter(id_empresa_id=id_empresa_filtro)

        solo_vigentes = request.query_params.get('vigentes', '').lower() in ['true', '1', 'si']
        if solo_vigentes:
            hoy = date.today()
            contratos = contratos.filter(fecha_inicio__lte=hoy, fecha_termino__gte=hoy)

        data = [serializar_contrato(c) for c in contratos]
        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
def detalle_editar_contrato(request, id_contrato):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    try:
        contrato = (
            Contrato.objects
            .select_related('id_empresa')
            .prefetch_related('ordenes_compra')
            .get(id_contrato=id_contrato)
        )
    except Contrato.DoesNotExist:
        return Response({"error": "Contrato no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        if usuario.rol.lower() in ROLES_EMPRESA_EXTERNA:
            if not usuario.id_empresa or contrato.id_empresa_id != usuario.id_empresa_id:
                return Response(
                    {"error": "No tienes permisos para consultar contratos de otra empresa."},
                    status=status.HTTP_403_FORBIDDEN
                )
        return Response(serializar_contrato(contrato), status=status.HTTP_200_OK)

    if usuario.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Solo un Administrador puede modificar o eliminar contratos."},
            status=status.HTTP_403_FORBIDDEN
        )

    if request.method == 'DELETE':
        try:
            id_eliminado = contrato.id_contrato
            contrato.delete()
            return Response(
                {"mensaje": "Contrato eliminado exitosamente.", "id_contrato": id_eliminado},
                status=status.HTTP_200_OK
            )
        except ProtectedError:
            return Response(
                {"error": "No se puede eliminar el contrato porque tiene tickets asociados."},
                status=status.HTTP_409_CONFLICT
            )
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    try:
        if 'id_empresa' in request.data and request.data.get('id_empresa'):
            contrato.id_empresa = Empresa.objects.get(id_empresa=request.data.get('id_empresa'))

        if 'nombre_contrato' in request.data:
            nombre = str(request.data.get('nombre_contrato') or '').strip()
            if not nombre:
                return Response({"error": "El nombre del contrato no puede quedar vacío."}, status=status.HTTP_400_BAD_REQUEST)
            contrato.nombre_contrato = nombre

        if 'id_licitacion' in request.data:
            contrato.id_licitacion = request.data.get('id_licitacion') or None

        if 'vigencia_contrato' in request.data:
            contrato.vigencia_contrato = request.data.get('vigencia_contrato') or None

        if 'fecha_inicio' in request.data:
            fi = parsear_fecha_opcional(request.data.get('fecha_inicio'))
            if not fi:
                return Response({"error": "Formato inválido en fecha_inicio (YYYY-MM-DD)."}, status=status.HTTP_400_BAD_REQUEST)
            contrato.fecha_inicio = fi

        if 'fecha_termino' in request.data:
            ft = parsear_fecha_opcional(request.data.get('fecha_termino'))
            if not ft:
                return Response({"error": "Formato inválido en fecha_termino (YYYY-MM-DD)."}, status=status.HTTP_400_BAD_REQUEST)
            contrato.fecha_termino = ft

        if contrato.fecha_termino < contrato.fecha_inicio:
            return Response(
                {"error": "La fecha de término no puede ser anterior a la fecha de inicio."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if 'monto_contrato_actualizado' in request.data:
            contrato.monto_contrato_actualizado = parsear_decimal_opcional(
                request.data.get('monto_contrato_actualizado')
            )

        if 'dias_respuesta_ticket' in request.data:
            try:
                dias = int(request.data.get('dias_respuesta_ticket'))
                if dias < 1:
                    raise ValueError()
                contrato.dias_respuesta_ticket = dias
            except (ValueError, TypeError):
                return Response(
                    {"error": "dias_respuesta_ticket debe ser un número entero mayor a 0."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        contrato.save()

        if 'ordenes_compra' in request.data:
            guardar_ordenes_compra(contrato, request.data.get('ordenes_compra'), reemplazar=True)

        contrato = (
            Contrato.objects
            .select_related('id_empresa')
            .prefetch_related('ordenes_compra')
            .get(id_contrato=contrato.id_contrato)
        )

        return Response({
            "mensaje": "Contrato actualizado exitosamente.",
            "contrato": serializar_contrato(contrato)
        }, status=status.HTTP_200_OK)

    except Empresa.DoesNotExist:
        return Response({"error": "La empresa especificada no existe."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)