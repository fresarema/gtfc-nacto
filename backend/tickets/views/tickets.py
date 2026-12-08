import os
import uuid
from datetime import timedelta, date, datetime
from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from ..models import (
    Usuario, ObservacionTerreno, Fotografia,
    Empresa, Area, Ticket, HistorialTicket, Contrato
)
from .helpers import (
    ROLES_MUNICIPALES,
    ROLES_SUPERVISOR,
    ROLES_EMPRESA_EXTERNA,
    obtener_usuario_autenticado,
    calcular_fecha_vencimiento_habil,
    formatear_datetime_local,
    calcular_dias_habiles_restantes,
    obtener_fecha_expiracion_efectiva,
    enlace_externo_esta_vigente,
    serializar_historial_ticket,
    crear_notificaciones,
    extraer_lat_lng_texto,
    contrato_esta_vigente,
)


@api_view(['POST'])
def convertir_observacion_a_ticket(request):
    creador, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if creador.rol.lower() not in ROLES_MUNICIPALES:
        return Response(
            {"error": f"Tu rol actual ({creador.rol}) no tiene permisos para convertir observaciones a tickets."},
            status=status.HTTP_403_FORBIDDEN
        )

    id_observacion = request.data.get('id_observacion')
    id_contrato = request.data.get('id_contrato')
    id_empresa = request.data.get('id_empresa')
    id_area = request.data.get('id_area')
    prioridad = request.data.get('prioridad', 'Alta')
    descripcion_ticket = request.data.get('descripcion_ticket')
    dias_plazo_raw = request.data.get('dias_plazo')

    try:
        observacion = ObservacionTerreno.objects.select_related('id_empresa').get(id_observacion=id_observacion)

        if observacion.estado == 'Convertido':
            return Response({"error": "Esta observación ya fue convertida a ticket."}, status=status.HTTP_400_BAD_REQUEST)

        contrato = None
        if id_contrato:
            contrato = Contrato.objects.select_related('id_empresa').filter(id_contrato=id_contrato).first()
            if not contrato:
                return Response({"error": "El contrato seleccionado no existe."}, status=status.HTTP_404_NOT_FOUND)
            if not contrato_esta_vigente(contrato):
                return Response(
                    {"error": "No se puede asociar un ticket a un contrato que no está vigente."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            empresa = contrato.id_empresa
        elif id_empresa:
            empresa = Empresa.objects.filter(id_empresa=id_empresa).first()
        elif observacion.id_empresa:
            empresa = observacion.id_empresa
        else:
            empresa = Empresa.objects.first()

        area = Area.objects.filter(id_area=id_area).first() if id_area else Area.objects.first()

        if not empresa or not area:
            return Response(
                {"error": "Debe existir al menos una empresa y área registradas en la BD."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if dias_plazo_raw is not None and str(dias_plazo_raw).strip() != '':
            try:
                dias_plazo = int(dias_plazo_raw)
            except (ValueError, TypeError):
                dias_plazo = contrato.dias_respuesta_ticket if contrato else 5
        else:
            dias_plazo = contrato.dias_respuesta_ticket if contrato else 5

        supervisor = (
            Usuario.objects.filter(id_empresa=empresa, rol__iexact='Supervisor de Empresa Externa').first()
            or Usuario.objects.filter(id_empresa=empresa).first()
        )

        codigo_tk = f"TK-2026-{uuid.uuid4().hex[:4].upper()}"
        fecha_venc = calcular_fecha_vencimiento_habil(date.today(), dias_plazo)

        ticket = Ticket.objects.create(
            id_observacion=observacion,
            id_empresa=empresa,
            id_contrato=contrato,
            id_area=area,
            supervisor_ticket=supervisor,
            creador_ticket=creador,
            prioridad=prioridad,
            descripcion=descripcion_ticket if descripcion_ticket else observacion.descripcion,
            dias_plazo=dias_plazo,
            fecha_vencimiento=fecha_venc,
            estado='Abierto',
            cod_consulta_externa=codigo_tk,
            fecha_expiracion_consulta=timezone.now() + timedelta(days=3)
        )

        detalle_contrato = f" bajo el contrato '{contrato.nombre_contrato}'" if contrato else ""
        HistorialTicket.objects.create(
            id_ticket=ticket,
            id_usuario=creador,
            tipo_accion="Creación de Ticket",
            comentarios=f"Ticket generado formalmente a partir de la observación ID {observacion.id_observacion}{detalle_contrato}."
        )

        observacion.estado = 'Convertido'
        observacion.save()

        actor_nombre = f"{creador.nombre} {creador.apellido}".strip()
        crear_notificaciones(
            tipo="ticket_creado",
            mensaje=f"{actor_nombre} generó el ticket #{ticket.cod_consulta_externa} asignado a {empresa.razon_social}{detalle_contrato}.",
            actor=creador,
            ticket=ticket,
            observacion=observacion,
            notificar_municipales=True,
            empresa_supervisores=empresa,
        )

        return Response({
            "mensaje": "Ticket generado exitosamente",
            "cod_consulta_externa": ticket.cod_consulta_externa,
            "id_ticket": ticket.id_ticket,
            "id_contrato": contrato.id_contrato if contrato else None,
            "nombre_contrato": contrato.nombre_contrato if contrato else None,
            "dias_plazo": dias_plazo,
            "fecha_vencimiento": ticket.fecha_vencimiento.strftime('%Y-%m-%d'),
            "empresa_nombre": empresa.razon_social
        }, status=status.HTTP_201_CREATED)

    except ObservacionTerreno.DoesNotExist:
        return Response({"error": "La observación indicada no existe."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def bandeja_supervisor(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    rol_lower = usuario.rol.lower()
    if rol_lower not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response({"error": "Acceso denegado. Rol incorrecto."}, status=status.HTTP_403_FORBIDDEN)

    try:
        if rol_lower in ROLES_MUNICIPALES:
            tickets = (
                Ticket.objects
                .select_related('id_empresa', 'id_area', 'id_observacion', 'id_contrato')
                .all()
                .order_by('-fecha_creacion', '-id_ticket')
            )
        else:
            if not usuario.id_empresa:
                return Response([], status=status.HTTP_200_OK)
            tickets = (
                Ticket.objects
                .select_related('id_empresa', 'id_area', 'id_observacion', 'id_contrato')
                .filter(id_empresa=usuario.id_empresa)
                .order_by('-fecha_creacion', '-id_ticket')
            )

        data = []
        for tk in tickets:
            nombre_empresa = tk.id_empresa.razon_social if tk.id_empresa else None
            ubicacion_obs = tk.id_observacion.ubicacion_observacion if tk.id_observacion else None
            lat_obs, lng_obs = extraer_lat_lng_texto(ubicacion_obs)

            data.append({
                "id": tk.id_ticket,
                "id_ticket": tk.id_ticket,
                "cod_consulta_externa": tk.cod_consulta_externa,
                "prioridad": tk.prioridad,
                "descripcion": tk.descripcion,
                "descripcion_ticket": tk.descripcion,
                "fecha_creacion": tk.fecha_creacion.strftime('%Y-%m-%d') if tk.fecha_creacion else None,
                "fecha_vencimiento": tk.fecha_vencimiento.strftime('%Y-%m-%d') if tk.fecha_vencimiento else None,
                "estado": tk.estado,
                "area_asignada": tk.id_area.nombre_area if tk.id_area else "General",
                "id_empresa": tk.id_empresa.id_empresa if tk.id_empresa else None,
                "empresa_nombre": nombre_empresa,
                "empresa_asignada": nombre_empresa,
                "razon_social": nombre_empresa,
                "ubicacion_observacion": ubicacion_obs,
                "latitud": lat_obs,
                "longitud": lng_obs,
                "id_contrato": tk.id_contrato.id_contrato if tk.id_contrato else None,
                "nombre_contrato": tk.id_contrato.nombre_contrato if tk.id_contrato else None,
                "id_licitacion": tk.id_contrato.id_licitacion if tk.id_contrato else None,
            })

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def responder_ticket_supervisor(request, id_ticket):
    supervisor, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if supervisor.rol.lower() not in ROLES_SUPERVISOR:
        return Response({"error": "Acceso denegado."}, status=status.HTTP_403_FORBIDDEN)

    comentario_respuesta = request.data.get('comentario')
    nuevo_estado = request.data.get('estado', 'En Revisión')

    try:
        ticket = Ticket.objects.get(id_ticket=id_ticket)

        if not supervisor.id_empresa or ticket.id_empresa_id != supervisor.id_empresa_id:
            return Response({"error": "No tienes permiso para modificar este ticket."}, status=status.HTTP_403_FORBIDDEN)

        if ticket.estado.lower() == 'cerrado':
            return Response({"error": "No se puede modificar un ticket cerrado."}, status=status.HTTP_400_BAD_REQUEST)

        ticket.estado = nuevo_estado
        ahora = datetime.now()
        ticket.fecha_respuesta_supervisor = ahora.date()
        ticket.hora_respuesta_supervisor = ahora.time()
        ticket.save()

        HistorialTicket.objects.create(
            id_ticket=ticket,
            id_usuario=supervisor,
            tipo_accion="Respuesta de Empresa",
            comentarios=comentario_respuesta or "Respuesta registrada por el supervisor."
        )

        empresa_nombre = ticket.id_empresa.razon_social if ticket.id_empresa else "Empresa externa"
        actor_nombre = f"{supervisor.nombre} {supervisor.apellido}".strip()
        crear_notificaciones(
            tipo="ticket_respondido",
            mensaje=f"{empresa_nombre} ({actor_nombre}) respondió al ticket #{ticket.cod_consulta_externa} (estado: {nuevo_estado}).",
            actor=supervisor,
            ticket=ticket,
            notificar_municipales=True,
            empresa_supervisores=ticket.id_empresa,
        )

        return Response({"mensaje": f"Ticket actualizado a estado {nuevo_estado} exitosamente."}, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket no encontrado."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def subsanar_ticket_supervisor(request, id_ticket):
    supervisor, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if supervisor.rol.lower() not in ROLES_SUPERVISOR:
        return Response({"error": "Acceso denegado."}, status=status.HTTP_403_FORBIDDEN)

    comentario = request.data.get('descripcion_solucion') or request.data.get('comentario')
    foto_archivo = request.FILES.get('foto_evidencia') or request.FILES.get('fotografia')

    try:
        ticket = Ticket.objects.get(id_ticket=id_ticket)

        if not supervisor.id_empresa or ticket.id_empresa_id != supervisor.id_empresa_id:
            return Response({"error": "No tienes permiso para modificar este ticket."}, status=status.HTTP_403_FORBIDDEN)

        if ticket.estado.lower() == 'cerrado':
            return Response({"error": "No se puede subsanar un ticket cerrado."}, status=status.HTTP_400_BAD_REQUEST)

        ahora = datetime.now()
        ticket.estado = 'En Revisión'
        ticket.fecha_respuesta_supervisor = ahora.date()
        ticket.hora_respuesta_supervisor = ahora.time()
        ticket.save()

        if foto_archivo and ticket.id_observacion:
            nombre_archivo = f"subsanacion_tk_{ticket.id_ticket}_{uuid.uuid4().hex[:8]}_{foto_archivo.name}"
            ruta_carpeta = os.path.join(settings.MEDIA_ROOT, 'fotos')
            os.makedirs(ruta_carpeta, exist_ok=True)

            ruta_fisica = os.path.join(ruta_carpeta, nombre_archivo)
            with open(ruta_fisica, 'wb+') as destination:
                for chunk in foto_archivo.chunks():
                    destination.write(chunk)

            ruta_bd = f"{settings.MEDIA_URL}fotos/{nombre_archivo}"
            Fotografia.objects.create(
                id_observacion=ticket.id_observacion,
                url_fotografia=ruta_bd
            )

        HistorialTicket.objects.create(
            id_ticket=ticket,
            id_usuario=supervisor,
            tipo_accion="Subsanación de Ticket",
            comentarios=comentario or "Envío de subsanación y evidencia realizado por el supervisor."
        )

        empresa_nombre = ticket.id_empresa.razon_social if ticket.id_empresa else "Empresa externa"
        actor_nombre = f"{supervisor.nombre} {supervisor.apellido}".strip()
        crear_notificaciones(
            tipo="ticket_subsanado",
            mensaje=f"{empresa_nombre} ({actor_nombre}) subsanó el ticket #{ticket.cod_consulta_externa} y lo envió a revisión.",
            actor=supervisor,
            ticket=ticket,
            notificar_municipales=True,
            empresa_supervisores=ticket.id_empresa,
        )

        return Response({"mensaje": "Subsanación y evidencia registradas exitosamente."}, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket no encontrado."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def auditar_ticket_municipal(request, id_ticket):
    auditor, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if auditor.rol.lower() not in ROLES_MUNICIPALES:
        return Response({"error": "No tienes permisos para auditar y cerrar tickets."}, status=status.HTTP_403_FORBIDDEN)

    comentario = request.data.get('comentario') or request.data.get('motivo_rechazo')
    decision_final = request.data.get('estado')

    if decision_final not in ['Cerrado', 'Rechazado', 'Aprobado']:
        return Response(
            {"error": "Estado inválido. Solo se permite 'Cerrado' (o Aprobado) o 'Rechazado'."},
            status=status.HTTP_400_BAD_REQUEST
        )

    if not decision_final or not comentario:
        return Response(
            {"error": "Debes enviar la decisión de estado y un comentario u observación."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        ticket = Ticket.objects.get(id_ticket=id_ticket)

        nuevo_estado = 'Cerrado' if decision_final in ['Cerrado', 'Aprobado'] else 'Rechazado'
        ticket.estado = nuevo_estado
        ticket.save()

        HistorialTicket.objects.create(
            id_ticket=ticket,
            id_usuario=auditor,
            tipo_accion="Auditoría Municipal",
            comentarios=f"Decisión: {nuevo_estado}. Motivo/Comentario: {comentario}"
        )

        actor_nombre = f"{auditor.nombre} {auditor.apellido}".strip()
        empresa_nombre = ticket.id_empresa.razon_social if ticket.id_empresa else "Empresa externa"
        if nuevo_estado == 'Cerrado':
            msg_audit = f"{actor_nombre} aprobó y cerró el ticket #{ticket.cod_consulta_externa} ({empresa_nombre})."
            tipo_audit = "ticket_cerrado"
        else:
            msg_audit = f"{actor_nombre} rechazó la subsanación del ticket #{ticket.cod_consulta_externa} ({empresa_nombre})."
            tipo_audit = "ticket_rechazado"

        crear_notificaciones(
            tipo=tipo_audit,
            mensaje=msg_audit,
            actor=auditor,
            ticket=ticket,
            notificar_municipales=True,
            empresa_supervisores=ticket.id_empresa,
        )

        return Response({"mensaje": f"Ticket auditado exitosamente a estado {nuevo_estado}."}, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket no encontrado."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def detalle_ticket_view(request, id_ticket):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    rol_lower = usuario.rol.lower()
    if rol_lower not in (ROLES_MUNICIPALES + ROLES_EMPRESA_EXTERNA):
        return Response({"error": "No tienes permisos para consultar este ticket."}, status=status.HTTP_403_FORBIDDEN)

    try:
        tk = Ticket.objects.select_related('id_empresa', 'id_area', 'id_observacion', 'id_contrato').get(id_ticket=id_ticket)

        if rol_lower in ROLES_EMPRESA_EXTERNA:
            if not usuario.id_empresa or tk.id_empresa_id != usuario.id_empresa_id:
                return Response(
                    {"error": "No tienes permiso para acceder a tickets de otra empresa."},
                    status=status.HTTP_403_FORBIDDEN
                )

        fotografias_objs = []
        if tk.id_observacion:
            fotografias_objs = Fotografia.objects.filter(id_observacion=tk.id_observacion)

        rutas_fotos = [f.url_fotografia for f in fotografias_objs]
        foto_original = rutas_fotos[0] if rutas_fotos else None

        motivo_rechazo = None
        if tk.estado.lower() == 'rechazado':
            ultimo_audit = HistorialTicket.objects.filter(
                id_ticket=tk, tipo_accion="Auditoría Municipal"
            ).order_by('fecha_accion').last()
            if ultimo_audit:
                motivo_rechazo = ultimo_audit.comentarios

        ultimo_historial = HistorialTicket.objects.filter(
            id_ticket=tk, tipo_accion="Subsanación de Ticket"
        ).order_by('fecha_accion').last()
        desc_solucion = ultimo_historial.comentarios if ultimo_historial else ""
        fecha_carga = (
            ultimo_historial.fecha_accion.strftime("%Y-%m-%d %H:%M")
            if ultimo_historial and ultimo_historial.fecha_accion
            else None
        )

        foto_evidencia = rutas_fotos[-1] if len(rutas_fotos) > 1 else None

        evidencia_data = None
        if foto_evidencia or desc_solucion or tk.estado.lower() in ['en revisión', 'en proceso']:
            evidencia_data = {
                "url_foto": foto_evidencia or foto_original,
                "descripcion_solucion": desc_solucion,
                "fecha_carga": fecha_carga
            }

        nombre_empresa = tk.id_empresa.razon_social if tk.id_empresa else "No asignada"
        fecha_exp_dt = formatear_datetime_local(obtener_fecha_expiracion_efectiva(tk))
        dias_restantes = (
            calcular_dias_habiles_restantes(tk.fecha_vencimiento)
            if tk.estado.lower() != 'cerrado'
            else None
        )

        data = {
            "id": tk.id_ticket,
            "id_ticket": tk.id_ticket,
            "id_observacion": tk.id_observacion.id_observacion if tk.id_observacion else None,
            "cod_consulta_externa": tk.cod_consulta_externa,
            "fecha_expiracion_consulta": fecha_exp_dt.strftime("%Y-%m-%d %H:%M:%S") if fecha_exp_dt else None,
            "enlace_externo_vigente": enlace_externo_esta_vigente(tk),
            "area_asignada": tk.id_area.nombre_area if tk.id_area else "General",
            "id_empresa": tk.id_empresa.id_empresa if tk.id_empresa else None,
            "empresa_nombre": nombre_empresa,
            "empresa_asignada": nombre_empresa,
            "razon_social": nombre_empresa,
            "prioridad": tk.prioridad,
            "descripcion": tk.descripcion,
            "descripcion_ticket": tk.descripcion,
            "estado": tk.estado,
            "motivo_rechazo": motivo_rechazo,
            "fecha_creacion": tk.fecha_creacion.strftime("%Y-%m-%d") if tk.fecha_creacion else None,
            "fecha_registro": tk.id_observacion.fecha_registro.strftime("%Y-%m-%d") if tk.id_observacion and tk.id_observacion.fecha_registro else None,
            "fecha_vencimiento": tk.fecha_vencimiento.strftime("%Y-%m-%d") if tk.fecha_vencimiento else None,
            "dias_habiles_restantes": dias_restantes,
            "fecha_respuesta_supervisor": tk.fecha_respuesta_supervisor.strftime("%Y-%m-%d") if tk.fecha_respuesta_supervisor else None,
            "hora_respuesta_supervisor": tk.hora_respuesta_supervisor.strftime("%H:%M:%S") if tk.hora_respuesta_supervisor else None,
            "fotografias": [foto_original] if foto_original else [],
            "evidencia": evidencia_data,
            "ubicacion_observacion": tk.id_observacion.ubicacion_observacion if tk.id_observacion else "Sin dirección registrada",
            "historial": serializar_historial_ticket(tk, publico=False, orden='asc'),
            "id_contrato": tk.id_contrato.id_contrato if tk.id_contrato else None,
            "nombre_contrato": tk.id_contrato.nombre_contrato if tk.id_contrato else None,
            "id_licitacion": tk.id_contrato.id_licitacion if tk.id_contrato else None,
        }

        return Response(data, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket no encontrado."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def historial_ticket_view(request, id_ticket):
    """Devuelve la bitácora cronológica inmutable de un ticket específico."""
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    rol_lower = usuario.rol.lower()
    if rol_lower not in (ROLES_MUNICIPALES + ROLES_EMPRESA_EXTERNA):
        return Response({"error": "No tienes permisos para consultar el historial."}, status=status.HTTP_403_FORBIDDEN)

    try:
        tk = Ticket.objects.get(id_ticket=id_ticket)

        if rol_lower in ROLES_EMPRESA_EXTERNA:
            if not usuario.id_empresa or tk.id_empresa_id != usuario.id_empresa_id:
                return Response(
                    {"error": "No tienes permiso para ver el historial de tickets de otra empresa."},
                    status=status.HTTP_403_FORBIDDEN
                )

        orden = request.query_params.get('orden', 'asc').lower()
        if orden not in ['asc', 'desc']:
            orden = 'asc'

        historial = serializar_historial_ticket(tk, publico=False, orden=orden)
        return Response({
            "id_ticket": tk.id_ticket,
            "cod_consulta_externa": tk.cod_consulta_externa,
            "estado_actual": tk.estado,
            "total_eventos": len(historial),
            "historial": historial
        }, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket no encontrado."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def alertas_tickets_por_vencer(request):
    """Retorna tickets vencidos y por vencer (por defecto <= 2 días hábiles) para el banner de alerta."""
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    rol_lower = usuario.rol.lower()
    if rol_lower not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response({"error": "Acceso denegado."}, status=status.HTTP_403_FORBIDDEN)

    try:
        dias_umbral = int(request.query_params.get('dias', 2))
        if dias_umbral < 0:
            dias_umbral = 2
    except (ValueError, TypeError):
        dias_umbral = 2

    try:
        tickets_qs = (
            Ticket.objects
            .select_related('id_empresa', 'id_area')
            .exclude(estado__iexact='Cerrado')
            .filter(fecha_vencimiento__isnull=False)
            .order_by('fecha_vencimiento', 'id_ticket')
        )

        if rol_lower in ROLES_SUPERVISOR:
            if not usuario.id_empresa:
                return Response({
                    "mostrar_banner": False,
                    "dias_umbral": dias_umbral,
                    "total_alertas": 0,
                    "total_vencidos": 0,
                    "total_por_vencer": 0,
                    "vencidos": [],
                    "por_vencer": []
                }, status=status.HTTP_200_OK)
            tickets_qs = tickets_qs.filter(id_empresa=usuario.id_empresa)

        hoy = date.today()
        vencidos = []
        por_vencer = []

        for tk in tickets_qs:
            dias_restantes = calcular_dias_habiles_restantes(tk.fecha_vencimiento, fecha_base=hoy)
            if dias_restantes is None or dias_restantes > dias_umbral:
                continue

            nombre_empresa = tk.id_empresa.razon_social if tk.id_empresa else "No asignada"
            item = {
                "id_ticket": tk.id_ticket,
                "cod_consulta_externa": tk.cod_consulta_externa,
                "empresa_nombre": nombre_empresa,
                "area_asignada": tk.id_area.nombre_area if tk.id_area else "General",
                "prioridad": tk.prioridad,
                "estado": tk.estado,
                "fecha_vencimiento": tk.fecha_vencimiento.strftime('%Y-%m-%d'),
                "dias_habiles_restantes": dias_restantes,
                "nivel_alerta": "vencido" if dias_restantes < 0 else "por_vencer"
            }

            if dias_restantes < 0:
                vencidos.append(item)
            else:
                por_vencer.append(item)

        total_alertas = len(vencidos) + len(por_vencer)
        return Response({
            "mostrar_banner": total_alertas > 0,
            "dias_umbral": dias_umbral,
            "total_alertas": total_alertas,
            "total_vencidos": len(vencidos),
            "total_por_vencer": len(por_vencer),
            "vencidos": vencidos,
            "por_vencer": por_vencer
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
def generar_enlace_externo_ticket(request, id_ticket):
    """Habilita el enlace público de solo lectura de un ticket por un tiempo establecido."""
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in ROLES_MUNICIPALES:
        return Response(
            {"error": "Solo un Administrador o Usuario Municipal puede generar enlaces de consulta externa."},
            status=status.HTTP_403_FORBIDDEN
        )

    horas_raw = request.data.get('horas')
    dias_raw = request.data.get('dias')

    try:
        if horas_raw is not None and str(horas_raw).strip() != '':
            horas = int(horas_raw)
            if horas < 1 or horas > 720:
                return Response(
                    {"error": "La vigencia en horas debe estar entre 1 y 720."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            delta = timedelta(hours=horas)
            etiqueta_vigencia = f"{horas} hora(s)"
        else:
            dias = int(dias_raw) if (dias_raw is not None and str(dias_raw).strip() != '') else 3
            if dias < 1 or dias > 30:
                return Response(
                    {"error": "La vigencia en días debe estar entre 1 y 30."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            delta = timedelta(days=dias)
            etiqueta_vigencia = f"{dias} día(s)"
    except (ValueError, TypeError):
        return Response(
            {"error": "El tiempo de vigencia debe ser un número entero válido."},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        ticket = Ticket.objects.get(id_ticket=id_ticket)

        nueva_expiracion = timezone.now() + delta
        ticket.fecha_expiracion_consulta = nueva_expiracion
        ticket.save(update_fields=['fecha_expiracion_consulta'])

        exp_local = formatear_datetime_local(nueva_expiracion)

        HistorialTicket.objects.create(
            id_ticket=ticket,
            id_usuario=usuario,
            tipo_accion="Enlace Externo Generado",
            comentarios=(
                f"Enlace de consulta externa habilitado por {etiqueta_vigencia} "
                f"(vigente hasta {exp_local.strftime('%Y-%m-%d %H:%M')})."
            )
        )

        actor_nombre = f"{usuario.nombre} {usuario.apellido}".strip()
        crear_notificaciones(
            tipo="enlace_externo",
            mensaje=(
                f"{actor_nombre} habilitó el enlace de consulta externa ({etiqueta_vigencia}) "
                f"del ticket #{ticket.cod_consulta_externa}."
            ),
            actor=usuario,
            ticket=ticket,
            notificar_municipales=True,
            empresa_supervisores=None,
        )

        return Response({
            "mensaje": f"Enlace de consulta externa habilitado por {etiqueta_vigencia}.",
            "id_ticket": ticket.id_ticket,
            "cod_consulta_externa": ticket.cod_consulta_externa,
            "vigencia": etiqueta_vigencia,
            "fecha_expiracion": exp_local.strftime('%Y-%m-%d %H:%M:%S'),
            "vigente": True,
            "endpoint_consulta": f"/api/tickets/consulta/{ticket.cod_consulta_externa}/"
        }, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket no encontrado."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def consulta_externa_ticket(request, codigo):
    """Consulta pública de solo lectura mediante código único, válida solo por 3 días."""
    try:
        ticket = Ticket.objects.select_related('id_empresa', 'id_area', 'id_observacion').get(
            cod_consulta_externa=codigo
        )

        fecha_exp_dt = formatear_datetime_local(obtener_fecha_expiracion_efectiva(ticket))
        if not enlace_externo_esta_vigente(ticket):
            return Response({
                "error": "Este enlace de consulta externa ha caducado (vigencia máxima de 3 días).",
                "expirado": True,
                "codigo": ticket.cod_consulta_externa,
                "fecha_expiracion": fecha_exp_dt.strftime('%Y-%m-%d %H:%M:%S') if fecha_exp_dt else None
            }, status=status.HTTP_410_GONE)

        rutas_fotos = []
        if ticket.id_observacion:
            fotos = Fotografia.objects.filter(id_observacion=ticket.id_observacion)
            rutas_fotos = [f.url_fotografia for f in fotos]

        data = {
            "codigo": ticket.cod_consulta_externa,
            "estado": ticket.estado,
            "prioridad": ticket.prioridad,
            "descripcion": ticket.descripcion,
            "area_asignada": ticket.id_area.nombre_area if ticket.id_area else "General",
            "empresa_asignada": ticket.id_empresa.razon_social if ticket.id_empresa else "No asignada",
            "fecha_creacion": ticket.fecha_creacion.strftime('%Y-%m-%d') if ticket.fecha_creacion else None,
            "fecha_vencimiento": ticket.fecha_vencimiento.strftime('%Y-%m-%d') if ticket.fecha_vencimiento else None,
            "ubicacion_observacion": ticket.id_observacion.ubicacion_observacion if ticket.id_observacion else None,
            "fotografias": rutas_fotos,
            "fecha_expiracion": fecha_exp_dt.strftime('%Y-%m-%d %H:%M:%S') if fecha_exp_dt else None,
            "solo_lectura": True,
            "historial": serializar_historial_ticket(ticket, publico=True, orden='asc')
        }
        return Response(data, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "El código de ticket ingresado no existe."}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)