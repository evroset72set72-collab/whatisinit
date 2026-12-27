"""Мини-замена pydantic для браузерной версии (в Pyodide нет скомпилированного pydantic_core).

Поддерживает ровно то, что нужно app/schemas.py: BaseModel с значениями по умолчанию, Field,
StringConstraints, model_dump. Проверка входных данных в браузерной версии делает static_api.py.
Файл попадает в сайт только через tools/build_static.py и на сервере не используется.
"""
_MISSING = object()


class _FieldInfo:
    def __init__(self, default=_MISSING, default_factory=None):
        self.default = default
        self.default_factory = default_factory


def Field(default=_MISSING, *, default_factory=None, **_ignored):
    return _FieldInfo(default, default_factory)


class StringConstraints:
    def __init__(self, **_ignored):
        pass


def _field_names(cls):
    names = []
    for klass in reversed(cls.__mro__):
        for n in klass.__dict__.get("__annotations__", {}):
            if n not in names:
                names.append(n)
    return names


class BaseModel:
    def __init__(self, **kw):
        cls = type(self)
        for name in _field_names(cls):
            if name in kw:
                value = kw[name]
            else:
                value = getattr(cls, name, _MISSING)
                if isinstance(value, _FieldInfo):
                    value = value.default_factory() if value.default_factory else value.default
                if value is _MISSING:
                    raise TypeError(f"{cls.__name__}: не указано поле «{name}»")
            setattr(self, name, value)

    def model_dump(self):
        return _dump(self)


def _dump(v):
    if isinstance(v, BaseModel):
        return {n: _dump(getattr(v, n)) for n in _field_names(type(v))}
    if isinstance(v, (list, tuple)):
        return [_dump(x) for x in v]
    if isinstance(v, dict):
        return {k: _dump(x) for k, x in v.items()}
    return v
