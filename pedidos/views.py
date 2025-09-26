from django.http import JsonResponse
from django.utils.timezone import now
from datetime import timedelta
from django.db.models import Sum
from .models import Pedido
from django.http import HttpResponse
from django.shortcuts import render, get_object_or_404
from .models import Producto
from django.utils import timezone
from django.contrib import messages
from django.db import transaction
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.core.paginator import Paginator

import time



def index(request):
    return render(request, "index.html")


def actualizar_estado(request, pedido_id):
    pedido = get_object_or_404(Pedido, id=pedido_id)

    if pedido.estado == "pendiente":
        producto = pedido.producto
        if producto.stock >= pedido.cantidad:
            producto.stock -= pedido.cantidad
            producto.save()
            pedido.estado = "despachado"
            pedido.save()
            return JsonResponse({
                "id": pedido.id,
                "estado": pedido.estado,
                "producto": producto.nombre,
                "stock_restante": producto.stock
            })
        else:
            return JsonResponse({
                "error": "No hay stock suficiente para despachar este pedido"
            }, status=400)

    return JsonResponse({"id": pedido.id, "estado": pedido.estado})


def lista_pedidos(request):
    pedidos = Pedido.objects.all()
    return render(request, "pedidos/lista.html", {"pedidos": pedidos})

def despachar_pedido(request, pedido_id):
    pedido = get_object_or_404(Pedido, id=pedido_id)
    producto_nombre = pedido.nombre

    stock_actual = INVENTARIO.get(producto_nombre, 0)

    if stock_actual >= pedido.cantidad:
        INVENTARIO[producto_nombre] = stock_actual - pedido.cantidad
        mensaje = f"✅ Pedido {pedido.id} despachado. Stock de {producto_nombre}: {INVENTARIO[producto_nombre]}"
    else:
        mensaje = f"❌ No hay suficiente stock para {producto_nombre}. Disponible: {stock_actual}, pedido: {pedido.cantidad}"

    return HttpResponse(mensaje)


def reporte_productos(request):
    inicio = time.time()

    hace_tres_meses = timezone.now() - timezone.timedelta(days=90)
    productos = (Pedido.objects
                 .filter(fecha__gte=hace_tres_meses)
                 .values("items__producto__nombre")
                 .annotate(total_vendido=Sum("items__cantidad"))
                 .order_by("-total_vendido")[:10])

    fin = time.time()
    latencia = fin - inicio

    return render(request, "reporte.html", {
        "productos": productos,
        "latencia": f"{latencia:.2f} segundos"
    })


@csrf_exempt  # ← SIN CSRF para testing
@require_POST
def despachar_pedido(request, pedido_id):
    """Vista para despachar un pedido específico - SIN CSRF"""
    
    try:
        with transaction.atomic():
            # Obtener pedido con select_for_update para evitar race conditions
            pedido = get_object_or_404(
                Pedido.objects.select_for_update().select_related('producto'), 
                id=pedido_id
            )
            
            # Verificar si ya está despachado
            if pedido.estado == 'despachado':
                return JsonResponse({
                    'success': False, 
                    'message': 'El pedido ya está despachado'
                })
            
            # Verificar stock disponible
            producto = pedido.producto
            if producto.stock < pedido.cantidad:
                return JsonResponse({
                    'success': False,
                    'message': f'Stock insuficiente. Disponible: {producto.stock}, Solicitado: {pedido.cantidad}'
                })
            
            # Actualizar stock y estado del pedido
            producto.stock -= pedido.cantidad
            pedido.estado = 'despachado'
            
            # Guardar cambios
            producto.save(update_fields=['stock'])
            pedido.save(update_fields=['estado'])
            
            # Respuesta exitosa
            return JsonResponse({
                'success': True,
                'message': f'Pedido #{pedido.id} despachado exitosamente',
                'nuevo_stock': producto.stock,
                'estado': pedido.estado
            })
            
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': f'Error al despachar pedido: {str(e)}'
        })


def despachar_multiple(request):
    """Vista para despachar múltiples pedidos (BONUS)"""
    if request.method == 'POST':
        pedidos_ids = request.POST.getlist('pedidos_ids')
        
        if not pedidos_ids:
            messages.warning(request, 'No se seleccionaron pedidos')
            return redirect('lista_pedidos')
        
        despachados = 0
        errores = 0
        
        with transaction.atomic():
            for pedido_id in pedidos_ids:
                try:
                    pedido = Pedido.objects.select_for_update().select_related('producto').get(id=pedido_id)
                    
                    if pedido.estado == 'pendiente' and pedido.producto.stock >= pedido.cantidad:
                        pedido.producto.stock -= pedido.cantidad
                        pedido.estado = 'despachado'
                        
                        pedido.producto.save(update_fields=['stock'])
                        pedido.save(update_fields=['estado'])
                        despachados += 1
                    else:
                        errores += 1
                        
                except Pedido.DoesNotExist:
                    errores += 1
        
        if despachados > 0:
            messages.success(request, f'{despachados} pedidos despachados exitosamente')
        if errores > 0:
            messages.warning(request, f'{errores} pedidos no pudieron ser despachados (ya despachados o sin stock)')
    
    return redirect('lista_pedidos')
