from django.contrib.auth.hashers import check_password
from django.core import signing
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from ..models import Usuario
from .helpers import obtener_usuario_autenticado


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