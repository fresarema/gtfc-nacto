from django.db import models

class Empresa(models.Model):
    id_empresa = models.AutoField(primary_key=True)
    razon_social = models.CharField(max_length=200) # Reemplaza a nombre_empresa
    rut_empresa = models.CharField(max_length=12)
    direccion_comercial = models.CharField(max_length=255, null=True, blank=True)
    direccion_base_nacimiento = models.CharField(max_length=255, null=True, blank=True)
    nombre_admin_contrato = models.CharField(max_length=100, null=True, blank=True)
    email_admin_contrato = models.EmailField(null=True, blank=True)
    telefono_admin_contrato = models.CharField(max_length=20, null=True, blank=True)
    nombre_supervisor = models.CharField(max_length=100, null=True, blank=True)
    email_supervisor = models.EmailField(null=True, blank=True)
    telefono_supervisor = models.CharField(max_length=20, null=True, blank=True)

    class Meta:
        db_table = 'empresa'

class Contrato(models.Model):
    id_contrato = models.AutoField(primary_key=True)
    id_empresa = models.ForeignKey(
        Empresa,
        on_delete=models.RESTRICT,
        related_name='contratos',
        db_column='id_empresa'
    )
    nombre_contrato = models.CharField(max_length=255)
    id_licitacion = models.CharField(max_length=100, null=True, blank=True)
    vigencia_contrato = models.CharField(max_length=100, null=True, blank=True)
    fecha_inicio = models.DateField()
    fecha_termino = models.DateField()
    monto_contrato_actualizado = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True
    )
    dias_respuesta_ticket = models.IntegerField(default=5)

    class Meta:
        db_table = 'contrato'


class OrdenCompra(models.Model):
    id_orden_compra = models.AutoField(primary_key=True)
    id_contrato = models.ForeignKey(
        Contrato,
        on_delete=models.CASCADE,
        related_name='ordenes_compra',
        db_column='id_contrato'
    )
    codigo = models.CharField(max_length=100)
    monto = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    fecha = models.DateField(null=True, blank=True)

    class Meta:
        db_table = 'orden_compra'


class Area(models.Model):
    id_area = models.AutoField(primary_key=True)
    nombre_area = models.CharField(max_length=100)

    class Meta:
        db_table = 'area'

class Usuario(models.Model):
    id_usuario = models.AutoField(primary_key=True)
    # Se permite null porque los usuarios municipales no tienen empresa
    id_empresa = models.ForeignKey(Empresa, on_delete=models.SET_NULL, null=True, blank=True, db_column='id_empresa')
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    password = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    rol = models.CharField(max_length=50)

    class Meta:
        db_table = 'usuario'

class ObservacionTerreno(models.Model):
    id_observacion = models.AutoField(primary_key=True)
    id_fiscalizador = models.ForeignKey(Usuario, on_delete=models.RESTRICT, db_column='id_fiscalizador')
    id_empresa = models.ForeignKey(Empresa, on_delete=models.SET_NULL, null=True, blank=True, db_column='id_empresa')
    fecha_registro = models.DateField(auto_now_add=True)
    hora_registro = models.TimeField(auto_now_add=True)
    descripcion = models.TextField()
    ubicacion_observacion = models.JSONField()
    estado = models.CharField(max_length=50, default='Pendiente')

    class Meta:
        db_table = 'observacion_terreno'

class Fotografia(models.Model):
    id_fotografia = models.AutoField(primary_key=True)
    id_observacion = models.ForeignKey(ObservacionTerreno, on_delete=models.CASCADE, db_column='id_observacion')
    url_fotografia = models.CharField(max_length=255)

    class Meta:
        db_table = 'fotografia'

class Ticket(models.Model):
    id_ticket = models.AutoField(primary_key=True)
    id_observacion = models.ForeignKey(ObservacionTerreno, on_delete=models.RESTRICT, db_column='id_observacion')
    id_empresa = models.ForeignKey(Empresa, on_delete=models.RESTRICT, db_column='id_empresa')
    id_contrato = models.ForeignKey(
        Contrato,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name='tickets',
        db_column='id_contrato'
    )
    id_area = models.ForeignKey(Area, on_delete=models.RESTRICT, db_column='id_area')
    
    # Relaciones con Usuario requieren related_name cuando hay más de un ForeignKey a la misma tabla
    # Permite null por si una empresa recién creada todavía no tiene un usuario supervisor asignado
    supervisor_ticket = models.ForeignKey(
        Usuario,
        related_name='tickets_supervisados',
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        db_column='supervisor_ticket'
    )
    creador_ticket = models.ForeignKey(Usuario, related_name='tickets_creados', on_delete=models.RESTRICT, db_column='creador_ticket')
    
    prioridad = models.CharField(max_length=50)
    descripcion = models.TextField() 
    dias_plazo = models.IntegerField()
    fecha_creacion = models.DateField(auto_now_add=True)
    hora_creacion = models.TimeField(auto_now_add=True)
    fecha_vencimiento = models.DateField(null=True, blank=True)
    hora_vencimiento = models.TimeField(null=True, blank=True)
    fecha_respuesta_supervisor = models.DateField(null=True, blank=True)
    hora_respuesta_supervisor = models.TimeField(null=True, blank=True)
    estado = models.CharField(max_length=50, default='Abierto')
    cod_consulta_externa = models.CharField(max_length=50, unique=True)
    fecha_expiracion_consulta = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'ticket'


class HistorialTicket(models.Model):
    id_historial = models.AutoField(primary_key=True)
    id_ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, db_column='id_ticket')
    id_usuario = models.ForeignKey(Usuario, on_delete=models.RESTRICT, db_column='id_usuario')
    
    # Inmutabilidad: Cada acción queda registrada con fecha y hora exactas
    fecha_accion = models.DateTimeField(auto_now_add=True)
    tipo_accion = models.CharField(max_length=100)
    comentarios = models.TextField()

    class Meta:
        db_table = 'historial_ticket'

class EvidenciaOperario(models.Model):
    id_evidencia = models.AutoField(primary_key=True)
    id_ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, db_column='id_ticket')
    id_operario = models.ForeignKey(Usuario, on_delete=models.RESTRICT, db_column='id_operario')
    fecha_registro = models.DateField(auto_now_add=True)
    hora_registro = models.TimeField(auto_now_add=True)
    descripcion = models.TextField()
    
    class Meta:
        db_table = 'evidencia_operario'

class FotografiaEvidencia(models.Model):
    id_foto_evidencia = models.AutoField(primary_key=True)
    id_evidencia = models.ForeignKey(EvidenciaOperario, on_delete=models.CASCADE, db_column='id_evidencia')
    url_fotografia = models.CharField(max_length=255)

    class Meta:
        db_table = 'fotografia_evidencia'

class Notificacion(models.Model):
    id_notificacion = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey(
        Usuario,
        on_delete=models.CASCADE,
        related_name='notificaciones',
        db_column='id_usuario'
    )
    id_ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        db_column='id_ticket'
    )
    id_observacion = models.ForeignKey(
        ObservacionTerreno,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        db_column='id_observacion'
    )
    tipo = models.CharField(max_length=50)
    mensaje = models.TextField()
    leida = models.BooleanField(default=False)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notificacion'
        ordering = ['-fecha_creacion']