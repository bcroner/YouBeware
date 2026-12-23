from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"


def _first(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        for item in value:
            if found := _first(item):
                return found
        return ""
    return str(value)


def handler(exc, context):
    """Every error carries `detail` (one sentence to show) and `fields` where a form was wrong."""
    response = exception_handler(exc, context)
    if response is None:
        return None
    data = response.data
    if isinstance(data, dict) and set(data) == {"detail"}:
        return response
    response.data = {"detail": _first(data), "fields": data if isinstance(data, dict) else {}}
    return response
