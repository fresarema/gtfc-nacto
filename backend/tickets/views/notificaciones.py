from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from ..models import Notificacion
from .helpers import (
    ROLES_MUNICIPALES,
    ROLES_SUPERVISOR,
    obtener_usuario_autenticado,
    serializar_notificacion,
)


@api_view(['GET'])
def listar_notificaciones(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response(
            {"error": "Tu rol no tiene acceso al módulo de notificaciones."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        base_qs = (
            Notificacion.objects
            .select_related('id_ticket', 'id_observacion')
            .filter(id_usuario=usuario)
            .order_by('-fecha_creacion', '-id_notificacion')
        )

        no_leidas = base_qs.filter(leida=False).count()

        solo_no_leidas = request.query_params.get('solo_no_leidas', '').lower() in ['true', '1', 'si']
        qs = base_qs.filter(leida=False) if solo_no_leidas else base_qs

        try:
            limite = int(request.query_params.get('limite', 30))
            limite = max(1, min(limite, 100))
        except (ValueError, TypeError):
            limite = 30

        items = [serializar_notificacion(n) for n in qs[:limite]]

        return Response({
            "no_leidas": no_leidas,
            "total": qs.count(),
            "notificaciones": items
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['PATCH', 'POST'])
def marcar_notificacion_leida(request, id_notificacion):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response({"error": "Acceso denegado."}, status=status.HTTP_403_FORBIDDEN)

    try:
        notif = Notificacion.objects.get(id_notificacion=id_notificacion, id_usuario=usuario)
        if not notif.leida:
            notif.leida = True
            notif.save(update_fields=['leida'])

        restantes = Notificacion.objects.filter(id_usuario=usuario, leida=False).count()
        return Response({
            "mensaje": "Notificación marcada como leída.",
            "id_notificacion": notif.id_notificacion,
            "no_leidas": restantes
        }, status=status.HTTP_200_OK)

    except Notificacion.DoesNotExist:
        return Response({"error": "Notificación no encontrada."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST', 'PATCH'])
def marcar_todas_notificaciones_leidas(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response({"error": "Acceso denegado."}, status=status.HTTP_403_FORBIDDEN)

    try:
        marcadas = Notificacion.objects.filter(id_usuario=usuario, leida=False).update(leida=True)
        return Response({
            "mensaje": "Todas las notificaciones fueron marcadas como leídas.",
            "marcadas": marcadas,
            "no_leidas": 0
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)