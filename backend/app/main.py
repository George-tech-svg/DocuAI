"""Create the FastAPI application and configure middleware and routing."""

import hmac
import logging
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.core.config import get_settings
from app.core.observability import CorrelationIdMiddleware, configure_logging, initialize_error_monitoring, new_request_id, request_id_context
from app.api.v1.router import api_router
configure_logging()
initialize_error_monitoring()
logger = logging.getLogger('documind.api')
api = FastAPI(title='DocuMind AI', description='Intelligent document management, semantic search, and retrieval-augmented generation', version='1.0.0')
settings = get_settings()
allowed_origins = {
    origin.strip().rstrip('/')
    for origin in (settings.FRONTEND_ORIGIN, *settings.FRONTEND_ORIGINS.split(','))
    if origin.strip()
}
# Keep the production Vercel origin available even when an environment value
# is missing or stale. Additional preview origins remain configurable.
allowed_origins.add('https://docuai-ljxe.vercel.app')
api.include_router(api_router, prefix=get_settings().API_V1_PREFIX)

@api.middleware('http')
async def correlation_middleware(request: Request, call_next):
    started_at = time.perf_counter()
    request_id = new_request_id(request.headers.get('X-Request-ID'))
    request.state.correlation_id = request_id
    context_token = request_id_context.set(request_id)
    try:
        response = await call_next(request)
    except Exception:
        route_template = getattr(request.scope.get('route'), 'path', 'unmatched-route')
        logger.exception('Unhandled request failure for %s %s', request.method, route_template)
        response = JSONResponse(
            {'detail': 'An unexpected error occurred. Please try again.', 'request_id': request_id},
            status_code=500,
        )
    finally:
        route_template = getattr(request.scope.get('route'), 'path', 'unmatched-route')
        duration_ms = (time.perf_counter() - started_at) * 1000
        logger.info('request.complete method=%s route=%s status=%s duration_ms=%.1f', request.method, route_template, response.status_code if 'response' in locals() else 500, duration_ms)
        request_id_context.reset(context_token)
    response.headers['X-Request-ID'] = request_id
    return response

@api.exception_handler(StarletteHTTPException)
async def http_error_response(request: Request, exc: StarletteHTTPException):
    request_id = getattr(request.state, 'correlation_id', '-')
    detail = exc.detail if exc.status_code < 500 and isinstance(exc.detail, str) else 'The service could not complete this request.'
    return JSONResponse({'detail': detail, 'request_id': request_id}, status_code=exc.status_code, headers={**(exc.headers or {}), 'X-Request-ID': request_id})

@api.exception_handler(RequestValidationError)
async def validation_error_response(request: Request, _exc: RequestValidationError):
    request_id = getattr(request.state, 'correlation_id', '-')
    return JSONResponse({'detail': 'Check the submitted fields and try again.', 'request_id': request_id}, status_code=422, headers={'X-Request-ID': request_id})

@api.middleware('http')
async def csrf_guard(request: Request, call_next):
    """Double-submit CSRF protection for browser mutations using cookies."""
    if request.method in {'GET', 'HEAD', 'OPTIONS', 'TRACE'}:
        return await call_next(request)
    path = request.url.path
    api_prefix = get_settings().API_V1_PREFIX.rstrip('/')
    mpesa_callback_prefix = f'{api_prefix}/billing/mpesa/callback/'
    whatsapp_webhook_path = f'{api_prefix}/channels/whatsapp/webhook'
    if path.startswith(mpesa_callback_prefix) or path == whatsapp_webhook_path:
        return await call_next(request)
    # API keys are explicit bearer credentials and are not ambient browser
    # cookies, so they do not use the browser double-submit CSRF token.
    if request.headers.get('Authorization','').lower().startswith('bearer dm_live_'):
        return await call_next(request)
    cookie_value = request.cookies.get('documind_csrf')
    header_value = request.headers.get('X-CSRF-Token')
    if not cookie_value or not header_value or not hmac.compare_digest(cookie_value, header_value):
        request_id = getattr(request.state, 'correlation_id', '-')
        return JSONResponse({'detail': 'Request verification failed. Refresh the page and try again.', 'request_id': request_id}, status_code=403, headers={'X-Request-ID': request_id})
    return await call_next(request)

@api.get('/')
def home():
    return {'app': 'DocuMind AI', 'docs': '/docs'}

# Wrap the complete FastAPI app so CORS headers are also added to unhandled
# 500 responses. Otherwise browser clients can misreport backend crashes as
# a CORS failure because ServerErrorMiddleware sits outside app middleware.
app = CorrelationIdMiddleware(CORSMiddleware(
    app=api,
    allow_origins=sorted(allowed_origins),
    # The app uses credentialed cookie sessions. Trust only configured origins;
    # preview deployments must be explicitly listed in FRONTEND_ORIGINS.
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
))
