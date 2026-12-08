from datetime import datetime
from io import BytesIO
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from ..models import Ticket, HistorialTicket, ObservacionTerreno
from .helpers import (
    ROLES_MUNICIPALES,
    ROLES_SUPERVISOR,
    obtener_usuario_autenticado,
    formatear_datetime_local,
)


def _filtrar_tickets_reporte(request, usuario):
    """Aplica aislamiento por rol y filtros opcionales (mes=YYYY-MM, id_empresa, id_contrato)."""
    qs = (
        Ticket.objects
        .select_related('id_empresa', 'id_contrato', 'id_area', 'id_observacion')
        .all()
        .order_by('-fecha_creacion', '-id_ticket')
    )

    filtros_aplicados = {
        "mes": None,
        "id_empresa": None,
        "id_contrato": None,
    }

    if usuario.rol.lower() in ROLES_SUPERVISOR:
        if not usuario.id_empresa:
            return qs.none(), filtros_aplicados, None
        qs = qs.filter(id_empresa=usuario.id_empresa)
        filtros_aplicados["id_empresa"] = usuario.id_empresa_id
    else:
        id_empresa = request.query_params.get('id_empresa')
        if id_empresa:
            qs = qs.filter(id_empresa_id=id_empresa)
            filtros_aplicados["id_empresa"] = int(id_empresa) if str(id_empresa).isdigit() else id_empresa

    id_contrato = request.query_params.get('id_contrato')
    if id_contrato:
        qs = qs.filter(id_contrato_id=id_contrato)
        filtros_aplicados["id_contrato"] = int(id_contrato) if str(id_contrato).isdigit() else id_contrato

    mes = request.query_params.get('mes')  # Formato: YYYY-MM
    if mes:
        try:
            anio_str, mes_str = mes.strip().split('-')
            anio = int(anio_str)
            mes_num = int(mes_str)
            if not (1 <= mes_num <= 12):
                raise ValueError()
            qs = qs.filter(fecha_creacion__year=anio, fecha_creacion__month=mes_num)
            filtros_aplicados["mes"] = f"{anio:04d}-{mes_num:02d}"
        except ValueError:
            return None, None, Response(
                {"error": "Formato de 'mes' inválido. Use YYYY-MM (ejemplo: 2026-12)."},
                status=status.HTTP_400_BAD_REQUEST
            )

    return qs, filtros_aplicados, None


def _obtener_fechas_cierre(ticket_ids):
    """Retorna {id_ticket: date_cierre} usando el último cierre municipal en HistorialTicket."""
    if not ticket_ids:
        return {}

    registros = (
        HistorialTicket.objects
        .filter(
            id_ticket_id__in=ticket_ids,
            tipo_accion="Auditoría Municipal",
            comentarios__icontains="Decisión: Cerrado"
        )
        .order_by('fecha_accion', 'id_historial')
    )

    fechas_cierre = {}
    for h in registros:
        dt_local = formatear_datetime_local(h.fecha_accion)
        if dt_local:
            fechas_cierre[h.id_ticket_id] = dt_local.date()
    return fechas_cierre


