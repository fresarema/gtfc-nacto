import base64
import uuid
import os
from datetime import timedelta, date, datetime
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.core import signing
from django.contrib.auth.hashers import check_password, make_password
from django.db.models import Q
from .models import Usuario, ObservacionTerreno, Fotografia, Empresa, Area, Ticket, HistorialTicket, Notificacion, Contrato, OrdenCompra

from django.db.models.deletion import ProtectedError
import re

# --- CONSTANTES DE ROLES Y HELPERS ---

ROLES_ADMIN = ['administrador', 'admin']
ROLES_MUNICIPALES = ['administrador', 'admin', 'usuario municipal', 'municipal']
ROLES_FISCALIZADOR = ['fiscalizador']
ROLES_SUPERVISOR = ['supervisor de empresa externa', 'supervisor']
ROLES_EMPRESA_EXTERNA = [
    'supervisor de empresa externa',
    'supervisor',
    'operario de empresa externa',
    'operario',
]
ROLES_VALIDOS_SISTEMA = [
    'Administrador',
    'Usuario Municipal',
    'Supervisor de Empresa Externa',
    'Fiscalizador',
    'Operario de Empresa Externa',
]


def obtener_usuario_autenticado(request):
    """Valida el token Bearer y retorna (usuario, None) o (None, Response de error)."""
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        return None, Response(
            {"error": "Token de autorización faltante o formato incorrecto."},
            status=status.HTTP_401_UNAUTHORIZED
        )

    token = auth_header.split(' ')[1]
    try:
        payload = signing.loads(token)
        usuario = Usuario.objects.select_related('id_empresa').get(
            id_usuario=payload.get('id_usuario')
        )
        return usuario, None
    except signing.BadSignature:
        return None, Response(
            {"error": "Token inválido o modificado."},
            status=status.HTTP_401_UNAUTHORIZED
        )
    except Usuario.DoesNotExist:
        return None, Response(
            {"error": "Usuario no encontrado."},
            status=status.HTTP_401_UNAUTHORIZED
        )


def calcular_fecha_vencimiento_habil(fecha_inicio, dias_habiles):
    """Suma días hábiles (lunes a viernes) a una fecha inicial."""
    fecha_actual = fecha_inicio
    dias_agregados = 0
    while dias_agregados < dias_habiles:
        fecha_actual += timedelta(days=1)
        if fecha_actual.weekday() < 5:  # 0=Lun ... 4=Vie
            dias_agregados += 1
    return fecha_actual

def formatear_datetime_local(dt):
    """Convierte a hora local de forma segura (funcione con USE_TZ=True o False)."""
    if not dt:
        return None
    return timezone.localtime(dt) if timezone.is_aware(dt) else dt


def calcular_dias_habiles_restantes(fecha_vencimiento, fecha_base=None):
    """
    Retorna días hábiles restantes hasta el vencimiento:
    > 0: días hábiles que faltan
      0: vence hoy
    < 0: días hábiles de atraso (vencido)
    """
    if not fecha_vencimiento:
        return None

    hoy = fecha_base or date.today()
    if fecha_vencimiento == hoy:
        return 0

    if fecha_vencimiento > hoy:
        dias = 0
        cursor = hoy
        while cursor < fecha_vencimiento:
            cursor += timedelta(days=1)
            if cursor.weekday() < 5:
                dias += 1
        return dias
    else:
        dias = 0
        cursor = fecha_vencimiento
        while cursor < hoy:
            cursor += timedelta(days=1)
            if cursor.weekday() < 5:
                dias += 1
        return -dias if dias > 0 else -1


def obtener_fecha_expiracion_efectiva(ticket):
    """Retorna la fecha/hora de expiración del enlace externo (respaldo de 3 días para tickets antiguos)."""
    if ticket.fecha_expiracion_consulta:
        return ticket.fecha_expiracion_consulta
    if ticket.fecha_creacion:
        hora_base = ticket.hora_creacion or datetime.min.time()
        dt_base = datetime.combine(ticket.fecha_creacion, hora_base)
        if settings.USE_TZ:
            dt_base = timezone.make_aware(dt_base, timezone.get_current_timezone())
        return dt_base + timedelta(days=3)
    return None


def enlace_externo_esta_vigente(ticket):
    fecha_exp = obtener_fecha_expiracion_efectiva(ticket)
    if not fecha_exp:
        return False
    ahora = timezone.now()
    if timezone.is_aware(fecha_exp) != timezone.is_aware(ahora):
        fecha_exp = timezone.make_aware(fecha_exp) if timezone.is_aware(ahora) else fecha_exp.replace(tzinfo=None)
    return ahora <= fecha_exp


