import os
from functools import wraps

from django.utils.cache import patch_cache_control

# Parámetros con los que una página sigue siendo pública y cacheable.
# Cualquier otro (?q=, ?resena=, ?familia_txt=...) se sirve siempre fresco desde Django.
PARAMS_CACHEABLES = {"page", "genero", "marca", "familia", "nota", "precio", "tamano", "formato", "intensidad", "stock", "orden"}

# Parámetros de seguimiento que agregan Meta, Google, TikTok y los correos. Las vistas no los leen
# (la página sale igual con o sin ellos), así que no deben volverla privada: antes, un clic desde
# Instagram con ?fbclid= hacía BYPASS en Cloudflare y caía siempre en Django.
# El píxel de Meta sigue leyendo fbclid desde la URL del navegador; esto solo cambia la caché.
PARAMS_SEGUIMIENTO = {"fbclid", "gclid", "gbraid", "wbraid", "msclkid", "ttclid", "igshid", "mc_cid", "mc_eid", "_ga"}


def _params_relevantes(request):
    return {
        k for k in request.GET.keys()
        if k not in PARAMS_SEGUIMIENTO and not k.startswith("utm_")
    }

# Cuánto guarda el CDN de Vercel cada página antes de volver a pedirla a Django (y a la base).
# Con 300 s, cada URL despertaba Neon cada 5 minutos y la base nunca llegaba a suspenderse.
# Se puede cambiar sin tocar código con la variable CACHE_CDN_SEGUNDOS en Vercel.
SEGUNDOS_POR_DEFECTO = int(os.environ.get("CACHE_CDN_SEGUNDOS", 3600))


def cache_cdn(segundos=None):
    """Deja que el CDN de Vercel guarde la página `segundos` y la siga sirviendo
    (mientras la renueva en segundo plano) hasta 24 h si Django tarda o falla.

    No se cachea si:
      - no es GET o la respuesta no es 200,
      - la URL trae parámetros fuera de PARAMS_CACHEABLES (sin contar los de seguimiento),
      - el visitante tiene sesión (admin logueado: ve los cambios al instante),
      - la respuesta fija cookies.
    """
    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            response = view(request, *args, **kwargs)
            if (
                request.method == "GET"
                and response.status_code == 200
                and _params_relevantes(request) <= PARAMS_CACHEABLES
                and "sessionid" not in request.COOKIES
                and not response.cookies
            ):
                patch_cache_control(
                    response, public=True, max_age=0,
                    s_maxage=max(segundos or 0, SEGUNDOS_POR_DEFECTO),
                    stale_while_revalidate=86400,
                )
            else:
                patch_cache_control(response, private=True, no_cache=True)
            return response
        return wrapper
    return deco
