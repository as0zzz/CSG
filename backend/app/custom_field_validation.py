"""Pure validation helpers for project custom field values."""
from datetime import date
import math
from typing import Any

from fastapi import HTTPException


def fail(message: str, status: int = 422):
    raise HTTPException(status_code=status, detail=message)


def validate_field_value(field: Any, raw: Any) -> Any:
    """Validate and normalize a custom field value against the field's type and required flag."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if field.required:
            fail(f'Поле «{field.name}» обязательно для заполнения', 422)
        return None
    kind = field.field_type
    if kind == 'text':
        if not isinstance(raw, str):
            fail(f'Поле «{field.name}» должно быть строкой', 422)
        text = raw.strip()
        if len(text) > 1000:
            fail(f'Поле «{field.name}» превышает 1000 символов', 422)
        return text
    if kind == 'number':
        if isinstance(raw, bool):
            fail(f'Поле «{field.name}» должно быть числом', 422)
        try:
            num = float(raw)
        except (TypeError, ValueError):
            fail(f'Поле «{field.name}» должно быть числом', 422)
        if not math.isfinite(num):
            fail(f'Поле «{field.name}» должно быть конечным числом', 422)
        return int(num) if num.is_integer() else num
    if kind == 'date':
        if not isinstance(raw, str):
            fail(f'Поле «{field.name}» должно быть датой в формате ГГГГ-ММ-ДД', 422)
        try:
            date.fromisoformat(raw.strip())
        except ValueError:
            fail(f'Поле «{field.name}» должно быть корректной датой', 422)
        return raw.strip()
    if kind == 'boolean':
        if not isinstance(raw, bool):
            fail(f'Поле «{field.name}» должно быть логическим значением', 422)
        return raw
    if kind == 'select':
        if not isinstance(raw, str) or raw not in (field.options or []):
            fail(f'Значение поля «{field.name}» должно быть выбрано из списка', 422)
        return raw
    fail('Неизвестный тип пользовательского поля', 422)
