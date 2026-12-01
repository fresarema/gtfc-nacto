import re
from datetime import timedelta, date, datetime
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.core import signing
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from ..models import Usuario, HistorialTicket, Notificacion, OrdenCompra


# --- CONSTANTES DE ROLES ---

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


# --- AUTENTICACIÓN ---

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


# --- FECHAS, PLAZOS Y UBICACIÓN ---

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
    > 0: días hábiles que faltan | 0: vence hoy | < 0: días hábiles de atraso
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


# --- SERIALIZADORES Y UTILIDADES DE DOMINIO ---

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


def guardar_ordenes_compra(contrato, ordenes_raw, reemplazar=False):
    """
    Soporta tanto lista estructurada [{"codigo", "monto", "fecha"}]
    como texto separado por comas/saltos de línea.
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