def serializar_historial_ticket(ticket, publico=False, orden='asc'):
    """Construye la línea de tiempo inmutable de un ticket."""
    campo_orden = '-fecha_accion' if orden == 'desc' else 'fecha_accion'
    registros = (
        HistorialTicket.objects
        .select_related('id_usuario')
        .filter(id_ticket=ticket)
        .order_by(campo_orden, '-id_historial' if orden == 'desc' else 'id_historial')
    )

    historial = []
    for h in registros:
        dt = formatear_datetime_local(h.fecha_accion)
        item = {
            "id_historial": h.id_historial,
            "fecha": dt.strftime('%Y-%m-%d') if dt else None,
            "hora": dt.strftime('%H:%M:%S') if dt else None,
            "fecha_hora": dt.strftime('%Y-%m-%d %H:%M:%S') if dt else None,
            "tipo_accion": h.tipo_accion,
            "comentarios": h.comentarios,
            "usuario_rol": h.id_usuario.rol if h.id_usuario else "Sistema",
        }
        if not publico:
            item["usuario_nombre"] = (
                f"{h.id_usuario.nombre} {h.id_usuario.apellido}"
                if h.id_usuario else "Sistema"
            )
        historial.append(item)

    return historial

def crear_notificaciones(
    tipo,
    mensaje,
    actor=None,
    ticket=None,
    observacion=None,
    notificar_municipales=True,
    empresa_supervisores=None,
):
    """Genera notificaciones individuales respetando roles y aislamiento por empresa."""
    filtro = Q()

    if notificar_municipales:
        for rol in ROLES_MUNICIPALES:
            filtro |= Q(rol__iexact=rol)

    if empresa_supervisores is not None:
        filtro_sup = Q()
        for rol in ROLES_SUPERVISOR:
            filtro_sup |= Q(rol__iexact=rol)
        filtro |= (filtro_sup & Q(id_empresa=empresa_supervisores))

    if not filtro:
        return 0

    destinatarios = Usuario.objects.filter(filtro).distinct()
    if actor is not None:
        destinatarios = destinatarios.exclude(id_usuario=actor.id_usuario)

    lote = [
        Notificacion(
            id_usuario=dest,
            id_ticket=ticket,
            id_observacion=observacion,
            tipo=tipo,
            mensaje=mensaje,
        )
        for dest in destinatarios
    ]
    if lote:
        Notificacion.objects.bulk_create(lote)
    return len(lote)

# --- AUTENTICACIÓN Y PERFIL ---




@api_view(['POST'])
def login_view(request):
    email = request.data.get('email')
    password = request.data.get('password')

    usuario = Usuario.objects.select_related('id_empresa').filter(email=email).first()

    if usuario and check_password(password, usuario.password):
        token = signing.dumps({'id_usuario': usuario.id_usuario})
        nombre_empresa = usuario.id_empresa.razon_social if usuario.id_empresa else None

        data = {
            "token": token,
            "usuario": {
                "id_usuario": usuario.id_usuario,
                "nombre": usuario.nombre,
                "apellido": usuario.apellido,
                "email": usuario.email,
                "rol": usuario.rol,
                "id_empresa": usuario.id_empresa.id_empresa if usuario.id_empresa else None,
                "empresa_nombre": nombre_empresa,
                "empresa_asignada": nombre_empresa,
            }
        }
        return Response(data, status=status.HTTP_200_OK)

    return Response({"error": "Credenciales inválidas"}, status=status.HTTP_401_UNAUTHORIZED)