def _calcular_metricas_reporte(tickets_qs, filtros_aplicados):
    tickets = list(tickets_qs)
    total_tickets = len(tickets)
    ticket_ids = [tk.id_ticket for tk in tickets]
    fechas_cierre = _obtener_fechas_cierre(ticket_ids)

    por_estado = {"Abierto": 0, "En Revisión": 0, "Rechazado": 0, "Cerrado": 0}
    por_prioridad = {}
    por_empresa = {}
    por_contrato = {}
    por_area = {}

    resueltos_a_tiempo = 0
    resueltos_fuera_plazo = 0
    horas_conversion = []
    detalle_filas = []

    for tk in tickets:
        estado_tk = tk.estado or "Sin Estado"
        por_estado[estado_tk] = por_estado.get(estado_tk, 0) + 1

        prio = tk.prioridad or "Sin Prioridad"
        por_prioridad[prio] = por_prioridad.get(prio, 0) + 1

        emp_nombre = tk.id_empresa.razon_social if tk.id_empresa else "Sin Empresa"
        por_empresa[emp_nombre] = por_empresa.get(emp_nombre, 0) + 1

        cont_nombre = tk.id_contrato.nombre_contrato if tk.id_contrato else "Sin Contrato"
        por_contrato[cont_nombre] = por_contrato.get(cont_nombre, 0) + 1

        area_nombre = tk.id_area.nombre_area if tk.id_area else "General"
        por_area[area_nombre] = por_area.get(area_nombre, 0) + 1

        # KPI 1: TRTT (contra fecha de cierre municipal)
        fecha_cierre = fechas_cierre.get(tk.id_ticket)
        if estado_tk.lower() == 'cerrado':
            if fecha_cierre and tk.fecha_vencimiento and fecha_cierre <= tk.fecha_vencimiento:
                resueltos_a_tiempo += 1
                cumplio_sla = "A Tiempo"
            else:
                resueltos_fuera_plazo += 1
                cumplio_sla = "Fuera de Plazo"
        else:
            cumplio_sla = "Pendiente"

        # KPI 2: TPC (horas entre creación de observación y creación de ticket)
        horas_conv_tk = None
        obs = tk.id_observacion
        if obs and obs.fecha_registro and obs.hora_registro and tk.fecha_creacion and tk.hora_creacion:
            dt_obs = datetime.combine(obs.fecha_registro, obs.hora_registro)
            dt_tk = datetime.combine(tk.fecha_creacion, tk.hora_creacion)
            diff_horas = (dt_tk - dt_obs).total_seconds() / 3600.0
            if diff_horas >= 0:
                horas_conv_tk = round(diff_horas, 2)
                horas_conversion.append(diff_horas)

        detalle_filas.append({
            "id_ticket": tk.id_ticket,
            "codigo": tk.cod_consulta_externa,
            "empresa": emp_nombre,
            "contrato": cont_nombre,
            "area": area_nombre,
            "prioridad": prio,
            "estado": estado_tk,
            "fecha_creacion": tk.fecha_creacion.strftime('%Y-%m-%d') if tk.fecha_creacion else "",
            "fecha_vencimiento": tk.fecha_vencimiento.strftime('%Y-%m-%d') if tk.fecha_vencimiento else "",
            "fecha_cierre": fecha_cierre.strftime('%Y-%m-%d') if fecha_cierre else "",
            "cumplimiento_sla": cumplio_sla,
            "horas_conversion": horas_conv_tk,
        })

    trtt_valor = round((resueltos_a_tiempo / total_tickets) * 100, 2) if total_tickets > 0 else 0.0
    trtt_meta = 85.0

    tpc_valor = round(sum(horas_conversion) / len(horas_conversion), 2) if horas_conversion else 0.0
    tpc_meta = 4.0

    obs_qs = ObservacionTerreno.objects.all()
    if filtros_aplicados["id_empresa"]:
        obs_qs = obs_qs.filter(id_empresa_id=filtros_aplicados["id_empresa"])
    if filtros_aplicados["mes"]:
        anio, mes_num = map(int, filtros_aplicados["mes"].split('-'))
        obs_qs = obs_qs.filter(fecha_registro__year=anio, fecha_registro__month=mes_num)

    resumen = {
        "filtros": filtros_aplicados,
        "total_tickets": total_tickets,
        "kpis": {
            "trtt": {
                "nombre": "Tasa de Resolución de Tickets a Tiempo (TRTT)",
                "valor": trtt_valor,
                "unidad": "%",
                "meta": trtt_meta,
                "cumple_meta": trtt_valor >= trtt_meta if total_tickets > 0 else None,
                "resueltos_a_tiempo": resueltos_a_tiempo,
                "resueltos_fuera_plazo": resueltos_fuera_plazo,
                "total_asignados": total_tickets,
            },
            "tpc": {
                "nombre": "Tiempo Promedio de Conversión (TPC)",
                "valor": tpc_valor,
                "unidad": "horas",
                "meta": tpc_meta,
                "cumple_meta": tpc_valor <= tpc_meta if horas_conversion else None,
                "tickets_evaluados": len(horas_conversion),
            },
        },
        "por_estado": por_estado,
        "por_prioridad": [{"prioridad": k, "cantidad": v} for k, v in por_prioridad.items()],
        "por_empresa": [{"empresa": k, "cantidad": v} for k, v in por_empresa.items()],
        "por_contrato": [{"contrato": k, "cantidad": v} for k, v in por_contrato.items()],
        "por_area": [{"area": k, "cantidad": v} for k, v in por_area.items()],
        "observaciones": {
            "total": obs_qs.count(),
            "pendientes": obs_qs.filter(estado__iexact='Pendiente').count(),
            "convertidas": obs_qs.filter(estado__iexact='Convertido').count(),
        },
    }

    return resumen, detalle_filas


