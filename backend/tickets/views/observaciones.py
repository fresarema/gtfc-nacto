import base64
import os
import uuid
from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from ..models import ObservacionTerreno, Fotografia, Empresa
from .helpers import (
    ROLES_MUNICIPALES,
    ROLES_FISCALIZADOR,
    obtener_usuario_autenticado,
    crear_notificaciones,
)


@api_view(['GET', 'POST'])
def observaciones_view(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if request.method == 'GET':
        if usuario.rol.lower() not in ROLES_MUNICIPALES:
            return Response(
                {"error": "No tienes permisos para acceder a las observaciones de terreno."},
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            observaciones_pendientes = (
                ObservacionTerreno.objects
                .select_related('id_empresa', 'id_fiscalizador')
                .filter(estado__iexact='Pendiente')
                .order_by('-fecha_registro', '-hora_registro')
            )

            data = []
            for obs in observaciones_pendientes:
                fotos = Fotografia.objects.filter(id_observacion=obs.id_observacion)
                rutas_fotos = [foto.url_fotografia for foto in fotos]
                nombre_emp = obs.id_empresa.razon_social if obs.id_empresa else None

                data.append({
                    "id": obs.id_observacion,
                    "id_observacion": obs.id_observacion,
                    "id_empresa": obs.id_empresa.id_empresa if obs.id_empresa else None,
                    "empresa_nombre": nombre_emp,
                    "razon_social": nombre_emp,
                    "fiscalizador": f"{obs.id_fiscalizador.nombre} {obs.id_fiscalizador.apellido}" if obs.id_fiscalizador else None,
                    "fecha_registro": obs.fecha_registro.strftime('%Y-%m-%d') if obs.fecha_registro else None,
                    "hora_registro": obs.hora_registro.strftime('%H:%M:%S') if obs.hora_registro else None,
                    "descripcion": obs.descripcion,
                    "ubicacion_observacion": obs.ubicacion_observacion,
                    "estado": obs.estado,
                    "fotografias": rutas_fotos
                })

            return Response(data, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    elif request.method == 'POST':
        if usuario.rol.lower() not in (ROLES_MUNICIPALES + ROLES_FISCALIZADOR):
            return Response(
                {"error": "Tu rol no tiene permisos para registrar observaciones en terreno."},
                status=status.HTTP_403_FORBIDDEN
            )

        descripcion = request.data.get('descripcion')
        ubicacion = request.data.get('ubicacion_observacion')
        foto_b64 = request.data.get('fotografia_b64')
        id_empresa = request.data.get('id_empresa')

        if not descripcion:
            return Response({"error": "La descripción es obligatoria."}, status=status.HTTP_400_BAD_REQUEST)

        empresa = None
        if id_empresa:
            empresa = Empresa.objects.filter(id_empresa=id_empresa).first()
            if not empresa:
                return Response({"error": "La empresa seleccionada no existe."}, status=status.HTTP_404_NOT_FOUND)

        try:
            observacion = ObservacionTerreno.objects.create(
                id_fiscalizador=usuario,
                id_empresa=empresa,
                descripcion=descripcion,
                ubicacion_observacion=ubicacion,
                estado='Pendiente'
            )

            if foto_b64:
                if ';base64,' in foto_b64:
                    formato, imgstr = foto_b64.split(';base64,')
                    ext = formato.split('/')[-1]
                else:
                    imgstr = foto_b64
                    ext = 'jpg'

                data_bytes = base64.b64decode(imgstr)
                nombre_archivo = f"obs_{observacion.id_observacion}_{uuid.uuid4().hex[:8]}.{ext}"

                ruta_carpeta = os.path.join(settings.MEDIA_ROOT, 'fotos')
                os.makedirs(ruta_carpeta, exist_ok=True)

                ruta_fisica = os.path.join(ruta_carpeta, nombre_archivo)
                with open(ruta_fisica, 'wb') as f:
                    f.write(data_bytes)

                ruta_bd = f"{settings.MEDIA_URL}fotos/{nombre_archivo}"
                Fotografia.objects.create(
                    id_observacion=observacion,
                    url_fotografia=ruta_bd
                )

            actor_nombre = f"{usuario.nombre} {usuario.apellido}".strip()
            detalle_empresa = f" para {empresa.razon_social}" if empresa else ""
            crear_notificaciones(
                tipo="nueva_observacion",
                mensaje=f"{actor_nombre} registró una nueva observación en terreno (#{observacion.id_observacion}){detalle_empresa}.",
                actor=usuario,
                observacion=observacion,
                notificar_municipales=True,
                empresa_supervisores=None,
            )

            return Response({
                "mensaje": "Observación registrada exitosamente",
                "id_observacion": observacion.id_observacion,
                "id_empresa": empresa.id_empresa if empresa else None,
                "estado": observacion.estado
            }, status=status.HTTP_201_CREATED)

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def mis_observaciones_fiscalizador_view(request):
    usuario_actual, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario_actual.rol.lower() not in (ROLES_FISCALIZADOR + ROLES_MUNICIPALES):
        return Response({"error": "Acceso denegado."}, status=status.HTTP_403_FORBIDDEN)

    try:
        mis_observaciones = (
            ObservacionTerreno.objects
            .select_related('id_empresa')
            .filter(id_fiscalizador=usuario_actual)
            .order_by('-fecha_registro', '-hora_registro')
        )

        data = []
        for obs in mis_observaciones:
            fotos = Fotografia.objects.filter(id_observacion=obs.id_observacion)
            rutas_fotos = [foto.url_fotografia for foto in fotos]
            nombre_emp = obs.id_empresa.razon_social if obs.id_empresa else None

            data.append({
                "id": obs.id_observacion,
                "id_observacion": obs.id_observacion,
                "id_empresa": obs.id_empresa.id_empresa if obs.id_empresa else None,
                "empresa_nombre": nombre_emp,
                "razon_social": nombre_emp,
                "fecha_registro": obs.fecha_registro.strftime('%Y-%m-%d') if obs.fecha_registro else None,
                "hora_registro": obs.hora_registro.strftime('%H:%M:%S') if obs.hora_registro else None,
                "descripcion": obs.descripcion,
                "ubicacion_observacion": obs.ubicacion_observacion,
                "estado": obs.estado,
                "fotografias": rutas_fotos
            })

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['POST'])
def rechazar_observacion_view(request, id_observacion):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in ROLES_MUNICIPALES:
        return Response(
            {"error": "No tienes permisos para rechazar observaciones de terreno."},
            status=status.HTTP_403_FORBIDDEN
        )

    motivo = str(request.data.get('motivo_rechazo') or request.data.get('motivo') or '').strip()
    if not motivo:
        return Response(
            {"error": "Debes indicar el motivo del rechazo."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        observacion = ObservacionTerreno.objects.select_related('id_empresa').get(
            id_observacion=id_observacion
        )

        if observacion.estado and observacion.estado.lower() == 'convertido':
            return Response(
                {"error": "No se puede rechazar una observación que ya fue convertida a ticket."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if observacion.estado and observacion.estado.lower() == 'rechazado':
            return Response(
                {"error": "Esta observación ya se encuentra rechazada."},
                status=status.HTTP_400_BAD_REQUEST
            )

        observacion.estado = 'Rechazado'
        observacion.save(update_fields=['estado'])

        actor_nombre = f"{usuario.nombre} {usuario.apellido}".strip()
        crear_notificaciones(
            tipo="observacion_rechazada",
            mensaje=(
                f"{actor_nombre} rechazó la observación en terreno "
                f"#{observacion.id_observacion}. Motivo: {motivo}"
            ),
            actor=usuario,
            observacion=observacion,
            notificar_municipales=True,
            empresa_supervisores=None,
        )

        return Response(
            {
                "mensaje": "Observación rechazada exitosamente.",
                "id_observacion": observacion.id_observacion,
                "estado": observacion.estado,
                "motivo_rechazo": motivo,
            },
            status=status.HTTP_200_OK
        )

    except ObservacionTerreno.DoesNotExist:
        return Response(
            {"error": "La observación indicada no existe."},
            status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)