"""Errores tipados: cada uno indica si tiene sentido reintentar o no."""


class TriageError(Exception):
    """Base de los errores del servicio."""


class InvalidQueryError(TriageError):
    """La consulta no se puede procesar (vacía, demasiado larga). Error del caller: no se reintenta."""


class ContractError(TriageError):
    """Se agotaron los reintentos sin obtener una respuesta que cumpla el contrato."""


class ProviderError(TriageError):
    """Error del proveedor que persiste tras los reintentos (o que no es transitorio, ej. API key inválida)."""


class ConfigError(TriageError):
    """Falta configuración (API key, proveedor o versión de prompt desconocidos)."""