@api_view(['GET'])
def user_profile_view(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    nombre_empresa = usuario.id_empresa.razon_social if usuario.id_empresa else None
    return Response({
        "id_usuario": usuario.id_usuario,
        "nombre": usuario.nombre,
        "apellido": usuario.apellido,
        "email": usuario.email,
        "rol": usuario.rol,
        "id_empresa": usuario.id_empresa.id_empresa if usuario.id_empresa else None,
        "empresa_nombre": nombre_empresa,
        "empresa_asignada": nombre_empresa,
    }, status=status.HTTP_200_OK)

def extraer_lat_lng_texto(ubicacion):
    """Extrae (latitud, longitud) si ubicacion_observacion contiene coordenadas numéricas."""
    if not ubicacion:
        return None, None
    matches = re.findall(r'-?\d+(?:[.,]\d+)?', str(ubicacion))
    if len(matches) >= 2:
        try:
            lat = float(matches[0].replace(',', '.'))
            lng = float(matches[1].replace(',', '.'))
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                return lat, lng
        except ValueError:
            pass
    return None, None


# --- OBSERVACIONES EN TERRENO ---

@api_view(['GET', 'POST'])
def observaciones_view(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if request.method == 'GET':
        # Solo Admin y Usuario Municipal acceden a la bandeja general de observaciones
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


# --- TICKETS ---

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
            # La empresa se hereda automáticamente desde el contrato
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

        # Si el contrato define días de respuesta y no se forzó otro plazo, usar el del contrato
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
                .select_related('id_empresa', 'id_area', 'id_observacion' , 'id_contrato')
                .all()
                .order_by('-fecha_creacion', '-id_ticket')
            )
        else:
            # Aislamiento estricto: un supervisor sin empresa asignada NO ve ningún ticket
            if not usuario.id_empresa:
                return Response([], status=status.HTTP_200_OK)
            tickets = (
                Ticket.objects
                .select_related('id_empresa', 'id_area', 'id_observacion' , 'id_contrato')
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

        # Aislamiento estricto: obliga a tener empresa y que coincida exactamente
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

        # Aislamiento estricto: obliga a tener empresa y que coincida exactamente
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
        tk = Ticket.objects.select_related('id_empresa', 'id_area', 'id_observacion' , 'id_contrato').get(id_ticket=id_ticket)

        # Aislamiento estricto para roles de empresa externa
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


# --- USUARIOS Y EMPRESAS ---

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

    roles_permitidos = [
        'Administrador',
        'Usuario Municipal',
        'Supervisor de Empresa Externa',
        'Fiscalizador',
        'Operario de Empresa Externa'
    ]
    if rol not in roles_permitidos:
        return Response({"error": f"Rol inválido. Debe ser uno de: {roles_permitidos}"}, status=status.HTTP_400_BAD_REQUEST)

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
    """Activa o renueva por 3 días la vigencia del enlace público de solo lectura de un ticket."""
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in ROLES_MUNICIPALES:
        return Response(
            {"error": "Solo un Administrador o Usuario Municipal puede generar enlaces de consulta externa."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        ticket = Ticket.objects.get(id_ticket=id_ticket)

        nueva_expiracion = timezone.now() + timedelta(days=3)
        ticket.fecha_expiracion_consulta = nueva_expiracion
        ticket.save(update_fields=['fecha_expiracion_consulta'])

        exp_local = formatear_datetime_local(nueva_expiracion)

        HistorialTicket.objects.create(
            id_ticket=ticket,
            id_usuario=usuario,
            tipo_accion="Enlace Externo Generado",
            comentarios=f"Enlace de consulta externa habilitado por 3 días (vigente hasta {exp_local.strftime('%Y-%m-%d %H:%M')})."
        )

        actor_nombre = f"{usuario.nombre} {usuario.apellido}".strip()
        crear_notificaciones(
            tipo="enlace_externo",
            mensaje=f"{actor_nombre} habilitó el enlace de consulta externa (3 días) del ticket #{ticket.cod_consulta_externa}.",
            actor=usuario,
            ticket=ticket,
            notificar_municipales=True,
            empresa_supervisores=None,
        )

        return Response({
            "mensaje": "Enlace de consulta externa habilitado por 3 días.",
            "id_ticket": ticket.id_ticket,
            "cod_consulta_externa": ticket.cod_consulta_externa,
            "dias_vigencia": 3,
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


def serializar_empresa(emp):
    return {
        "id_empresa": emp.id_empresa,
        "razon_social": emp.razon_social,
        "rut_empresa": emp.rut_empresa,
        "direccion_comercial": emp.direccion_comercial,
        "direccion_base_nacimiento": emp.direccion_base_nacimiento,
        "nombre_admin_contrato": emp.nombre_admin_contrato,
        "email_admin_contrato": emp.email_admin_contrato,
        "telefono_admin_contrato": emp.telefono_admin_contrato,
        "nombre_supervisor": emp.nombre_supervisor,
        "email_supervisor": emp.email_supervisor,
        "telefono_supervisor": emp.telefono_supervisor,
    }


def serializar_usuario(u):
    nombre_empresa = u.id_empresa.razon_social if u.id_empresa else None
    return {
        "id_usuario": u.id_usuario,
        "nombre": u.nombre,
        "apellido": u.apellido,
        "email": u.email,
        "rol": u.rol,
        "id_empresa": u.id_empresa.id_empresa if u.id_empresa else None,
        "empresa_nombre": nombre_empresa,
        "razon_social": nombre_empresa,
    }

# --- HELPERS DE CONTRATOS Y ÓRDENES DE COMPRA ---

def parsear_decimal_opcional(valor):
    if valor is None or str(valor).strip() == '':
        return None
    try:
        return Decimal(str(valor).replace(',', '.').strip())
    except (InvalidOperation, ValueError):
        return None


def parsear_fecha_opcional(valor):
    if valor is None or str(valor).strip() == '':
        return None
    if isinstance(valor, date):
        return valor
    try:
        return datetime.strptime(str(valor).strip()[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def contrato_esta_vigente(contrato, fecha_base=None):
    hoy = fecha_base or date.today()
    if not contrato.fecha_inicio or not contrato.fecha_termino:
        return False
    return contrato.fecha_inicio <= hoy <= contrato.fecha_termino


def guardar_ordenes_compra(contrato, ordenes_raw, reemplazar=False):
    """
    Soporta tanto lista estructurada [{"codigo", "monto", "fecha"}]
    como texto separado por comas/saltos de línea (compatibilidad con textarea actual).
    """
    if reemplazar:
        OrdenCompra.objects.filter(id_contrato=contrato).delete()

    if not ordenes_raw:
        return

    lote = []
    if isinstance(ordenes_raw, list):
        for item in ordenes_raw:
            if isinstance(item, dict):
                codigo = str(item.get('codigo') or '').strip()
                if not codigo:
                    continue
                lote.append(OrdenCompra(
                    id_contrato=contrato,
                    codigo=codigo,
                    monto=parsear_decimal_opcional(item.get('monto')),
                    fecha=parsear_fecha_opcional(item.get('fecha')),
                ))
            elif isinstance(item, str) and item.strip():
                lote.append(OrdenCompra(id_contrato=contrato, codigo=item.strip()))
    elif isinstance(ordenes_raw, str):
        codigos = [c.strip() for c in re.split(r'[,;\n]+', ordenes_raw) if c.strip()]
        for codigo in codigos:
            lote.append(OrdenCompra(id_contrato=contrato, codigo=codigo))

    if lote:
        OrdenCompra.objects.bulk_create(lote)


def serializar_contrato(c):
    emp = c.id_empresa
    ordenes = [
        {
            "id_orden_compra": oc.id_orden_compra,
            "codigo": oc.codigo,
            "monto": float(oc.monto) if oc.monto is not None else None,
            "fecha": oc.fecha.strftime('%Y-%m-%d') if oc.fecha else None,
        }
        for oc in c.ordenes_compra.all().order_by('id_orden_compra')
    ]

    return {
        "id_contrato": c.id_contrato,
        "id_empresa": emp.id_empresa if emp else None,
        "empresa_nombre": emp.razon_social if emp else None,
        "razon_social": emp.razon_social if emp else None,
        "rut_empresa": emp.rut_empresa if emp else None,
        "nombre_contrato": c.nombre_contrato,
        "id_licitacion": c.id_licitacion,
        "vigencia_contrato": c.vigencia_contrato,
        "fecha_inicio": c.fecha_inicio.strftime('%Y-%m-%d') if c.fecha_inicio else None,
        "fecha_termino": c.fecha_termino.strftime('%Y-%m-%d') if c.fecha_termino else None,
        "vigente": contrato_esta_vigente(c),
        "monto_contrato_actualizado": float(c.monto_contrato_actualizado) if c.monto_contrato_actualizado is not None else None,
        "dias_respuesta_ticket": c.dias_respuesta_ticket,
        "ordenes_compra": ordenes,
    }


@api_view(['GET'])
def listar_empresas(request):
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    try:
        # Un supervisor u operario solo puede ver su propia empresa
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


@api_view(['GET', 'PUT', 'PATCH'])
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

    # PUT o PATCH: exclusivo para Administrador
    if usuario.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Solo un Administrador puede editar empresas."},
            status=status.HTTP_403_FORBIDDEN
        )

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


@api_view(['GET', 'PUT', 'PATCH'])
def detalle_editar_usuario(request, id_usuario):
    admin, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if admin.rol.lower() not in ROLES_ADMIN:
        return Response(
            {"error": "Acceso denegado. Solo un Administrador puede ver o editar usuarios."},
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        usuario_obj = Usuario.objects.select_related('id_empresa').get(id_usuario=id_usuario)
    except Usuario.DoesNotExist:
        return Response({"error": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(serializar_usuario(usuario_obj), status=status.HTTP_200_OK)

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

# --- NOTIFICACIONES (CAMPANA) ---

def serializar_notificacion(n):
    dt = formatear_datetime_local(n.fecha_creacion)
    return {
        "id_notificacion": n.id_notificacion,
        "tipo": n.tipo,
        "mensaje": n.mensaje,
        "leida": n.leida,
        "id_ticket": n.id_ticket_id,
        "cod_consulta_externa": n.id_ticket.cod_consulta_externa if n.id_ticket else None,
        "id_observacion": n.id_observacion_id,
        "fecha": dt.strftime('%Y-%m-%d') if dt else None,
        "hora": dt.strftime('%H:%M:%S') if dt else None,
        "fecha_hora": dt.strftime('%Y-%m-%d %H:%M:%S') if dt else None,
    }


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
        if solo_no_leidas:
            qs = base_qs.filter(leida=False)
        else:
            qs = base_qs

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

    # PUT, PATCH o DELETE: exclusivo para Administrador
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



# --- CONTRATOS ---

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

        # Aislamiento para usuarios de empresa externa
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

    # PUT, PATCH o DELETE: exclusivo para Administrador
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

    # PUT o PATCH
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