@api_view(['GET'])
def resumen_reportes_view(request):
    """Retorna KPIs (TRTT, TPC) y métricas generales filtrables por mes, empresa y contrato."""
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response(
            {"error": "No tienes permisos para acceder a los reportes."},
            status=status.HTTP_403_FORBIDDEN
        )

    tickets_qs, filtros_aplicados, error_filtro = _filtrar_tickets_reporte(request, usuario)
    if error_filtro:
        return error_filtro

    try:
        resumen, _ = _calcular_metricas_reporte(tickets_qs, filtros_aplicados)
        return Response(resumen, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def exportar_reporte_excel_view(request):
    """Genera y descarga un archivo Excel (.xlsx) con Resumen/KPIs y Detalle de Tickets."""
    usuario, error_resp = obtener_usuario_autenticado(request)
    if error_resp:
        return error_resp

    if usuario.rol.lower() not in (ROLES_MUNICIPALES + ROLES_SUPERVISOR):
        return Response(
            {"error": "No tienes permisos para exportar reportes."},
            status=status.HTTP_403_FORBIDDEN
        )

    tickets_qs, filtros_aplicados, error_filtro = _filtrar_tickets_reporte(request, usuario)
    if error_filtro:
        return error_filtro

    try:
        resumen, detalle_filas = _calcular_metricas_reporte(tickets_qs, filtros_aplicados)

        wb = openpyxl.Workbook()

        header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        title_font = Font(size=13, bold=True, color="1E3A8A")

        # --- HOJA 1: RESUMEN Y KPIs ---
        ws1 = wb.active
        ws1.title = "Resumen y KPIs"

        ws1["A1"] = "Reporte General de Gestión de Tickets (GTFC)"
        ws1["A1"].font = title_font
        ws1["A2"] = f"Periodo: {filtros_aplicados['mes'] or 'Histórico Completo'}"
        ws1["A3"] = f"Total de Tickets Evaluados: {resumen['total_tickets']}"

        ws1.append([])
        ws1.append(["Indicador (KPI)", "Valor Actual", "Meta", "Cumple Meta"])
        for cell in ws1[5]:
            cell.fill = header_fill
            cell.font = header_font

        trtt = resumen["kpis"]["trtt"]
        tpc = resumen["kpis"]["tpc"]
        ws1.append([
            trtt["nombre"],
            f"{trtt['valor']}%",
            f">= {trtt['meta']}%",
            "Sí" if trtt["cumple_meta"] else ("No" if trtt["cumple_meta"] is False else "N/A"),
        ])
        ws1.append([
            tpc["nombre"],
            f"{tpc['valor']} horas",
            f"<= {tpc['meta']} horas",
            "Sí" if tpc["cumple_meta"] else ("No" if tpc["cumple_meta"] is False else "N/A"),
        ])

        ws1.append([])
        ws1.append(["Estado del Ticket", "Cantidad"])
        for cell in ws1[9]:
            cell.fill = header_fill
            cell.font = header_font
        for estado_k, cant in resumen["por_estado"].items():
            ws1.append([estado_k, cant])

        for col, width in [("A", 45), ("B", 18), ("C", 18), ("D", 16)]:
            ws1.column_dimensions[col].width = width

        # --- HOJA 2: DETALLE DE TICKETS ---
        ws2 = wb.create_sheet(title="Detalle de Tickets")
        columnas = [
            "ID", "Código", "Empresa", "Contrato", "Área", "Prioridad",
            "Estado", "Fecha Creación", "Fecha Vencimiento", "Fecha Cierre",
            "Cumplimiento SLA", "Horas Conversión (TPC)"
        ]
        ws2.append(columnas)
        for cell in ws2[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

        for fila in detalle_filas:
            ws2.append([
                fila["id_ticket"],
                fila["codigo"],
                fila["empresa"],
                fila["contrato"],
                fila["area"],
                fila["prioridad"],
                fila["estado"],
                fila["fecha_creacion"],
                fila["fecha_vencimiento"],
                fila["fecha_cierre"],
                fila["cumplimiento_sla"],
                fila["horas_conversion"] if fila["horas_conversion"] is not None else "N/A",
            ])

        for col_idx, width in enumerate([8, 16, 26, 28, 18, 12, 14, 15, 17, 15, 18, 22], start=1):
            ws2.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

        buffer = BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        sufijo_mes = filtros_aplicados["mes"] or "historico"
        filename = f"reporte_gtfc_{sufijo_mes}.xlsx"

        response = HttpResponse(
            buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)