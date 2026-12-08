from .auth import (
    login_view,
    user_profile_view,
)
from .observaciones import (
    observaciones_view,
    mis_observaciones_fiscalizador_view,
    rechazar_observacion_view,
)
from .tickets import (
    convertir_observacion_a_ticket,
    bandeja_supervisor,
    responder_ticket_supervisor,
    subsanar_ticket_supervisor,
    auditar_ticket_municipal,
    detalle_ticket_view,
    historial_ticket_view,
    alertas_tickets_por_vencer,
    generar_enlace_externo_ticket,
    consulta_externa_ticket,
)
from .admin_gestion import (
    registrar_usuario,
    listar_usuarios,
    detalle_editar_usuario,
    crear_empresa,
    listar_empresas,
    detalle_editar_empresa,
)
from .contratos import (
    crear_contrato,
    listar_contratos,
    detalle_editar_contrato,
)
from .notificaciones import (
    listar_notificaciones,
    marcar_notificacion_leida,
    marcar_todas_notificaciones_leidas,
)
from .reportes import (
    resumen_reportes_view,
    exportar_reporte_excel_view,
)